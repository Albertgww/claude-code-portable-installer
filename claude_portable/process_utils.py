"""Helpers for running child processes without flashing console windows."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import Callable, Sequence

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")


def _hidden_kwargs() -> dict:
    if sys.platform.startswith("win"):
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": startupinfo}
    return {}


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


def refreshed_env() -> dict[str, str]:
    """Environment with an up-to-date PATH.

    Installers may change the user PATH in the registry after this process
    started; re-read it so newly installed tools can be found.
    """
    env = dict(os.environ)
    if sys.platform.startswith("win"):
        try:
            import winreg

            parts: list[str] = []
            for root, key in (
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                (winreg.HKEY_CURRENT_USER, "Environment"),
            ):
                try:
                    with winreg.OpenKey(root, key) as handle:
                        value, _ = winreg.QueryValueEx(handle, "Path")
                        parts.append(os.path.expandvars(value))
                except OSError:
                    continue
            if parts:
                env["PATH"] = os.pathsep.join(parts + [env.get("PATH", "")])
        except ImportError:
            pass
    env["NO_COLOR"] = "1"
    return env


def run_capture(argv: Sequence[str], timeout: float = 30) -> subprocess.CompletedProcess:
    """Run a command quietly and capture its output as text."""
    return subprocess.run(
        list(argv),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=refreshed_env(),
        stdin=subprocess.DEVNULL,
        **_hidden_kwargs(),
    )


def run_streaming(
    argv: Sequence[str],
    on_line: Callable[[str], None],
    cancel_check: Callable[[], bool] = lambda: False,
) -> int:
    """Run a command, calling on_line for every output line. Returns exit code."""
    proc = subprocess.Popen(
        list(argv),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        env=refreshed_env(),
        **_hidden_kwargs(),
    )
    assert proc.stdout is not None
    for raw in iter(proc.stdout.readline, b""):
        line = strip_ansi(raw.decode("utf-8", errors="replace")).rstrip()
        if line:
            on_line(line)
        if cancel_check():
            proc.terminate()
            break
    proc.stdout.close()
    return proc.wait()
