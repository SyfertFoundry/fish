import unittest

from fish_editor.buffer import EditorBuffer, Position


class BufferTests(unittest.TestCase):
    def test_editing_across_lines(self):
        b = EditorBuffer("one\ntwo")
        b.end(document=True)
        b.backspace()
        self.assertEqual(b.text, "one\ntw")
        b.home(); b.backspace()
        self.assertEqual(b.text, "onetw")

    def test_soft_wrap_does_not_change_text(self):
        b = EditorBuffer("abcdefghij", wrap_width=4)
        b.vertical(1)
        self.assertEqual(b.cursor, Position(0, 4))
        b.vertical(1)
        self.assertEqual(b.cursor, Position(0, 8))
        self.assertEqual(b.text, "abcdefghij")

    def test_soft_wrap_prefers_words_and_hard_wraps_long_tokens(self):
        b = EditorBuffer("one two abcdefghij", wrap_width=7)
        self.assertEqual(
            b.visual_rows(),
            [(0, 0, 4), (0, 4, 8), (0, 8, 15), (0, 15, 18)],
        )
        original = b.text
        b.vertical(1)
        self.assertEqual(b.cursor, Position(0, 4))
        b.vertical(1)
        self.assertEqual(b.cursor, Position(0, 8))
        self.assertEqual(b.text, original)

    def test_visual_column_is_retained(self):
        b = EditorBuffer("abcdefgh\nxy\nabcdefgh", wrap_width=20)
        b.cursor = Position(0, 6)
        b.vertical(1)
        self.assertEqual(b.cursor, Position(1, 2))
        b.vertical(1)
        self.assertEqual(b.cursor, Position(2, 6))

    def test_selection_copy_cut_paste(self):
        b = EditorBuffer("hello world")
        for _ in range(5): b.right(selecting=True)
        self.assertEqual(b.copy(), "hello")
        self.assertEqual(b.cut(), "hello")
        self.assertEqual(b.text, " world")
        b.end(); b.paste()
        self.assertEqual(b.text, " worldhello")

    def test_replace_selection(self):
        b = EditorBuffer("abc")
        b.select_all(); b.insert("x\ny")
        self.assertEqual(b.text, "x\ny")
        self.assertEqual(b.cursor, Position(1, 1))

    def test_document_and_line_edges(self):
        b = EditorBuffer("abc\ndef")
        b.end(document=True); self.assertEqual(b.cursor, Position(1, 3))
        b.home(); self.assertEqual(b.cursor, Position(1, 0))
        b.home(document=True); self.assertEqual(b.cursor, Position(0, 0))

    def test_word_and_paragraph_navigation(self):
        b = EditorBuffer("one two\ncontinued\n\nthree\ncontinued again")
        b.end(document=True); b.left(word=True)
        self.assertEqual(b.cursor, Position(4, 10))
        b.paragraph(-1)
        self.assertEqual(b.cursor.line, 3)
        b.paragraph(-1)
        self.assertEqual(b.cursor.line, 0)
        b.paragraph(1)
        self.assertEqual(b.cursor.line, 1)
        b.paragraph(1)
        self.assertEqual(b.cursor.line, 4)

    def test_word_description_at_caret(self):
        b = EditorBuffer("one two.three")
        self.assertEqual(b.word_description(), "one")
        b.right(word=True)
        self.assertEqual(b.word_description(), "two.three")
        b.end(document=True)
        self.assertEqual(b.word_description(), "end of file")

    def test_paragraph_description_reads_complete_destination_block(self):
        b = EditorBuffer("first line\nsecond line\n\nnext line\nlast line")
        self.assertEqual(b.paragraph_description(), "first line\nsecond line")
        b.paragraph(1)
        self.assertEqual(b.cursor, Position(1, 0))
        self.assertEqual(b.paragraph_description(), "first line\nsecond line")
        b.paragraph(1)
        self.assertEqual(b.cursor, Position(4, 0))
        self.assertEqual(b.paragraph_description(), "next line\nlast line")

    def test_paragraph_description_names_blank_block(self):
        b = EditorBuffer("one\n\n\ntwo")
        b.cursor = Position(1, 0)
        self.assertEqual(b.paragraph_description(), "blank")

    def test_visual_row_speaks_tabs_and_never_emits_terminal_controls(self):
        b = EditorBuffer("a\tb\x1bc")
        spoken = b.visual_row_description()
        self.assertEqual(spoken, "a tab b unicode 001B c")
        self.assertNotIn("\x1b", spoken)

    def test_character_under_caret_is_spoken_unambiguously(self):
        b = EditorBuffer("( \t")
        self.assertEqual(b.character_description(), "left parenthesis")
        b.cursor = Position(0, 1)
        self.assertEqual(b.character_description(), "space")
        b.cursor = Position(0, 2)
        self.assertEqual(b.character_description(), "tab")
        b.end()
        self.assertEqual(b.character_description(), "end of line")

    def test_unshifted_horizontal_move_collapses_selection(self):
        b = EditorBuffer("abcdef")
        for _ in range(3): b.right(selecting=True)
        b.left()
        self.assertEqual(b.cursor, Position(0, 0))
        self.assertIsNone(b.anchor)
        for _ in range(3): b.right(selecting=True)
        b.right()
        self.assertEqual(b.cursor, Position(0, 3))
        self.assertIsNone(b.anchor)


if __name__ == "__main__": unittest.main()
