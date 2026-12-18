"""Filesystem locations used by the launcher.

All launcher data lives on the host computer (never on the USB drive), inside a
single folder owned by this app, so cleanup can remove it safely.
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
from pathlib import Path

from . import APP_ID

MARKER_FILE = ".claude-portable-installer"
LOG_NAME = "launcher.log"
RECORD_NAME = "install-record.json"


def home() -> Path:
    return Path(os.path.expanduser("~"))


def app_data_dir(create: bool = True) -> Path:
    """Host-side folder for logs and the install record (created on demand)."""
    override = os.environ.get("CLAUDE_PORTABLE_DATA_DIR")  # used by tests
    if override:
        base = Path(override)
    elif sys.platform.startswith("win"):
        base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir())
    else:
        base = Path(os.environ.get("XDG_STATE_HOME") or home() / ".local" / "state")
    folder = base / APP_ID
    if not create:
        return folder
    folder.mkdir(parents=True, exist_ok=True)
    marker = folder / MARKER_FILE
    if not marker.exists():
        marker.write_text("Created by Claude Code Portable Installer. Safe to delete.\n", encoding="utf-8")
    return folder


def claude_binary_candidates() -> list[Path]:
    """Default locations of the native Claude Code binary."""
    if sys.platform.startswith("win"):
        return [home() / ".local" / "bin" / "claude.exe"]
    return [home() / ".local" / "bin" / "claude", home() / ".claude" / "local" / "claude"]


def native_install_paths() -> dict[str, Path]:
    """Paths created by the official native installer (per the uninstall docs)."""
    exe = "claude.exe" if sys.platform.startswith("win") else "claude"
    return {
        "local_bin": home() / ".local" / "bin",
        "binary": home() / ".local" / "bin" / exe,
        "share": home() / ".local" / "share" / "claude",
        "config_dir": home() / ".claude",
        "config_file": home() / ".claude.json",
    }


def executable_location() -> Path:
    """Where the launcher itself is running from (the .exe on the USB drive)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve()
    return Path(__file__).resolve().parent


def setup_logging() -> Path:
    log_path = app_data_dir() / LOG_NAME
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(log_path, encoding="utf-8")],
    )
    return log_path
