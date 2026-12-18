"""Opening Claude Code (and its official login flow) in a real terminal window."""

from __future__ import annotations

import logging
import shlex
import shutil
import subprocess
from pathlib import Path
from typing import Sequence

from .platform_detect import OSKind, PlatformInfo
from .process_utils import refreshed_env

log = logging.getLogger(__name__)


class LaunchError(RuntimeError):
    pass


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _open_windows_console(args: Sequence[str], cwd: Path, title: str) -> None:
    exe, rest = args[0], " ".join(_ps_quote(a) for a in args[1:])
    script = (
        f"$Host.UI.RawUI.WindowTitle = {_ps_quote(title)}; "
        f"Set-Location -LiteralPath {_ps_quote(str(cwd))}; "
        f"& {_ps_quote(exe)} {rest}"
    )
    subprocess.Popen(
        ["powershell.exe", "-NoExit", "-NoProfile", "-Command", script],
        cwd=str(cwd),
        env=refreshed_env_without_no_color(),
        creationflags=subprocess.CREATE_NEW_CONSOLE,
    )


def refreshed_env_without_no_color() -> dict[str, str]:
    env = refreshed_env()
    env.pop("NO_COLOR", None)  # Interactive sessions should keep colours.
    return env


def _open_macos_terminal(args: Sequence[str], cwd: Path) -> None:
    command = f"cd {shlex.quote(str(cwd))} && {shlex.join(args)}"
    apple = f'tell application "Terminal" to do script "{command.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"'
    subprocess.Popen(["osascript", "-e", apple, "-e", 'tell application "Terminal" to activate'])


def _open_linux_terminal(args: Sequence[str], cwd: Path) -> None:
    command = f"cd {shlex.quote(str(cwd))} && {shlex.join(args)}; exec bash"
    for term, prefix in (
        ("x-terminal-emulator", ["-e"]),
        ("gnome-terminal", ["--"]),
        ("konsole", ["-e"]),
        ("xfce4-terminal", ["-x"]),
        ("xterm", ["-e"]),
    ):
        if shutil.which(term):
            subprocess.Popen([term, *prefix, "bash", "-c", command], env=refreshed_env_without_no_color())
            return
    raise LaunchError(
        "No graphical terminal was found. Open a terminal and run:\n  " + shlex.join(args)
    )


def open_in_terminal(platform: PlatformInfo, args: Sequence[str], cwd: Path, title: str = "Claude Code") -> None:
    if not cwd.is_dir():
        raise LaunchError(f"Folder does not exist: {cwd}")
    log.info("Opening terminal: %s (cwd=%s)", args, cwd)
    try:
        if platform.kind is OSKind.WINDOWS:
            _open_windows_console(args, cwd, title)
        elif platform.kind is OSKind.MACOS:
            _open_macos_terminal(args, cwd)
        elif platform.kind in (OSKind.LINUX, OSKind.WSL):
            _open_linux_terminal(args, cwd)
        else:
            raise LaunchError("Unsupported operating system.")
    except OSError as exc:
        raise LaunchError(f"Could not open a terminal: {exc}") from exc


def launch_claude(platform: PlatformInfo, binary: Path, cwd: Path) -> None:
    """Start an interactive Claude Code session. On first run it asks the user to log in."""
    open_in_terminal(platform, [str(binary)], cwd, "Claude Code")


def launch_login(platform: PlatformInfo, binary: Path, cwd: Path) -> None:
    """Start Claude Code's official login flow (opens Anthropic's sign-in page)."""
    open_in_terminal(platform, [str(binary), "auth", "login"], cwd, "Claude Code - Sign in")


def open_url(url: str) -> None:
    import webbrowser

    webbrowser.open(url)
