"""Speech-friendly terminal front end."""

from __future__ import annotations

import argparse
import base64
import codecs
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unicodedata

from .buffer import EditorBuffer
from . import speech
from .terminal import TerminalInput


HELP = """Fish editor keys:
Arrows: move by character or visual wrapped row. Home/End: line edges.
Ctrl+Home/End: file top/bottom. Ctrl+Left/Right: previous/next word.
Ctrl+Up/Down: previous/next paragraph edge and read the paragraph.
Hold Shift with movement to select. Ctrl+A select all. Ctrl+C/X/V copy/cut/paste.
Ctrl+S save. Ctrl+Q twice discards changes and quits.
F1 reads this help. F2 toggles line numbers. F3 reports NVDA diagnostics.
Up/Down read text; Left/Right read one character. Ctrl+Left/Right read a word.
Typing uses terse feedback.
"""

WSL_INTEROP_HANDLER = Path("/proc/sys/fs/binfmt_misc/WSLInterop")


def restore_wsl_interop() -> None:
    """Restore the WSL Windows-executable handler through Fish's service."""
    if not os.environ.get("WSL_DISTRO_NAME"):
        raise SystemExit("fish interop is only available inside WSL")
    if WSL_INTEROP_HANDLER.exists():
        speech.announce("WSL interop is already active", "interop")
        speech.close()
        return
    result = subprocess.run(
        ["sudo", "systemctl", "restart", "fish-wsl-interop.service"],
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit("fish: could not restart fish-wsl-interop.service")
    if not WSL_INTEROP_HANDLER.exists():
        raise SystemExit("fish: service ran but the WSLInterop handler is still missing")
    speech.announce("WSL interop restored", "interop")
    speech.close()


class App:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.has_utf8_bom = False
        self.newline = "\n"
        if path.exists():
            raw_bytes = path.read_bytes()
            self.has_utf8_bom = raw_bytes.startswith(codecs.BOM_UTF8)
            raw = raw_bytes.decode("utf-8-sig" if self.has_utf8_bom else "utf-8")
            crlf_count = raw.count("\r\n")
            lf_count = raw.count("\n") - crlf_count
            if crlf_count > lf_count:
                self.newline = "\r\n"
            text = raw.replace("\r\n", "\n").replace("\r", "\n")
        else:
            text = ""
        width = max(20, shutil.get_terminal_size((80, 24)).columns - 8)
        self.buffer = EditorBuffer(text, width)
        self.quit_armed = False
        self.line_numbers = False

    def refresh_wrap_width(self) -> None:
        """Reflow soft-wrapped rows after a terminal resize."""
        self.buffer.wrap_width = max(20, shutil.get_terminal_size((80, 24)).columns - 1)

    @staticmethod
    def speak(message: str, event: str = "status") -> bool:
        """Announce through NVDA directly, with readable terminal fallback."""
        return speech.announce(message, event)

    def visual_row_text(self, row: tuple[int, int, int] | None = None) -> str:
        row = row or self.buffer.current_visual_row()
        content = self.buffer.visual_row_description(row)
        if self.line_numbers:
            content = f"{row[0] + 1}, {content}"
        return content

    def speak_visual_row(self, row: tuple[int, int, int] | None = None, event: str = "vertical") -> None:
        self.speak(self.visual_row_text(row), event)

    @staticmethod
    def inserted_name(value: str) -> str:
        """Give punctuation and whitespace an unambiguous spoken description."""
        if value == " ": return "space"
        if value == "    ": return "tab as four spaces"
        if value == "\n": return "new line"
        if value.isprintable() and len(value) == 1:
            if unicodedata.category(value).startswith(("P", "S")):
                return unicodedata.name(value, f"Unicode U+{ord(value):04X}").lower()
            return value
        return f"{len(value)} characters"

    def completed_word(self) -> str:
        prefix = self.buffer.lines[self.buffer.cursor.line][: self.buffer.cursor.column]
        index = len(prefix)
        while index and not prefix[index - 1].isspace():
            index -= 1
        return self.buffer.spoken_text(prefix[index:])

    def removed_description(self, value: str) -> str:
        if value == "\n": return "new line"
        if len(value) == 1: return self.buffer.character_name(value)
        return self.buffer.spoken_text(value)

    def save(self) -> None:
        try:
            serialized = self.buffer.text.replace("\n", self.newline).encode("utf-8")
            if self.has_utf8_bom:
                serialized = codecs.BOM_UTF8 + serialized
            self.path.write_bytes(serialized)
        except OSError as error:
            self.speak(f"Save failed: {error.strerror or error}", "ctrl-s-error")
            return
        self.buffer.dirty = False
        self.quit_armed = False
        self.speak("saved", "ctrl-s")

    @staticmethod
    def publish_clipboard(value: str) -> None:
        """Use OSC 52 to copy through terminals that support it."""
        if os.name == "nt":
            # Native Windows always retains the internal clipboard. Avoid
            # exposing an unsupported ANSI sequence to a screen reader.
            return
        encoded = base64.b64encode(value.encode("utf-8")).decode("ascii")
        sys.stdout.write(f"\x1b]52;c;{encoded}\x07")
        sys.stdout.flush()

    def dispatch(self, key: str, value: str | None) -> bool:
        b = self.buffer
        selecting = key.startswith("shift-") or key.startswith("ctrl-shift-")
        ctrl = key.startswith("ctrl-")
        base = key
        for prefix in ("ctrl-shift-", "shift-", "ctrl-"):
            if base.startswith(prefix):
                base = base[len(prefix):]
                break
        if base in ("up", "down"):
            self.refresh_wrap_width()
        before_offset = b.offset()
        if base == "left":
            b.left(selecting, ctrl)
            if selecting:
                moved = b.text[min(before_offset, b.offset()) : max(before_offset, b.offset())]
                self.speak((self.removed_description(moved) if moved else "nothing") + " selected", key)
            elif ctrl:
                message = b.word_description() if b.offset() != before_offset else "start of file"
                self.speak(message, "ctrl-left")
            else:
                self.speak(b.character_description(), "left")
            return True
        elif base == "right":
            b.right(selecting, ctrl)
            if selecting:
                moved = b.text[min(before_offset, b.offset()) : max(before_offset, b.offset())]
                self.speak((self.removed_description(moved) if moved else "nothing") + " selected", key)
            elif ctrl:
                message = b.word_description() if b.offset() != before_offset else "end of file"
                self.speak(message, "ctrl-right")
            else:
                after_offset = b.offset()
                if not ctrl and after_offset > before_offset:
                    crossed = b.text[before_offset:after_offset]
                    self.speak(self.removed_description(crossed), "right")
                else:
                    self.speak(b.character_description(), "right")
            return True
        elif base == "up":
            if ctrl:
                b.paragraph(-1, selecting)
                if selecting:
                    self.speak_visual_row(event=key)
                else:
                    self.speak(b.paragraph_description(), "ctrl-up")
            else:
                self.speak_visual_row(b.vertical(-1, selecting), key if selecting else "up")
            return True
        elif base == "down":
            if ctrl:
                b.paragraph(1, selecting)
                if selecting:
                    self.speak_visual_row(event=key)
                else:
                    self.speak(b.paragraph_description(), "ctrl-down")
            else:
                self.speak_visual_row(b.vertical(1, selecting), key if selecting else "down")
            return True
        elif base == "home":
            b.home(selecting, ctrl)
            if ctrl: self.speak_visual_row(event=key if selecting else "ctrl-home")
            elif selecting: self.speak(f"{len(b.selected_text())} selected", key)
            else: self.speak("start of line", "home")
            return True
        elif base == "end":
            b.end(selecting, ctrl)
            if ctrl: self.speak_visual_row(event=key if selecting else "ctrl-end")
            elif selecting: self.speak(f"{len(b.selected_text())} selected", key)
            else: self.speak("end of line", "end")
            return True
        elif key == "text" and value is not None:
            completed = self.completed_word() if value == " " else ""
            b.insert(value); self.quit_armed = False
            if value == " ": self.speak((completed + " " if completed else "") + "space", "typing-space")
            else: self.speak(self.inserted_name(value), "typing")
            return True
        elif key == "enter":
            b.insert("\n"); self.quit_armed = False
            self.speak("new line", "typing-enter"); return True
        elif key == "backspace":
            removed = b.selected_text()
            if not removed and before_offset:
                removed = b.text[before_offset - 1 : before_offset]
            b.backspace(); self.quit_armed = False
            if removed: self.speak(self.removed_description(removed), "backspace")
            return True
        elif key == "delete":
            removed = b.selected_text() or b.text[before_offset : before_offset + 1]
            b.delete(); self.quit_armed = False
            if removed: self.speak(self.removed_description(removed), "delete")
            return True
        elif key == "ctrl-a":
            b.select_all(); self.speak("all selected", "ctrl-a"); return True
        elif key == "system-paste" and value is not None:
            b.insert(value); self.quit_armed = False
            self.speak("pasted", "system-paste"); return True
        elif key == "ctrl-c":
            copied = b.copy()
            if copied: self.publish_clipboard(copied)
            self.speak("copied" if copied else "nothing selected", "ctrl-c"); return True
        elif key == "ctrl-x":
            cut = b.cut()
            if cut: self.publish_clipboard(cut)
            self.speak("cut" if cut else "nothing selected", "ctrl-x"); return True
        elif key == "ctrl-v":
            before = b.text; b.paste(); self.quit_armed = False
            self.speak("pasted" if b.text != before else "clipboard empty", "ctrl-v"); return True
        elif key == "ctrl-s": self.save(); return True
        elif key == "help":
            self.speak(HELP, "help")
            return True
        elif key == "toggle-line-numbers":
            self.line_numbers = not self.line_numbers
            self.speak("line numbers on" if self.line_numbers else "line numbers off", "toggle-line-numbers")
            return True
        elif key == "accessibility-diagnostics":
            controller = speech.initialize()
            self.speak(f"{controller.backend}. {controller.last_delivery}", "diagnostic-status")
            return True
        elif key == "escape":
            had_selection = b.selection_offsets() is not None
            b.anchor = None
            self.quit_armed = False
            self.speak("selection cleared" if had_selection else "escape", "escape")
            return True
        elif key == "ctrl-q":
            if b.dirty and not self.quit_armed:
                self.quit_armed = True
                self.speak("unsaved changes. Control Q again to discard, or Control S to save", "ctrl-q-warning")
                return True
            self.speak("closed" if not b.dirty else "changes discarded. closed", "ctrl-q")
            return False
        else:
            self.speak("unrecognized key")
            return True

    def run(self) -> None:
        if not sys.stdin.isatty():
            raise SystemExit("Fish needs an interactive terminal.")
        with TerminalInput() as terminal:
            if terminal.supports_bracketed_paste:
                # Ask ANSI terminals to delimit system clipboard pastes.
                sys.stdout.write("\x1b[?2004h")
                sys.stdout.flush()
            opening = "Opened " + self.path.name + ". Press F1 for key help. "
            self.speak(opening + "Current line: " + self.visual_row_text(), "startup")
            try:
                while True:
                    key, value = terminal.read_key()
                    if not self.dispatch(key, value): break
            finally:
                direct_output = speech.initialize().available
                speech.close()
                if terminal.supports_bracketed_paste:
                    sys.stdout.write("\x1b[?2004l")
                    sys.stdout.flush()
                if not direct_output:
                    print("\r\nClosed.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fish, an accessibility-first terminal text editor", epilog=HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--diagnose-accessibility", action="store_true", help="test and report NVDA connectivity")
    parser.add_argument("file", type=Path, nargs="?")
    args = parser.parse_args()
    if args.file == Path("interop"):
        restore_wsl_interop()
        return
    if args.diagnose_accessibility:
        print(speech.diagnostic_report(test_speech=True))
        speech.close()
        return
    if args.file is None:
        parser.error("a file is required")
    try:
        app = App(args.file)
    except (OSError, UnicodeError) as error:
        raise SystemExit(f"fish: cannot open {args.file}: {error}") from error
    app.run()


if __name__ == "__main__": main()
