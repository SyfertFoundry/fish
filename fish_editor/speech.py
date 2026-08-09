"""Acknowledged direct NVDA announcements, with a terminal fallback."""

from __future__ import annotations

import base64
import ctypes
from datetime import datetime, timezone
import errno
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "windows" / "nvda_speech.ps1"


class NvdaController:
    """Use NVDA's official Controller Client from Windows or WSL."""

    def __init__(self) -> None:
        self._library = None
        self._helper: subprocess.Popen[str] | None = None
        self.backend = "terminal-fallback"
        self.detail = "NVDA controller has not been detected"
        self.last_delivery = "none"
        self.log_path = Path(os.environ.get("FISH_ACCESSIBILITY_LOG", "/tmp/fish-accessibility.log"))
        if os.name == "nt":
            self._initialize_windows()
        elif os.environ.get("WSL_DISTRO_NAME"):
            self._initialize_wsl()
        else:
            self.detail = "not running on native Windows or WSL"
        self._record(f"START backend={self.backend} detail={self.detail}")

    def _record(self, message: str) -> None:
        """Append transport metadata only; never record document content."""
        try:
            timestamp = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
            with self.log_path.open("a", encoding="utf-8") as log:
                log.write(f"{timestamp} pid={os.getpid()} {message}\n")
        except OSError:
            pass

    def _initialize_windows(self) -> None:
        controller = Path(os.environ.get("LOCALAPPDATA", "")) / "Fish" / "nvdaControllerClient.dll"
        if not controller.exists():
            self.detail = f"controller DLL is missing: {controller}"
            return
        try:
            library = ctypes.WinDLL(str(controller))
            library.nvdaController_speakText.argtypes = [ctypes.c_wchar_p]
            library.nvdaController_brailleMessage.argtypes = [ctypes.c_wchar_p]
            result = library.nvdaController_testIfRunning()
            if result != 0:
                self.detail = f"NVDA testIfRunning returned Windows error {result}"
                return
            self._library = library
            self.backend = "nvda-controller-native"
            self.detail = f"connected using {controller}"
        except (OSError, AttributeError) as error:
            self.detail = f"could not load controller DLL: {error}"

    @staticmethod
    def _readline(process: subprocess.Popen[str], timeout: float) -> str | None:
        if process.stdout is None:
            return None
        ready, _, _ = select.select([process.stdout], [], [], timeout)
        if not ready:
            return None
        line = process.stdout.readline()
        return line.rstrip("\r\n").lstrip("\ufeff") if line else None

    def _initialize_wsl(self) -> None:
        handler_directory = Path("/proc/sys/fs/binfmt_misc")
        handlers = sorted(path.name for path in handler_directory.glob("WSLInterop*"))
        if not handlers:
            self.detail = (
                "WSL Windows-executable interop is unavailable: no WSLInterop "
                "binfmt handler is registered"
            )
            return
        powershell = shutil.which("powershell.exe")
        if not powershell:
            self.detail = "powershell.exe is not available through WSL interop"
            return
        try:
            helper = subprocess.run(
                ["wslpath", "-w", str(HELPER)], capture_output=True, text=True,
                timeout=2, check=True,
            ).stdout.strip()
            self._helper = subprocess.Popen(
                [
                    powershell, "-NoLogo", "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-File", helper,
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
            response = self._readline(self._helper, 8.0)
            if response == "READY\t0":
                self.backend = "nvda-controller-wsl"
                self.detail = "persistent PowerShell helper connected to NVDA"
                return
            self.detail = response or "NVDA helper exited or timed out before its handshake"
            self.close()
        except OSError as error:
            if error.errno == errno.ENOEXEC:
                self.detail = "WSL rejected powershell.exe: Windows-executable interop is broken"
            else:
                self.detail = f"could not start NVDA helper: {error}"
            self.close()
        except subprocess.SubprocessError as error:
            self.detail = f"could not start NVDA helper: {error}"
            self.close()

    @property
    def available(self) -> bool:
        if self._library is not None:
            return True
        return self._helper is not None and self._helper.poll() is None

    def speak(self, message: str, event: str = "status") -> bool:
        started = time.monotonic()
        if self._library is not None:
            running = self._library.nvdaController_testIfRunning()
            if running != 0:
                self.last_delivery = f"{event}: NVDA unavailable, error {running}"
                return False
            cancel = self._library.nvdaController_cancelSpeech()
            spoken = self._library.nvdaController_speakText(message)
            braille = self._library.nvdaController_brailleMessage(message)
            elapsed = round((time.monotonic() - started) * 1000)
            self.last_delivery = (
                f"{event}: cancel={cancel}, speak={spoken}, braille={braille}, {elapsed} ms"
            )
            self._record("DELIVERY " + self.last_delivery)
            return spoken == 0
        process = self._helper
        if process is not None and process.poll() is None and process.stdin:
            try:
                payload = base64.b64encode(message.encode("utf-8")).decode("ascii")
                process.stdin.write(event + "\t" + payload + "\n")
                process.stdin.flush()
                response = self._readline(process, 2.0)
                elapsed = round((time.monotonic() - started) * 1000)
                self.last_delivery = f"{response or 'timeout'}; {elapsed} ms"
                self._record("DELIVERY " + self.last_delivery)
                return response is not None and response.startswith("ACK\t") and "\tspeak=0\t" in response
            except (BrokenPipeError, OSError) as error:
                self.last_delivery = f"{event}: helper pipe failed: {error}"
                self._record("DELIVERY " + self.last_delivery)
                self.close()
        return False

    def report(self) -> str:
        platform = "native Windows" if os.name == "nt" else (
            f"WSL ({os.environ.get('WSL_DISTRO_NAME')})" if os.environ.get("WSL_DISTRO_NAME") else sys.platform
        )
        lines = [
            f"platform: {platform}",
            f"backend: {self.backend}",
            f"connection: {self.detail}",
            f"last delivery: {self.last_delivery}",
            f"helper: {HELPER}",
            f"diagnostic log: {self.log_path}",
        ]
        if os.environ.get("WSL_DISTRO_NAME"):
            handlers = sorted(path.name for path in Path("/proc/sys/fs/binfmt_misc").glob("WSLInterop*"))
            lines.insert(2, "WSL interop handlers: " + (", ".join(handlers) if handlers else "none"))
            socket = os.environ.get("WSL_INTEROP", "not set")
            lines.insert(3, f"WSL interop socket: {socket}")
        return "\n".join(lines)

    def close(self) -> None:
        process, self._helper = self._helper, None
        if process is not None:
            if process.stdin:
                try: process.stdin.close()
                except OSError: pass
            if process.poll() is None:
                process.terminate()


_controller: NvdaController | None = None


def initialize() -> NvdaController:
    global _controller
    if _controller is None:
        _controller = NvdaController()
    return _controller


def announce(message: str, event: str = "status") -> bool:
    """Speak through NVDA, or emit a readable line when unavailable."""
    controller = initialize()
    if controller.speak(message, event):
        return True
    print(message, flush=True)
    return False


def diagnostic_report(test_speech: bool = False) -> str:
    controller = initialize()
    acknowledged = None
    if test_speech:
        acknowledged = controller.speak("Fish NVDA controller test", "diagnostic")
    report = controller.report()
    if acknowledged is not None:
        report += "\ntest delivery acknowledged: " + ("yes" if acknowledged else "no")
    return report


def close() -> None:
    global _controller
    if _controller is not None:
        _controller.close()
        _controller = None
