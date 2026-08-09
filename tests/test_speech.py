import contextlib
import io
from pathlib import Path
import tempfile
from unittest import mock
import unittest

from fish_editor import speech


class SpeechTests(unittest.TestCase):
    def tearDown(self):
        speech._controller = None

    def test_direct_nvda_output_suppresses_terminal_echo(self):
        controller = mock.Mock()
        controller.speak.return_value = True
        speech._controller = controller
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            speech.announce("current letter")
        controller.speak.assert_called_once_with("current letter", "status")
        self.assertEqual(output.getvalue(), "")

    def test_failed_nvda_output_uses_readable_terminal_fallback(self):
        controller = mock.Mock()
        controller.speak.return_value = False
        speech._controller = controller
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            speech.announce("current line")
        self.assertEqual(output.getvalue(), "current line\n")

    def make_wsl_controller(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        controller = speech.NvdaController.__new__(speech.NvdaController)
        controller._library = None
        controller._helper = mock.Mock()
        controller._helper.poll.return_value = None
        controller._helper.stdin = io.StringIO()
        controller.backend = "nvda-controller-wsl"
        controller.detail = "test helper"
        controller.last_delivery = "none"
        controller.log_path = Path(directory.name) / "accessibility.log"
        return controller

    def test_wsl_delivery_requires_positive_nvda_acknowledgement(self):
        controller = self.make_wsl_controller()
        acknowledgement = "ACK\tright\tcancel=0\tspeak=0\tbraille=0"
        with mock.patch.object(controller, "_readline", return_value=acknowledgement):
            self.assertTrue(controller.speak("a", "right"))
        request = controller._helper.stdin.getvalue()
        self.assertTrue(request.startswith("right\t"))
        self.assertIn("ACK", controller.last_delivery)
        self.assertIn("DELIVERY ACK", controller.log_path.read_text(encoding="utf-8"))

    def test_wsl_timeout_is_not_reported_as_success(self):
        controller = self.make_wsl_controller()
        with mock.patch.object(controller, "_readline", return_value=None):
            self.assertFalse(controller.speak("a", "left"))
        self.assertIn("timeout", controller.last_delivery)


if __name__ == "__main__": unittest.main()
