import unittest

from fish_editor.terminal import decode_windows_key, TerminalInput, UnixTerminalInput


class WindowsKeyMappingTests(unittest.TestCase):
    def test_modern_navigation_modifiers(self):
        self.assertEqual(decode_windows_key(0x24, 0), ("home", None))
        self.assertEqual(decode_windows_key(0x23, 0x0008), ("ctrl-end", None))
        self.assertEqual(decode_windows_key(0x25, 0x0010), ("shift-left", None))
        self.assertEqual(decode_windows_key(0x28, 0x0018), ("ctrl-shift-down", None))
        self.assertEqual(decode_windows_key(0x25, 0x0008), ("ctrl-left", None))
        self.assertEqual(decode_windows_key(0x27, 0x0008), ("ctrl-right", None))

    def test_editing_and_control_keys(self):
        self.assertEqual(decode_windows_key(0x53, 0x0004), ("ctrl-s", None))
        self.assertEqual(decode_windows_key(0x51, 0x0008), ("ctrl-q", None))
        self.assertEqual(decode_windows_key(0x41, 0, "a"), ("text", "a"))
        self.assertEqual(decode_windows_key(0x70, 0), ("help", None))
        self.assertEqual(decode_windows_key(0x71, 0), ("toggle-line-numbers", None))
        self.assertEqual(decode_windows_key(0x72, 0), ("accessibility-diagnostics", None))
        # Right Alt plus Ctrl is Windows AltGr, not an editor command.
        self.assertEqual(decode_windows_key(0x51, 0x0006, "@"), ("text", "@"))

    def test_modifiers_and_control_characters_are_not_inserted(self):
        self.assertEqual(decode_windows_key(0x10, 0x0010, ""), ("ignore", None))
        self.assertEqual(decode_windows_key(0x11, 0x0008, ""), ("ignore", None))
        self.assertEqual(decode_windows_key(0x20, 0x0008, "\x00"), ("ignore", None))
        self.assertEqual(decode_windows_key(0x1B, 0, "\x1b"), ("escape", None))

    def test_current_host_selects_unix_backend(self):
        self.assertIs(TerminalInput, UnixTerminalInput)


if __name__ == "__main__": unittest.main()
