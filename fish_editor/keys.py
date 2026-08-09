"""Decode the common ANSI key sequences emitted by modern terminals."""

import os
import select


PASTE_START = b"\x1b[200~"
PASTE_END = b"\x1b[201~"

SEQUENCES = {
    b"\x1bOP": "help", b"\x1b[11~": "help",
    b"\x1bOQ": "toggle-line-numbers", b"\x1b[12~": "toggle-line-numbers",
    b"\x1bOR": "accessibility-diagnostics", b"\x1b[13~": "accessibility-diagnostics",
    b"\x1b[A": "up", b"\x1b[B": "down", b"\x1b[C": "right", b"\x1b[D": "left",
    b"\x1b[H": "home", b"\x1b[F": "end", b"\x1b[1~": "home", b"\x1b[4~": "end",
    b"\x1b[3~": "delete", b"\x1b[2~": "insert-key",
    b"\x1b[1;2A": "shift-up", b"\x1b[1;2B": "shift-down",
    b"\x1b[1;2C": "shift-right", b"\x1b[1;2D": "shift-left",
    b"\x1b[1;2H": "shift-home", b"\x1b[1;2F": "shift-end",
    b"\x1b[1;5C": "ctrl-right", b"\x1b[1;5D": "ctrl-left",
    b"\x1b[1;5A": "ctrl-up", b"\x1b[1;5B": "ctrl-down",
    b"\x1b[1;5H": "ctrl-home", b"\x1b[1;5F": "ctrl-end",
    b"\x1b[1;6C": "ctrl-shift-right", b"\x1b[1;6D": "ctrl-shift-left",
    b"\x1b[1;6A": "ctrl-shift-up", b"\x1b[1;6B": "ctrl-shift-down",
    b"\x1b[1;6H": "ctrl-shift-home", b"\x1b[1;6F": "ctrl-shift-end",
}

CONTROL = {1: "ctrl-a", 3: "ctrl-c", 17: "ctrl-q", 19: "ctrl-s", 22: "ctrl-v", 24: "ctrl-x"}


def read_key(fd: int) -> tuple[str, str | None]:
    data = os.read(fd, 1)
    if data == b"\x1b":
        # Stop at a complete sequence instead of draining every immediately
        # available byte. Terminals often batch an arrow and following text.
        while True:
            if data == PASTE_START:
                pasted = bytearray()
                while not pasted.endswith(PASTE_END):
                    chunk = os.read(fd, 1)
                    if not chunk:
                        return "unknown", None
                    pasted.extend(chunk)
                raw = bytes(pasted[: -len(PASTE_END)])
                value = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
                return "system-paste", value
            if data in SEQUENCES:
                return SEQUENCES[data], None
            candidates = (*SEQUENCES, PASTE_START)
            if not any(sequence.startswith(data) for sequence in candidates):
                return "unknown", None
            if not select.select([fd], [], [], 0.025)[0]:
                return ("escape", None) if data == b"\x1b" else ("unknown", None)
            data += os.read(fd, 1)
    byte = data[0]
    if byte in CONTROL: return CONTROL[byte], None
    if byte in (10, 13): return "enter", None
    if byte in (8, 127): return "backspace", None
    if byte == 9: return "text", "    "
    # Complete a UTF-8 character without waiting for the next keystroke.
    expected = 1 if byte < 128 else (2 if byte < 224 else (3 if byte < 240 else 4))
    data += os.read(fd, expected - 1)
    try: return "text", data.decode("utf-8")
    except UnicodeDecodeError: return "unknown", None
