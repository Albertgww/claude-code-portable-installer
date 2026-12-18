"""Detecting, installing and updating Claude Code with the official installer."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from . import paths
from .platform_detect import PlatformInfo
from .process_utils import refreshed_env, run_capture, run_streaming

log = logging.getLogger(__name__)

ProgressCallback = Callable[[int, str], None]  # (percent 0-100, stage text)
LineCallback = Callable[[str], None]


class InstallError(RuntimeError):
    """Raised when the official installer fails or Claude Code can't be verified."""


@dataclass
class ClaudeStatus:
    installed: bool
    path: Optional[Path] = None
    version: str = ""

    def summary(self) -> str:
        if not self.installed:
            return "Not installed"
        return f"Installed - {self.version or 'unknown version'}"


def find_claude_binary() -> Optional[Path]:
    """Locate the claude executable on PATH (refreshed) or in default locations."""
    found = shutil.which("claude", path=refreshed_env().get("PATH"))
    if found:
        return Path(found)
    for candidate in paths.claude_binary_candidates():
        if candidate.is_file():
            return candidate
    return None


def get_version(binary: Path) -> str:
    try:
        result = run_capture([str(binary), "--version"], timeout=30)
    except (OSError, subprocess.TimeoutExpired) as exc:
        log.warning("claude --version failed: %s", exc)
        return ""
    return result.stdout.strip().splitlines()[0] if result.returncode == 0 and result.stdout.strip() else ""


def detect_claude() -> ClaudeStatus:
    binary = find_claude_binary()
    if binary is None:
        return ClaudeStatus(installed=False)
    version = get_version(binary)
    # A binary that can't report its version is treated as broken / not installed.
    return ClaudeStatus(installed=bool(version), path=binary, version=version)


def auth_logged_in(binary: Path) -> Optional[bool]:
    """Ask Claude Code itself whether a user is signed in. None = unknown.

    Uses the official `claude auth status` command; credentials are never read
    by this launcher.
    """
    try:
        result = run_capture([str(binary), "auth", "status", "--json"], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    try:
        data = json.loads(result.stdout or "{}")
    except json.JSONDecodeError:
        return None
    if isinstance(data, dict):
        for key in ("loggedIn", "logged_in", "authenticated"):
            if key in data:
                return bool(data[key])
    return None


# Rough progress milestones keyed on text the installer prints.
_MILESTONES = (
    ("download", 40, "Downloading Claude Code..."),
    ("verif", 60, "Verifying download..."),
    ("checksum", 60, "Verifying download..."),
    ("setting up", 70, "Setting up Claude Code..."),
    ("install", 75, "Installing..."),
    ("success", 90, "Finishing up..."),
)


def _progress_for(line: str, current: int) -> tuple[int, str] | None:
    lower = line.lower()
    for needle, percent, stage in _MILESTONES:
        if needle in lower and percent > current:
            return percent, stage
    return None


def install_claude(
    platform: PlatformInfo,
    on_line: LineCallback,
    on_progress: ProgressCallback,
    before_install: Callable[[], None] = lambda: None,
) -> ClaudeStatus:
    """Run the official installer for this OS. Skips work if already installed."""
    if not platform.supported:
        raise InstallError("This operating system is not supported by the official installer.")

    on_progress(5, "Checking for an existing installation...")
    status = detect_claude()
    if status.installed:
        on_line(f"Claude Code is already installed ({status.version}) at {status.path}. Skipping install.")
        on_progress(100, "Already installed")
        return status

    if not platform.is_windows and shutil.which("curl") is None:
        raise InstallError("curl is required by the official installer but was not found.")

    before_install()
    on_progress(15, "Downloading the official installer...")
    on_line(f"$ {platform.install_command}")

    progress = 15

    def handle(line: str) -> None:
        nonlocal progress
        on_line(line)
        step = _progress_for(line, progress)
        if step:
            progress = step[0]
            on_progress(*step)

    try:
        code = run_streaming(platform.install_argv, handle)
    except FileNotFoundError as exc:
        raise InstallError(f"Could not start the installer shell: {exc}") from exc
    except OSError as exc:
        raise InstallError(f"Installer failed to start: {exc}") from exc

    if code != 0:
        raise InstallError(f"The official installer exited with code {code}. See the log above.")

    on_progress(95, "Verifying installation...")
    status = detect_claude()
    if not status.installed:
        raise InstallError("Installer finished but the claude command could not be found or run.")
    on_line(f"Verified: {status.version} at {status.path}")
    on_progress(100, "Installed")
    return status


def update_claude(binary: Path, on_line: LineCallback) -> int:
    """Run the official `claude update` command."""
    on_line(f"$ claude update")
    return run_streaming([str(binary), "update"], on_line)
