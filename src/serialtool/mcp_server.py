from __future__ import annotations

import json
import sys
import traceback
from dataclasses import dataclass, field
from typing import Any, Callable

from . import __version__
from .serial_backend import SerialSession, events_to_dicts, list_serial_ports


Json = dict[str, Any]


def _tool_text(payload: object, *, is_error: bool = False) -> Json:
    if isinstance(payload, str):
        text = payload
    else:
        text = json.dumps(payload, ensure_ascii=False, indent=2)
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


@dataclass
class Tool:
    name: str
    description: str
    input_schema: Json
    handler: Callable[[Json], object]

    def as_mcp(self) -> Json:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


@dataclass
class SerialMCPServer:
    sessions: dict[str, SerialSession] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.tools = {
            "serial_list_ports": Tool(
                name="serial_list_ports",
                description="List available serial ports.",
                input_schema={"type": "object", "properties": {}, "additionalProperties": False},
                handler=self.tool_list_ports,
            ),
            "serial_open": Tool(
                name="serial_open",
                description="Open a serial session and start buffering received lines.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "session": {"type": "string", "description": "Session id. Default: default"},
                        "port": {"type": "string", "description": "Serial port path or COM name."},
                        "baud": {"type": "integer", "description": "Baud rate. Default: 115200"},
                        "timeout": {"type": "number", "description": "Read timeout in seconds. Default: 0.1"},
                        "encoding": {"type": "string", "description": "Text encoding. Default: utf-8"},
                    },
                    "required": ["port"],
                    "additionalProperties": False,
                },
                handler=self.tool_open,
            ),
            "serial_read": Tool(
                name="serial_read",
                description="Read buffered RX/TX events from an open serial session.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "session": {"type": "string", "description": "Session id. Default: default"},
                        "max_lines": {"type": "integer", "description": "Maximum events to return. Default: 100"},
                        "timeout_ms": {"type": "integer", "description": "Wait time for new data. Default: 250"},
                        "recent": {"type": "boolean", "description": "Return recent buffer instead of consuming queued events."},
                    },
                    "additionalProperties": False,
                },
                handler=self.tool_read,
            ),
            "serial_write": Tool(
                name="serial_write",
                description="Write text to an open serial session.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "session": {"type": "string", "description": "Session id. Default: default"},
                        "text": {"type": "string", "description": "Text to send."},
                        "newline": {"type": "boolean", "description": "Append LF. Default: false"},
                    },
                    "required": ["text"],
                    "additionalProperties": False,
                },
                handler=self.tool_write,
            ),
            "serial_close": Tool(
                name="serial_close",
                description="Close a serial session.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "session": {"type": "string", "description": "Session id. Default: default"},
                    },
                    "additionalProperties": False,
                },
                handler=self.tool_close,
            ),
        }

    def handle(self, request: Json) -> Json | None:
        method = request.get("method")
        request_id = request.get("id")
        try:
            if method and str(method).startswith("notifications/"):
                return None
            if method == "initialize":
                params = request.get("params") or {}
                return self._result(
                    request_id,
                    {
                        "protocolVersion": params.get("protocolVersion", "2024-11-05"),
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "serialtool", "version": __version__},
                    },
                )
            if method == "ping":
                return self._result(request_id, {})
            if method == "tools/list":
                return self._result(request_id, {"tools": [tool.as_mcp() for tool in self.tools.values()]})
            if method == "tools/call":
                params = request.get("params") or {}
                name = params.get("name")
                arguments = params.get("arguments") or {}
                if name not in self.tools:
                    return self._result(request_id, _tool_text(f"unknown tool: {name}", is_error=True))
                try:
                    payload = self.tools[name].handler(arguments)
                    return self._result(request_id, _tool_text(payload))
                except Exception as exc:
                    return self._result(request_id, _tool_text(f"{type(exc).__name__}: {exc}", is_error=True))
            return self._error(request_id, -32601, f"method not found: {method}")
        except Exception as exc:
            return self._error(request_id, -32603, f"{type(exc).__name__}: {exc}")

    def shutdown(self) -> None:
        for session in list(self.sessions.values()):
            session.close()
        self.sessions.clear()

    def tool_list_ports(self, _: Json) -> object:
        return {"ports": [port.__dict__ for port in list_serial_ports()]}

    def tool_open(self, args: Json) -> object:
        name = str(args.get("session") or "default")
        if name in self.sessions:
            self.sessions[name].close()
        session = SerialSession(
            port=str(args["port"]),
            baud=int(args.get("baud") or 115200),
            timeout=float(args.get("timeout") or 0.1),
            encoding=str(args.get("encoding") or "utf-8"),
        )
        session.open()
        self.sessions[name] = session
        return {"session": name, "port": session.port, "baud": session.baud, "open": True}

    def tool_read(self, args: Json) -> object:
        session = self._session(args)
        max_lines = int(args.get("max_lines") or 100)
        if args.get("recent"):
            events = session.recent(max_events=max_lines)
        else:
            events = session.read_events(max_events=max_lines, timeout=(int(args.get("timeout_ms") or 250) / 1000.0))
        return {"session": str(args.get("session") or "default"), "events": events_to_dicts(events)}

    def tool_write(self, args: Json) -> object:
        session = self._session(args)
        event = session.write(str(args["text"]), newline=bool(args.get("newline")))
        return {"session": str(args.get("session") or "default"), "event": event.as_dict()}

    def tool_close(self, args: Json) -> object:
        name = str(args.get("session") or "default")
        session = self.sessions.pop(name, None)
        if session:
            session.close()
        return {"session": name, "closed": bool(session)}

    def _session(self, args: Json) -> SerialSession:
        name = str(args.get("session") or "default")
        if name not in self.sessions:
            raise KeyError(f"unknown serial session: {name}")
        return self.sessions[name]

    @staticmethod
    def _result(request_id: Any, result: Json) -> Json:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(request_id: Any, code: int, message: str) -> Json:
        return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def main() -> int:
    server = SerialMCPServer()
    try:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
                response = server.handle(request)
            except Exception:
                response = {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32700, "message": traceback.format_exc(limit=1).strip()},
                }
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
                sys.stdout.flush()
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
