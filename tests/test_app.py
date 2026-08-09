import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest

from fish_editor.app import App, HELP, main, restore_wsl_interop


class AppTests(unittest.TestCase):
    def make_app(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return App(Path(directory.name) / "note.txt")

    def dispatch_output(self, app, key, value=None):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            keep_running = app.dispatch(key, value)
        return keep_running, output.getvalue()

    def test_interop_command_does_nothing_privileged_when_active(self):
        from unittest import mock

        handler = mock.Mock()
        handler.exists.return_value = True
        with mock.patch.dict(os.environ, {"WSL_DISTRO_NAME": "Ubuntu"}), \
             mock.patch("fish_editor.app.WSL_INTEROP_HANDLER", handler), \
             mock.patch("fish_editor.app.subprocess.run") as run, \
             mock.patch("fish_editor.app.speech.announce", return_value=True) as announce, \
             mock.patch("fish_editor.app.speech.close"):
            restore_wsl_interop()
        run.assert_not_called()
        announce.assert_called_once_with("WSL interop is already active", "interop")

    def test_interop_command_restarts_and_verifies_service(self):
        from unittest import mock

        handler = mock.Mock()
        handler.exists.side_effect = [False, True]
        result = mock.Mock(returncode=0)
        with mock.patch.dict(os.environ, {"WSL_DISTRO_NAME": "Ubuntu"}), \
             mock.patch("fish_editor.app.WSL_INTEROP_HANDLER", handler), \
             mock.patch("fish_editor.app.subprocess.run", return_value=result) as run, \
             mock.patch("fish_editor.app.speech.announce", return_value=True) as announce, \
             mock.patch("fish_editor.app.speech.close"):
            restore_wsl_interop()
        run.assert_called_once_with(
            ["sudo", "systemctl", "restart", "fish-wsl-interop.service"], check=False
        )
        announce.assert_called_once_with("WSL interop restored", "interop")

    def test_interop_command_rejects_failed_or_ineffective_service(self):
        from unittest import mock

        handler = mock.Mock()
        handler.exists.return_value = False
        with mock.patch.dict(os.environ, {"WSL_DISTRO_NAME": "Ubuntu"}), \
             mock.patch("fish_editor.app.WSL_INTEROP_HANDLER", handler), \
             mock.patch("fish_editor.app.subprocess.run", return_value=mock.Mock(returncode=1)):
            with self.assertRaisesRegex(SystemExit, "could not restart"):
                restore_wsl_interop()

        with mock.patch.dict(os.environ, {"WSL_DISTRO_NAME": "Ubuntu"}), \
             mock.patch("fish_editor.app.WSL_INTEROP_HANDLER", handler), \
             mock.patch("fish_editor.app.subprocess.run", return_value=mock.Mock(returncode=0)):
            with self.assertRaisesRegex(SystemExit, "still missing"):
                restore_wsl_interop()

    def test_fish_interop_cli_routes_to_recovery(self):
        from unittest import mock

        with mock.patch("sys.argv", ["fish", "interop"]), \
             mock.patch("fish_editor.app.restore_wsl_interop") as restore:
            main()
        restore.assert_called_once_with()

    def test_typing_is_announced_for_screen_reader(self):
        app = self.make_app()
        _, output = self.dispatch_output(app, "text", "a")
        self.assertEqual(output, "a\n")
        self.assertNotIn("Line", output)
        self.assertNotIn("column", output)

    def test_navigation_never_emits_an_empty_line_before_content(self):
        app = self.make_app()
        app.buffer.insert("first\nsecond")
        app.buffer.home(document=True)

        announcements = []
        for key in ("right", "right", "down", "left"):
            _, output = self.dispatch_output(app, key)
            announcements.append(output)

        self.assertEqual(announcements, ["f\n", "i\n", "second\n", "e\n"])
        self.assertTrue(all(not output.startswith(("\r", "\n")) for output in announcements))

    def test_speech_does_not_move_caret_to_an_empty_line(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            App.speak("letter")
        self.assertEqual(output.getvalue(), "letter\n")

    def test_terminal_fallback_is_a_readable_line(self):
        from unittest import mock

        output = io.StringIO()
        with mock.patch.object(output, "isatty", return_value=True), contextlib.redirect_stdout(output):
            App.speak("letter")
        self.assertEqual(output.getvalue(), "letter\n")

    def test_whitespace_is_named(self):
        app = self.make_app()
        _, output = self.dispatch_output(app, "text", " ")
        self.assertEqual(output.strip(), "space")
        _, output = self.dispatch_output(app, "enter")
        self.assertEqual(output.strip(), "new line")
        _, output = self.dispatch_output(app, "text", ".")
        self.assertEqual(output.strip(), "full stop")

    def test_space_speaks_completed_word_then_space(self):
        app = self.make_app()
        app.buffer.insert("hello")
        _, output = self.dispatch_output(app, "text", " ")
        self.assertEqual(output.strip(), "hello space")

    def test_backspace_speaks_only_removed_character(self):
        app = self.make_app()
        app.buffer.insert("ab")
        _, output = self.dispatch_output(app, "backspace")
        self.assertEqual(output.strip(), "b")
        self.assertNotIn("deleted", output.lower())

    def test_ctrl_arrows_speak_complete_destination_words(self):
        app = self.make_app()
        app.buffer.insert("one two three")
        app.buffer.home(document=True)

        _, output = self.dispatch_output(app, "ctrl-right")
        self.assertEqual(output.strip(), "two")
        _, output = self.dispatch_output(app, "ctrl-right")
        self.assertEqual(output.strip(), "three")
        _, output = self.dispatch_output(app, "ctrl-left")
        self.assertEqual(output.strip(), "two")
        _, output = self.dispatch_output(app, "ctrl-left")
        self.assertEqual(output.strip(), "one")
        _, output = self.dispatch_output(app, "ctrl-left")
        self.assertEqual(output.strip(), "start of file")

    def test_ctrl_vertical_speaks_complete_destination_paragraph(self):
        app = self.make_app()
        app.buffer.insert("first line\nsecond line\n\nnext line\nlast line")
        app.buffer.home(document=True)

        _, output = self.dispatch_output(app, "ctrl-down")
        self.assertEqual(output.strip(), "first line\nsecond line")
        _, output = self.dispatch_output(app, "ctrl-down")
        self.assertEqual(output.strip(), "next line\nlast line")
        _, output = self.dispatch_output(app, "ctrl-up")
        self.assertEqual(output.strip(), "next line\nlast line")
        _, output = self.dispatch_output(app, "ctrl-up")
        self.assertEqual(output.strip(), "first line\nsecond line")

    def test_save_and_safe_discard_confirmation(self):
        app = self.make_app()
        app.dispatch("text", "x")
        keep_running, output = self.dispatch_output(app, "ctrl-q")
        self.assertTrue(keep_running)
        self.assertIn("unsaved changes", output)
        keep_running, _ = self.dispatch_output(app, "ctrl-q")
        self.assertFalse(keep_running)
        self.assertFalse(app.path.exists())

        app = self.make_app()
        app.dispatch("text", "saved")
        self.dispatch_output(app, "ctrl-s")
        self.assertEqual(app.path.read_text(encoding="utf-8"), "saved")
        keep_running, _ = self.dispatch_output(app, "ctrl-q")
        self.assertFalse(keep_running)

    def test_quit_confirmation_uses_controller(self):
        from unittest import mock

        app = self.make_app()
        with mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            self.assertFalse(app.dispatch("ctrl-q", None))
            announce.assert_called_with("closed", "ctrl-q")

        app = self.make_app()
        app.buffer.insert("changed")
        with mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            self.assertTrue(app.dispatch("ctrl-q", None))
            announce.assert_called_with(
                "unsaved changes. Control Q again to discard, or Control S to save",
                "ctrl-q-warning",
            )
            self.assertFalse(app.dispatch("ctrl-q", None))
            announce.assert_called_with("changes discarded. closed", "ctrl-q")

    def test_save_preserves_windows_line_endings_and_utf8_bom(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "windows.txt"
        path.write_bytes(b"\xef\xbb\xbfone\r\ntwo\r\n")
        app = App(path)
        app.buffer.end(document=True)
        app.buffer.insert("three")
        self.dispatch_output(app, "ctrl-s")
        self.assertEqual(path.read_bytes(), b"\xef\xbb\xbfone\r\ntwo\r\nthree")

    def test_selection_navigation_and_clipboard_dispatch(self):
        app = self.make_app()
        app.buffer.insert("one two")
        app.buffer.home()
        for _ in range(3): app.dispatch("shift-right", None)
        _, output = self.dispatch_output(app, "ctrl-c")
        self.assertTrue(output.strip().endswith("copied"))
        app.dispatch("ctrl-end", None)
        self.dispatch_output(app, "ctrl-v")
        self.assertEqual(app.buffer.text, "one twoone")

    def test_copy_cut_paste_have_distinct_controller_events(self):
        from unittest import mock

        app = self.make_app()
        app.buffer.insert("copy me")
        app.buffer.select_all()
        with mock.patch("fish_editor.app.App.publish_clipboard"), \
             mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            app.dispatch("ctrl-c", None)
            announce.assert_called_with("copied", "ctrl-c")
            app.dispatch("ctrl-x", None)
            announce.assert_called_with("cut", "ctrl-x")
            app.dispatch("ctrl-v", None)
            announce.assert_called_with("pasted", "ctrl-v")
        self.assertEqual(app.buffer.text, "copy me")

    def test_system_paste_is_one_announced_edit(self):
        app = self.make_app()
        _, output = self.dispatch_output(app, "system-paste", "one\ntwo")
        self.assertEqual(app.buffer.text, "one\ntwo")
        self.assertEqual(output.strip(), "pasted")

    def test_vertical_move_refreshes_wrap_width(self):
        from unittest import mock

        app = self.make_app()
        with mock.patch("fish_editor.app.shutil.get_terminal_size", return_value=os.terminal_size((48, 20))):
            self.dispatch_output(app, "down")
        self.assertEqual(app.buffer.wrap_width, 47)

    def test_escape_clears_selection_without_inserting_control_text(self):
        app = self.make_app()
        app.buffer.insert("abc")
        app.buffer.home()
        app.buffer.right(selecting=True)
        _, output = self.dispatch_output(app, "escape")
        self.assertEqual(app.buffer.text, "abc")
        self.assertIsNone(app.buffer.anchor)
        self.assertEqual(output.strip(), "selection cleared")

    def test_horizontal_reads_character_and_vertical_reads_content(self):
        app = self.make_app()
        app.buffer.insert("first\nsecond line")
        app.buffer.home(document=True)
        _, output = self.dispatch_output(app, "right")
        self.assertEqual(output.strip(), "f")
        _, output = self.dispatch_output(app, "down")
        self.assertEqual(output.strip(), "second line")

    def test_core_editing_events_are_labeled_for_nvda_diagnostics(self):
        from unittest import mock

        app = self.make_app()
        app.buffer.insert("ab\nline")
        app.buffer.home(document=True)
        with mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            app.dispatch("right", None)
            announce.assert_called_with("a", "right")
            app.dispatch("left", None)
            announce.assert_called_with("a", "left")
            app.dispatch("text", "x")
            announce.assert_called_with("x", "typing")
            app.dispatch("backspace", None)
            announce.assert_called_with("x", "backspace")
            app.dispatch("down", None)
            announce.assert_called_with("line", "down")

    def test_f2_toggles_terse_line_numbers(self):
        app = self.make_app()
        app.buffer.insert("first\nsecond")
        app.buffer.home(document=True)
        _, output = self.dispatch_output(app, "toggle-line-numbers")
        self.assertEqual(output.strip(), "line numbers on")
        _, output = self.dispatch_output(app, "down")
        self.assertEqual(output.strip(), "2, second")

    def test_f1_routes_complete_help_through_controller(self):
        from unittest import mock

        app = self.make_app()
        with mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            app.dispatch("help", None)
        announce.assert_called_once_with(HELP, "help")

    def test_advertised_navigation_bindings_have_specific_controller_events(self):
        from unittest import mock

        app = self.make_app()
        app.buffer.insert("one two\nthree four")
        app.buffer.home(document=True)
        keys_and_events = (
            ("left", "left"), ("right", "right"),
            ("up", "up"), ("down", "down"),
            ("home", "home"), ("end", "end"),
            ("ctrl-home", "ctrl-home"), ("ctrl-end", "ctrl-end"),
            ("ctrl-left", "ctrl-left"), ("ctrl-right", "ctrl-right"),
            ("ctrl-up", "ctrl-up"), ("ctrl-down", "ctrl-down"),
        )
        with mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            for key, event in keys_and_events:
                app.dispatch(key, None)
                self.assertEqual(announce.call_args.args[1], event, key)

    def test_all_shift_navigation_variants_use_controller(self):
        from unittest import mock

        keys = (
            "shift-left", "shift-right", "shift-up", "shift-down",
            "shift-home", "shift-end", "ctrl-shift-left", "ctrl-shift-right",
            "ctrl-shift-up", "ctrl-shift-down", "ctrl-shift-home", "ctrl-shift-end",
        )
        with mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            for key in keys:
                app = self.make_app()
                app.buffer.insert("one two\nthree four\nfive six")
                app.buffer.cursor = app.buffer.position(8)
                app.dispatch(key, None)
                self.assertEqual(announce.call_args.args[1], key, key)

    def test_advertised_commands_use_specific_controller_events(self):
        from unittest import mock

        app = self.make_app()
        app.buffer.insert("copy me")
        controller = mock.Mock(backend="nvda-controller-wsl", last_delivery="ACK")
        with mock.patch("fish_editor.app.App.publish_clipboard"), \
             mock.patch("fish_editor.app.speech.initialize", return_value=controller), \
             mock.patch("fish_editor.app.speech.announce", return_value=True) as announce:
            for key, event in (
                ("ctrl-a", "ctrl-a"), ("ctrl-c", "ctrl-c"),
                ("ctrl-x", "ctrl-x"), ("ctrl-v", "ctrl-v"),
                ("ctrl-s", "ctrl-s"),
                ("toggle-line-numbers", "toggle-line-numbers"),
                ("accessibility-diagnostics", "diagnostic-status"),
            ):
                app.dispatch(key, None)
                self.assertEqual(announce.call_args.args[1], event, key)

    def test_vertical_speech_uses_complete_word_wrapped_segment(self):
        from unittest import mock

        app = self.make_app()
        app.buffer.insert("one two three four five six")
        app.buffer.home(document=True)
        with mock.patch("fish_editor.app.shutil.get_terminal_size", return_value=os.terminal_size((21, 20))):
            _, output = self.dispatch_output(app, "down")
        self.assertEqual(output.strip(), "five six")


if __name__ == "__main__": unittest.main()
