"""Claude Code's official login, driven so the sign-in link can be shown as a QR code.

Runs `claude auth login --claudeai` (Claude subscription, no method picker)
with BROWSER pointed at a no-op, so no browser window opens on this computer.
Claude Code prints its official sign-in link; the user opens it on a phone,
signs in on Anthropic's site, and types the code shown there back into this
app, which passes it to Claude Code's own prompt. The launcher never sees or
stores tokens: Claude Code exchanges the code and saves credentials itself.
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional

from . import paths
from .process_utils import _hidden_kwargs, refreshed_env, strip_ansi

log = logging.getLogger(__name__)

URL_RE = re.compile(r"https://\S+")


def _short_path(path: Path) -> str:
    """8.3 path on Windows so a BROWSER value never contains spaces."""
    if sys.platform.startswith("win"):
        try:
            import ctypes

            buf = ctypes.create_unicode_buffer(1024)
            if ctypes.windll.kernel32.GetShortPathNameW(str(path), buf, 1024):
                return buf.value
        except (AttributeError, OSError):
            pass
    return str(path)


def noop_browser() -> str:
    """A BROWSER command that does nothing, so the link is never opened locally."""
    if not sys.platform.startswith("win"):
        return "true"
    script = paths.app_data_dir() / "no-browser.cmd"
    if not script.exists():
        script.write_text("@exit /b 0\r\n", encoding="ascii")
    return _short_path(script)


class LoginSession:
    """One run of `claude auth login --claudeai` with piped input/output."""

    def __init__(
        self,
        binary: Path,
        on_url: Callable[[str], None],
        on_output: Callable[[str], None],
        on_done: Callable[[int], None],
    ):
        self.binary = binary
        self.on_url = on_url
        self.on_output = on_output
        self.on_done = on_done
        self.proc: Optional[subprocess.Popen] = None
        self.url: Optional[str] = None
        self._buffer = ""

    def start(self) -> None:
        env = refreshed_env()
        env["BROWSER"] = noop_browser()
        self.proc = subprocess.Popen(
            [str(self.binary), "auth", "login", "--claudeai"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            **_hidden_kwargs(),
        )
        threading.Thread(target=self._read, name="login-reader", daemon=True).start()

    def _read(self) -> None:
        assert self.proc and self.proc.stdout
        fd = self.proc.stdout.fileno()
        while True:
            chunk = os.read(fd, 4096)
            if not chunk:
                break
            self._feed(strip_ansi(chunk.decode("utf-8", errors="replace")))
        self._flush()
        self.on_done(self.proc.wait())

    def _feed(self, text: str) -> None:
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._line(line.strip())
        # The "Paste code here >" prompt has no newline; surface it anyway.
        if self._buffer.rstrip().endswith(">"):
            self._flush()

    def _flush(self) -> None:
        if self._buffer.strip():
            self._line(self._buffer.strip())
        self._buffer = ""

    def _line(self, line: str) -> None:
        if not line:
            return
        match = URL_RE.search(line)
        if match and self.url is None:
            self.url = match.group(0)
            log.info("Sign-in link received")
            self.on_url(self.url)
            return
        self.on_output(line)

    def submit_code(self, code: str) -> None:
        if not self.proc or not self.proc.stdin or self.proc.poll() is not None:
            raise RuntimeError("The sign-in process is not running. Start sign-in again.")
        self.proc.stdin.write(code.strip().encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def cancel(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
