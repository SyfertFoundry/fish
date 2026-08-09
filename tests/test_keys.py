import os
import unittest

from fish_editor.keys import read_key


class KeyTests(unittest.TestCase):
    def decode(self, data):
        read, write = os.pipe()
        self.addCleanup(os.close, read)
        os.write(write, data)
        os.close(write)
        return read_key(read)

    def test_modified_navigation_sequences(self):
        self.assertEqual(self.decode(b"\x1b[1;5D"), ("ctrl-left", None))
        self.assertEqual(self.decode(b"\x1b[1;5C"), ("ctrl-right", None))
        self.assertEqual(self.decode(b"\x1b[1;5H"), ("ctrl-home", None))
        self.assertEqual(self.decode(b"\x1b[1;6B"), ("ctrl-shift-down", None))
        self.assertEqual(self.decode(b"\x1bOP"), ("help", None))
        self.assertEqual(self.decode(b"\x1bOQ"), ("toggle-line-numbers", None))
        self.assertEqual(self.decode(b"\x1bOR"), ("accessibility-diagnostics", None))

    def test_bracketed_multiline_system_paste(self):
        self.assertEqual(
            self.decode(b"\x1b[200~one\r\ntwo\x1b[201~"),
            ("system-paste", "one\ntwo"),
        )


if __name__ == "__main__": unittest.main()
