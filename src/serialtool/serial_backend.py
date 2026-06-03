from __future__ import annotations

import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Deque, Iterable

from .formatting import decode_bytes


class SerialToolError(RuntimeError):
    pass


class SerialDependencyError(SerialToolError):
    pass


@dataclass(frozen=True)
class PortInfo:
    device: str
    description: str
    hwid: str


@dataclass(frozen=True)
class SerialEvent:
    ts: float
    direction: str
    data: bytes
    text: str

    def as_dict(self) -> dict[str, object]:
        return {
            "ts": self.ts,
            "direction": self.direction,
            "text": self.text,
            "hex": self.data.hex(" "),
        }


def _import_serial():
    try:
        import serial  # type: ignore
    except ImportError as exc:
        raise SerialDependencyError("pyserial is not installed. Run: python3 -m pip install -e .") from exc
    return serial


def list_serial_ports() -> list[PortInfo]:
    try:
        from serial.tools import list_ports  # type: ignore
    except ImportError as exc:
        raise SerialDependencyError("pyserial is not installed. Run: python3 -m pip install -e .") from exc

    ports = [
        PortInfo(device=p.device, description=p.description or "", hwid=p.hwid or "")
        for p in list_ports.comports()
    ]
    return sorted(ports, key=lambda p: p.device)


def auto_select_port() -> PortInfo:
    ports = list_serial_ports()
    if not ports:
        raise SerialToolError("no serial ports found")

    preferred_terms = (
        "ttyACM",
        "ttyUSB",
        "usb",
        "ch340",
        "ch910",
        "cp210",
        "ftdi",
        "cmsis-dap",
        "stlink",
        "j-link",
    )

    def score(port: PortInfo) -> tuple[int, str]:
        haystack = f"{port.device} {port.description} {port.hwid}".lower()
        value = sum(1 for term in preferred_terms if term.lower() in haystack)
        if "/dev/ttys" in port.device.lower():
            value -= 2
        return (-value, port.device)

    return sorted(ports, key=score)[0]


class SerialSession:
    def __init__(
        self,
        *,
        port: str,
        baud: int = 115200,
        timeout: float = 0.1,
        encoding: str = "utf-8",
        ring_limit: int = 5000,
        read_size: int = 4096,
    ) -> None:
        self.port = port
        self.baud = baud
        self.timeout = timeout
        self.encoding = encoding
        self.read_size = read_size
        self._serial = None
        self._stop = threading.Event()
        self._reader: threading.Thread | None = None
        self._events: queue.Queue[SerialEvent] = queue.Queue()
        self._recent: Deque[SerialEvent] = deque(maxlen=ring_limit)
        self._lock = threading.Lock()
        self._buffer = bytearray()

    @property
    def is_open(self) -> bool:
        return self._serial is not None and bool(getattr(self._serial, "is_open", False))

    def open(self) -> None:
        if self.is_open:
            return
        serial = _import_serial()
        self._serial = serial.Serial(self.port, self.baud, timeout=self.timeout)
        self._stop.clear()
        self._reader = threading.Thread(target=self._read_loop, name=f"serialtool-{self.port}", daemon=True)
        self._reader.start()

    def close(self) -> None:
        self._stop.set()
        if self._reader and self._reader.is_alive():
            self._reader.join(timeout=1.0)
        if self._serial is not None:
            self._serial.close()
        self._serial = None

    def write(self, text: str, *, newline: bool = False) -> SerialEvent:
        if not self.is_open or self._serial is None:
            raise SerialToolError(f"serial session is not open: {self.port}")
        payload = text.encode(self.encoding)
        if newline:
            payload += b"\n"
        self._serial.write(payload)
        event = SerialEvent(ts=time.time(), direction="tx", data=payload, text=decode_bytes(payload, encoding=self.encoding))
        self._record(event)
        return event

    def read_events(self, *, max_events: int = 100, timeout: float = 0.0) -> list[SerialEvent]:
        events: list[SerialEvent] = []
        deadline = time.monotonic() + max(0.0, timeout)
        while len(events) < max_events:
            wait = 0.0
            if not events and timeout > 0:
                wait = max(0.0, deadline - time.monotonic())
            try:
                events.append(self._events.get(timeout=wait))
            except queue.Empty:
                break
        return events

    def recent(self, *, max_events: int = 100) -> list[SerialEvent]:
        with self._lock:
            return list(self._recent)[-max_events:]

    def _record(self, event: SerialEvent) -> None:
        with self._lock:
            self._recent.append(event)
        self._events.put(event)

    def _read_loop(self) -> None:
        assert self._serial is not None
        while not self._stop.is_set():
            try:
                waiting = int(getattr(self._serial, "in_waiting", 0) or 0)
                chunk = self._serial.read(max(self.read_size, waiting))
            except Exception as exc:  # pyserial exposes platform-specific exception subclasses.
                self._record(SerialEvent(time.time(), "rx", b"", f"[serial read error] {exc}"))
                break
            if not chunk:
                continue
            self._accept_rx(chunk)

        if self._buffer:
            self._emit_rx(bytes(self._buffer))
            self._buffer.clear()

    def _accept_rx(self, chunk: bytes) -> None:
        self._buffer.extend(chunk)
        while True:
            nl = self._buffer.find(b"\n")
            if nl < 0:
                if len(self._buffer) > 4096:
                    self._emit_rx(bytes(self._buffer))
                    self._buffer.clear()
                return
            line = bytes(self._buffer[: nl + 1])
            del self._buffer[: nl + 1]
            self._emit_rx(line)

    def _emit_rx(self, data: bytes) -> None:
        self._record(SerialEvent(time.time(), "rx", data, decode_bytes(data, encoding=self.encoding)))


def events_to_dicts(events: Iterable[SerialEvent]) -> list[dict[str, object]]:
    return [event.as_dict() for event in events]
