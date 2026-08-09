import os
from pathlib import Path
import pty
import select
import subprocess
import tempfile
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CliTests(unittest.TestCase):
    def launch(self, path: Path | str, cwd: Path = ROOT):
        master, slave = pty.openpty()
        process = subprocess.Popen(
            [str(ROOT / "fish"), str(path)],
            cwd=cwd,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            close_fds=True,
        )
        os.close(slave)
        self.addCleanup(lambda: self.cleanup_process(process, master))
        self.read_until(master, b"Opened ")
        return process, master

    @staticmethod
    def cleanup_process(process, master):
        if process.poll() is None:
            process.terminate()
            try: process.wait(timeout=1)
            except subprocess.TimeoutExpired: process.kill()
        try: os.close(master)
        except OSError: pass

    @staticmethod
    def read_until(fd, marker: bytes, timeout: float = 3) -> bytes:
        result = b""
        deadline = time.monotonic() + timeout
        while marker not in result and time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.05)
            if ready:
                try: result += os.read(fd, 65536)
                except OSError: break
        if marker not in result:
            raise AssertionError(f"did not receive {marker!r}; output was {result!r}")
        return result

    def test_real_terminal_session_saves_and_quits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new.txt"
            process, terminal = self.launch(path)
            os.write(terminal, b"hello\x13\x11")  # text, Ctrl+S, Ctrl+Q
            output = self.read_until(terminal, b"Closed.")
            self.assertEqual(process.wait(timeout=2), 0)
            self.assertEqual(path.read_text(encoding="utf-8"), "hello")
            self.assertIn(b"h\n", output)
            self.assertIn(b"saved", output)

    def test_command_edits_relative_filename_from_current_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            working_directory = Path(directory)
            process, terminal = self.launch("specific-file.txt", working_directory)
            os.write(terminal, b"specific content\x13\x11")
            self.read_until(terminal, b"Closed.")
            self.assertEqual(process.wait(timeout=2), 0)
            self.assertEqual(
                (working_directory / "specific-file.txt").read_text(encoding="utf-8"),
                "specific content",
            )

    def test_real_terminal_session_discards_only_after_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "existing.txt"
            path.write_text("original", encoding="utf-8")
            process, terminal = self.launch(path)
            # Ctrl+End, insert text, then the two-step Ctrl+Q confirmation.
            os.write(terminal, b"\x1b[1;5F changed\x11")
            warning = self.read_until(terminal, b"unsaved changes")
            self.assertIsNone(process.poll())
            self.assertIn(b"Control Q again", warning)
            os.write(terminal, b"\x11")
            self.read_until(terminal, b"Closed.")
            self.assertEqual(process.wait(timeout=2), 0)
            self.assertEqual(path.read_text(encoding="utf-8"), "original")


if __name__ == "__main__": unittest.main()
