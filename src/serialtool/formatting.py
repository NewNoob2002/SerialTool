from __future__ import annotations

import binascii
import re
from datetime import datetime


RESET = "\033[0m"
DIM = "\033[2m"
BOLD = "\033[1m"
FG_BLACK = "\033[30m"
FG_RED = "\033[31m"
FG_GREEN = "\033[32m"
FG_YELLOW = "\033[33m"
FG_BLUE = "\033[34m"
FG_MAGENTA = "\033[35m"
FG_CYAN = "\033[36m"
FG_WHITE = "\033[37m"
FG_GRAY = "\033[90m"
BG_DEFAULT = "\033[49m"
BG_BLACK = "\033[40m"
BG_RED = "\033[41m"
BG_GREEN = "\033[42m"
BG_YELLOW = "\033[43m"
BG_BLUE = "\033[44m"
BG_MAGENTA = "\033[45m"
BG_CYAN = "\033[46m"
BG_WHITE = "\033[47m"


BRACKET_LEVEL_RE = re.compile(r"\[([EWIDV])\]", re.I)
COLOR_TAG_RE = re.compile(r"\[(F|B)_(BLACK|RED|GREEN|YELLOW|BLUE|MAGENTA|CYAN|WHITE|NULL)\]|\[(RESET|RST)\]", re.I)
LEVEL_PRIORITY = ("E", "W", "I", "D", "V")
BRACKET_LEVEL_COLORS = {
    "E": FG_RED + BOLD,
    "W": FG_YELLOW + BOLD,
    "I": FG_GREEN,
    "D": FG_CYAN,
    "V": FG_GRAY,
}
FRONT_COLORS = {
    "BLACK": FG_BLACK,
    "RED": FG_RED,
    "GREEN": FG_GREEN,
    "YELLOW": FG_YELLOW,
    "BLUE": FG_BLUE,
    "MAGENTA": FG_MAGENTA,
    "CYAN": FG_CYAN,
    "WHITE": FG_WHITE,
}
BACKGROUND_COLORS = {
    "BLACK": BG_BLACK,
    "RED": BG_RED,
    "GREEN": BG_GREEN,
    "YELLOW": BG_YELLOW,
    "BLUE": BG_BLUE,
    "MAGENTA": BG_MAGENTA,
    "CYAN": BG_CYAN,
    "WHITE": BG_WHITE,
    "NULL": BG_DEFAULT,
}


def supports_color(force: bool = False, no_color: bool = False) -> bool:
    if no_color:
        return False
    return force


def apply_color_tags(text: str, *, color: bool = True) -> tuple[str, bool]:
    if "[" not in text:
        return text, False

    matched = False

    def replace(match: re.Match[str]) -> str:
        nonlocal matched
        matched = True
        if not color:
            return ""

        reset = match.group(3)
        if reset:
            return RESET

        kind = match.group(1).upper()
        name = match.group(2).upper()
        if kind == "F":
            return FRONT_COLORS.get(name, "")
        return BACKGROUND_COLORS.get(name, "")

    return COLOR_TAG_RE.sub(replace, text), matched


def colorize_text(text: str, *, color: bool = True) -> str:
    text, has_color_tags = apply_color_tags(text, color=color)
    if has_color_tags:
        if color and not text.endswith(RESET):
            return f"{text}{RESET}"
        return text

    if not color:
        return text

    if "[" not in text:
        return text

    levels = {match.group(1).upper() for match in BRACKET_LEVEL_RE.finditer(text)}
    for level in LEVEL_PRIORITY:
        if level in levels:
            return f"{BRACKET_LEVEL_COLORS[level]}{text}{RESET}"

    return text


def decode_bytes(data: bytes, *, encoding: str = "utf-8") -> str:
    return data.decode(encoding, errors="replace").rstrip("\r\n")


def bytes_to_hex(data: bytes) -> str:
    return binascii.hexlify(data, sep=" ").decode("ascii")


def format_timestamp(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%H:%M:%S.%f")[:-3]


def format_line(
    *,
    ts: float,
    direction: str,
    data: bytes,
    text: str | None = None,
    timestamp: bool = True,
    hex_mode: bool = False,
    color: bool = True,
) -> str:
    parts: list[str] = []
    if timestamp:
        stamp = format_timestamp(ts)
        parts.append(f"{DIM}{stamp}{RESET}" if color else stamp)

    if direction == "tx":
        label = f"{FG_BLUE}TX{RESET}" if color else "TX"
    else:
        label = f"{FG_GREEN}RX{RESET}" if color else "RX"
    parts.append(label)

    payload = bytes_to_hex(data) if hex_mode else (text if text is not None else decode_bytes(data))
    payload = colorize_text(payload, color=color and not hex_mode)
    parts.append(payload)
    return " ".join(parts)
