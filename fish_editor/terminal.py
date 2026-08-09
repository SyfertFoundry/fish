"""Cross-platform raw keyboard input for Unix/WSL and native Windows."""

from __future__ import annotations

import os
import sys


def decode_windows_key(virtual_key: int, control_state: int, character: str = "") -> tuple[str, str | None]:
    """Pure mapping for Windows KEY_EVENT data; testable on every host."""
    shift = bool(control_state & 0x0010)
    ctrl = bool(control_state & (0x0004 | 0x0008))
    alt = bool(control_state & (0x0001 | 0x0002))
    navigation = {
        0x25: "left", 0x26: "up", 0x27: "right", 0x28: "down",
        0x24: "home", 0x23: "end",
    }
    controls = {
        0x41: "ctrl-a", 0x43: "ctrl-c", 0x51: "ctrl-q",
        0x53: "ctrl-s", 0x56: "ctrl-v", 0x58: "ctrl-x",
    }
    modifier_or_state_keys = {
        0x10, 0x11, 0x12,  # Shift, Ctrl, Alt
        0x14, 0x90, 0x91,  # Caps Lock, Num Lock, Scroll Lock
        0x2D, 0x5B, 0x5C,  # Insert and left/right Windows keys
        0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5,  # left/right modifier variants
    }
    if virtual_key in modifier_or_state_keys: return "ignore", None
    if virtual_key in navigation:
        prefix = "ctrl-shift-" if ctrl and shift else ("ctrl-" if ctrl else ("shift-" if shift else ""))
        return prefix + navigation[virtual_key], None
    # AltGr is reported by Windows as Ctrl+Alt, but still carries the intended
    # printable Unicode character. Check it before Ctrl-letter commands.
    if character and alt: return "text", character
    if ctrl and virtual_key in controls: return controls[virtual_key], None
    if virtual_key == 0x70: return "help", None
    if virtual_key == 0x71: return "toggle-line-numbers", None
    if virtual_key == 0x72: return "accessibility-diagnostics", None
    if virtual_key == 0x1B: return "escape", None
    if virtual_key == 0x2E: return "delete", None
    if virtual_key == 0x08: return "backspace", None
    if virtual_key == 0x0D: return "enter", None
    if virtual_key == 0x09: return "text", "    "
    if character and ord(character) >= 0x20 and not ctrl: return "text", character
    # Console control events with a NUL/control UnicodeChar are not text.
    if not character or ord(character) < 0x20: return "ignore", None
    return "unknown", None


class UnixTerminalInput:
    supports_bracketed_paste = True

    def __enter__(self):
        import termios
        import tty

        self.fd = sys.stdin.fileno()
        self._termios = termios
        self.old_mode = termios.tcgetattr(self.fd)
        tty.setraw(self.fd)
        return self

    def __exit__(self, *_):
        self._termios.tcsetattr(self.fd, self._termios.TCSADRAIN, self.old_mode)

    def read_key(self) -> tuple[str, str | None]:
        from .keys import read_key

        return read_key(self.fd)


if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _Character(ctypes.Union):
        _fields_ = [("UnicodeChar", wintypes.WCHAR), ("AsciiChar", wintypes.CHAR)]

    class _KeyEvent(ctypes.Structure):
        _fields_ = [
            ("key_down", wintypes.BOOL),
            ("repeat_count", wintypes.WORD),
            ("virtual_key", wintypes.WORD),
            ("virtual_scan", wintypes.WORD),
            ("character", _Character),
            ("control_state", wintypes.DWORD),
        ]

    class _Event(ctypes.Union):
        _fields_ = [("key", _KeyEvent), ("padding", ctypes.c_byte * 16)]

    class _InputRecord(ctypes.Structure):
        _anonymous_ = ("event",)
        _fields_ = [("event_type", wintypes.WORD), ("event", _Event)]


class WindowsTerminalInput:
    """Read KEY_EVENT records so Shift/Ctrl navigation remains distinguishable."""

    supports_bracketed_paste = False
    _STD_INPUT_HANDLE = -10
    _KEY_EVENT = 0x0001
    _SHIFT = 0x0010
    _CTRL = 0x0004 | 0x0008
    _LINE_INPUT = 0x0002
    _ECHO_INPUT = 0x0004
    _PROCESSED_INPUT = 0x0001
    _VIRTUAL_TERMINAL_INPUT = 0x0200

    def __enter__(self):
        if os.name != "nt":
            raise RuntimeError("Windows console input requested on a non-Windows host")
        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
        self.kernel32.GetStdHandle.restype = wintypes.HANDLE
        self.kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        self.kernel32.GetConsoleMode.restype = wintypes.BOOL
        self.kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel32.SetConsoleMode.restype = wintypes.BOOL
        self.kernel32.ReadConsoleInputW.argtypes = [
            wintypes.HANDLE,
            ctypes.POINTER(_InputRecord),
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        self.kernel32.ReadConsoleInputW.restype = wintypes.BOOL
        self.handle = self.kernel32.GetStdHandle(wintypes.DWORD(self._STD_INPUT_HANDLE))
        mode = wintypes.DWORD()
        if not self.kernel32.GetConsoleMode(self.handle, ctypes.byref(mode)):
            raise OSError(ctypes.get_last_error(), "standard input is not a Windows console")
        self.old_mode = mode.value
        raw_mode = mode.value & ~(
            self._LINE_INPUT | self._ECHO_INPUT | self._PROCESSED_INPUT | self._VIRTUAL_TERMINAL_INPUT
        )
        if not self.kernel32.SetConsoleMode(self.handle, raw_mode):
            raise OSError(ctypes.get_last_error(), "could not enable raw Windows console input")
        self.pending: list[tuple[str, str | None]] = []
        return self

    def __exit__(self, *_):
        self.kernel32.SetConsoleMode(self.handle, self.old_mode)

    def _record(self):
        record = _InputRecord()
        count = wintypes.DWORD()
        while True:
            if not self.kernel32.ReadConsoleInputW(
                self.handle, ctypes.byref(record), 1, ctypes.byref(count)
            ):
                raise OSError(ctypes.get_last_error(), "could not read Windows console input")
            if record.event_type == self._KEY_EVENT and record.key.key_down:
                return record.key

    def read_key(self) -> tuple[str, str | None]:
        if self.pending:
            return self.pending.pop(0)
        while True:
            event = self._record()
            decoded = decode_windows_key(
                event.virtual_key, event.control_state, event.character.UnicodeChar
            )
            if decoded[0] != "ignore":
                break
        repeat = max(1, event.repeat_count)
        repeatable = {
            "left", "right", "up", "down", "home", "end",
            "shift-left", "shift-right", "shift-up", "shift-down",
            "ctrl-left", "ctrl-right", "ctrl-up", "ctrl-down",
            "ctrl-shift-left", "ctrl-shift-right", "ctrl-shift-up", "ctrl-shift-down",
            "backspace", "delete", "enter",
        }
        if repeat > 1 and decoded[0] == "text" and decoded[1] is not None:
            return "text", decoded[1] * repeat
        if repeat > 1 and decoded[0] in repeatable:
            self.pending.extend([decoded] * (repeat - 1))
        # Control commands deliberately do not repeat: one physical Ctrl+Q
        # cannot accidentally confirm a discard through key-repeat.
        return decoded


TerminalInput = WindowsTerminalInput if os.name == "nt" else UnixTerminalInput
