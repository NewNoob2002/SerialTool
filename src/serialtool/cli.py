from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

from .formatting import format_line
from .serial_backend import SerialDependencyError, SerialSession, SerialToolError, auto_select_port, list_serial_ports


def _is_placeholder_port(port) -> bool:
    device = port.device.lower()
    description = (port.description or "").lower()
    hwid = (port.hwid or "").lower()
    return device.startswith("/dev/ttys") and description == "n/a" and hwid == "n/a"


def _print_ports(args: argparse.Namespace) -> int:
    ports = list_serial_ports()
    if not args.all:
        ports = [port for port in ports if not _is_placeholder_port(port)]
    if args.json:
        print(json.dumps({"ports": [port.__dict__ for port in ports]}, ensure_ascii=False, indent=2))
        return 0

    if not ports:
        print("No serial ports found.")
        return 0

    try:
        from rich.console import Console
        from rich.table import Table

        table = Table(title="Serial Ports")
        table.add_column("Device", style="cyan", no_wrap=True)
        table.add_column("Description", style="green")
        table.add_column("HWID", style="dim")
        for port in ports:
            table.add_row(port.device, port.description, port.hwid)
        Console().print(table)
    except ImportError:
        for port in ports:
            print(f"{port.device}\t{port.description}\t{port.hwid}")
    return 0


def _open_log(path: str | None):
    if not path:
        return None
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    return log_path.open("a", encoding="utf-8")


def _resolve_port(args: argparse.Namespace, *, require_explicit_for_send: bool = False) -> str:
    if args.port:
        return args.port
    if args.auto or not require_explicit_for_send:
        port = auto_select_port()
        if not getattr(args, "quiet", False):
            print(f"Auto-selected serial port: {port.device} ({port.description or port.hwid or 'n/a'})", file=sys.stderr)
        return port.device
    raise SerialToolError("missing --port; use --port DEVICE or --auto")


def _use_color(args: argparse.Namespace) -> bool:
    if args.no_color or args.color == "never":
        return False
    if args.color == "always":
        return True
    return sys.stdout.isatty()


def _write_event_batch(
    events,
    *,
    args: argparse.Namespace,
    color: bool,
    log_file,
    force_log_flush: bool = False,
) -> float:
    if not events:
        return 0.0

    lines = [
        format_line(
            ts=event.ts,
            direction=event.direction,
            data=event.data,
            text=event.text,
            timestamp=args.timestamp,
            hex_mode=args.hex,
            color=color,
        )
        for event in events
    ]
    sys.stdout.write("\n".join(lines) + "\n")
    sys.stdout.flush()

    if log_file:
        for event in events:
            log_file.write(json.dumps(event.as_dict(), ensure_ascii=False) + "\n")
        if force_log_flush:
            log_file.flush()

    return time.monotonic()


def _stdin_writer(session: SerialSession, stop: threading.Event) -> None:
    while not stop.is_set():
        line = sys.stdin.readline()
        if not line:
            stop.set()
            return
        session.write(line.rstrip("\n"), newline=True)


def cmd_monitor(args: argparse.Namespace) -> int:
    port = _resolve_port(args)
    color = _use_color(args)
    session = SerialSession(port=port, baud=args.baud, timeout=args.timeout, encoding=args.encoding)
    log_file = _open_log(args.save)
    stop = threading.Event()
    writer: threading.Thread | None = None
    started = time.monotonic()
    last_log_flush = started
    try:
        session.open()
        if not args.quiet:
            print(f"Monitoring {port} @ {args.baud} baud. Press Ctrl-C to stop.", file=sys.stderr)
        if args.stdin:
            writer = threading.Thread(target=_stdin_writer, args=(session, stop), daemon=True)
            writer.start()

        while not stop.is_set():
            if args.duration and time.monotonic() - started >= args.duration:
                break
            events = session.read_events(max_events=args.batch_size, timeout=args.flush_interval)
            now = time.monotonic()
            should_flush_log = bool(log_file) and (now - last_log_flush >= args.log_flush_interval)
            wrote_at = _write_event_batch(events, args=args, color=color, log_file=log_file, force_log_flush=should_flush_log)
            if wrote_at and should_flush_log:
                last_log_flush = wrote_at
    except KeyboardInterrupt:
        return 130
    finally:
        stop.set()
        session.close()
        if writer and writer.is_alive():
            writer.join(timeout=0.2)
        if log_file:
            log_file.flush()
            log_file.close()
    return 0


def cmd_send(args: argparse.Namespace) -> int:
    port = _resolve_port(args, require_explicit_for_send=True)
    color = _use_color(args)
    session = SerialSession(port=port, baud=args.baud, timeout=args.timeout, encoding=args.encoding)
    try:
        session.open()
        session.write(args.text, newline=args.newline)
        time.sleep(args.after_write_delay)
        events = session.read_events(max_events=args.read_lines, timeout=args.read_timeout)
        for event in events:
            print(
                format_line(
                    ts=event.ts,
                    direction=event.direction,
                    data=event.data,
                    text=event.text,
                    timestamp=args.timestamp,
                    hex_mode=args.hex,
                    color=color,
                )
            )
    finally:
        session.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="serialtool", description="Color serial monitor and MCP stdio server.")
    sub = parser.add_subparsers(dest="command", required=True)

    list_parser = sub.add_parser("list", help="List available serial ports.")
    list_parser.add_argument("--json", action="store_true", help="Print ports as JSON.")
    list_parser.add_argument("--all", action="store_true", help="Include low-value placeholder ports such as /dev/ttyS*.")

    def add_serial_options(p: argparse.ArgumentParser) -> None:
        p.add_argument("--port", help="Serial port, for example /dev/ttyUSB0 or COM3.")
        p.add_argument("--auto", action="store_true", help="Auto-select a likely USB serial port.")
        p.add_argument("--baud", type=int, default=115200, help="Baud rate. Default: 115200.")
        p.add_argument("--timeout", type=float, default=0.1, help="Serial read timeout in seconds.")
        p.add_argument("--encoding", default="utf-8", help="Text encoding. Default: utf-8.")
        p.add_argument("--timestamp", action="store_true", help="Show timestamps.")
        p.add_argument("--hex", action="store_true", help="Show payload as hex bytes.")
        p.add_argument("--color", choices=("auto", "always", "never"), default="auto", help="ANSI color mode.")
        p.add_argument("--no-color", action="store_true", help="Disable ANSI colors. Alias for --color never.")

    monitor = sub.add_parser("monitor", help="Monitor a serial port.")
    add_serial_options(monitor)
    monitor.add_argument("--stdin", action="store_true", help="Forward terminal input to the serial port.")
    monitor.add_argument("--save", help="Append events to a JSONL log file.")
    monitor.add_argument("--duration", type=float, help="Stop after this many seconds.")
    monitor.add_argument("--batch-size", type=int, default=200, help="Maximum events to print per flush. Default: 200.")
    monitor.add_argument("--flush-interval", type=float, default=0.1, help="Maximum stdout wait time in seconds.")
    monitor.add_argument("--log-flush-interval", type=float, default=0.5, help="Maximum log file flush interval in seconds.")
    monitor.add_argument("--quiet", action="store_true", help="Do not print monitor status messages to stderr.")

    send = sub.add_parser("send", help="Write text to a serial port, then optionally read responses.")
    add_serial_options(send)
    send.add_argument("text", help="Text to send.")
    send.add_argument("--newline", action="store_true", help="Append LF after text.")
    send.add_argument("--read-lines", type=int, default=0, help="Number of response lines to read.")
    send.add_argument("--read-timeout", type=float, default=0.5, help="Response read timeout in seconds.")
    send.add_argument("--after-write-delay", type=float, default=0.05, help="Delay after write before reading.")

    sub.add_parser("mcp", help="Run the MCP stdio server.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            return _print_ports(args)
        if args.command == "monitor":
            return cmd_monitor(args)
        if args.command == "send":
            return cmd_send(args)
        if args.command == "mcp":
            from .mcp_server import main as mcp_main

            return mcp_main()
    except SerialDependencyError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except SerialToolError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 1
