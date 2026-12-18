"""Optional cleanup and USB-removal detection.

Safety rules enforced here:
  * Only paths that this launcher's install created are ever removed. Before
    running the installer, a snapshot records which Claude Code paths already
    existed; anything that pre-existed is never touched.
  * Only the exact paths named in Anthropic's uninstall docs are candidates.
  * Symlinks are unlinked, never followed.
  * Sign-out uses Claude Code's own `claude auth logout`; credentials are never
    read, copied or deleted by this launcher directly.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import paths
from .process_utils import run_capture

log = logging.getLogger(__name__)

# Keys of paths.native_install_paths() that uninstall may remove.
UNINSTALL_KEYS = ("binary", "share")
SETTINGS_KEYS = ("config_dir", "config_file")


@dataclass
class InstallRecord:
    """Which Claude Code paths existed before this launcher ran the installer."""

    pre_existing: dict[str, bool] = field(default_factory=dict)
    created_at: float = 0.0

    @classmethod
    def path(cls) -> Path:
        return paths.app_data_dir(create=False) / paths.RECORD_NAME

    @classmethod
    def load(cls) -> Optional["InstallRecord"]:
        try:
            data = json.loads(cls.path().read_text(encoding="utf-8"))
            return cls(pre_existing={k: bool(v) for k, v in data["pre_existing"].items()},
                       created_at=float(data.get("created_at", 0)))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def save(self) -> None:
        paths.app_data_dir(create=True)
        self.path().write_text(
            json.dumps({"pre_existing": self.pre_existing, "created_at": self.created_at}, indent=2),
            encoding="utf-8",
        )

    @classmethod
    def snapshot_before_install(cls) -> "InstallRecord":
        """Record pre-existing paths. Keeps the first snapshot if one exists."""
        existing = cls.load()
        if existing is not None:
            return existing
        record = cls(
            pre_existing={k: os.path.lexists(p) for k, p in paths.native_install_paths().items()},
            created_at=time.time(),
        )
        record.save()
        log.info("Install snapshot: %s", record.pre_existing)
        return record

    def removable(self, keys: tuple[str, ...]) -> list[Path]:
        """Paths among `keys` that this launcher created and that still exist."""
        all_paths = paths.native_install_paths()
        result = []
        for key in keys:
            # Missing key => unknown => treat as pre-existing (never delete).
            if self.pre_existing.get(key, True):
                continue
            target = all_paths[key]
            if os.path.lexists(target):
                result.append(target)
        return result


@dataclass
class CleanupOptions:
    sign_out: bool = False
    uninstall: bool = False
    remove_settings: bool = False
    remove_launcher_data: bool = True


def _remove_path(target: Path, report: Callable[[str], None]) -> bool:
    try:
        if target.is_symlink() or target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)
        report(f"Removed {target}")
        return True
    except FileNotFoundError:
        return True
    except OSError as exc:
        report(f"Could not remove {target}: {exc} (is Claude Code still running?)")
        return False


def _remove_dir_if_empty(folder: Path, report: Callable[[str], None]) -> None:
    try:
        if folder.is_dir() and not folder.is_symlink() and not any(folder.iterdir()):
            folder.rmdir()
            report(f"Removed empty folder {folder}")
    except OSError:
        pass


def sign_out(binary: Optional[Path], report: Callable[[str], None]) -> None:
    if binary is None or not binary.exists():
        report("Sign-out skipped: Claude Code not found.")
        return
    try:
        result = run_capture([str(binary), "auth", "logout"], timeout=60)
        out = (result.stdout + result.stderr).strip()
        report(out or ("Signed out." if result.returncode == 0 else f"Sign-out exited with {result.returncode}"))
    except (OSError, subprocess.TimeoutExpired) as exc:
        report(f"Sign-out failed: {exc}")


def run_cleanup(options: CleanupOptions, binary: Optional[Path], report: Callable[[str], None]) -> None:
    """Perform the selected cleanup steps. Never touches pre-existing files."""
    record = InstallRecord.load()

    if options.sign_out:
        sign_out(binary, report)

    if options.uninstall or options.remove_settings:
        if record is None:
            report("Nothing to uninstall: Claude Code was not installed by this launcher on this computer.")
        else:
            keys: tuple[str, ...] = ()
            if options.uninstall:
                keys += UNINSTALL_KEYS
            if options.remove_settings:
                keys += SETTINGS_KEYS
            targets = record.removable(keys)
            if not targets:
                report("No launcher-created Claude Code files to remove.")
            for target in targets:
                _remove_path(target, report)
            if options.uninstall and not record.pre_existing.get("local_bin", True):
                _remove_dir_if_empty(paths.native_install_paths()["local_bin"], report)

    if options.remove_launcher_data:
        remove_launcher_data(report)
    report("Cleanup finished.")


def _detach_file_logging() -> None:
    """Close log file handles so the log can be deleted; keep logging harmless."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if isinstance(handler, logging.FileHandler):
            root.removeHandler(handler)
            handler.close()
    if not root.handlers:
        root.addHandler(logging.NullHandler())


def remove_launcher_data(report: Callable[[str], None]) -> None:
    """Delete this launcher's own host folder (identified by its marker file).

    The install record is kept while launcher-installed Claude Code files still
    exist, so they can still be uninstalled safely later.
    """
    folder = paths.app_data_dir(create=False)
    if not folder.is_dir():
        report("No launcher data to remove.")
        return
    if not (folder / paths.MARKER_FILE).exists():
        report(f"Skipped {folder}: marker file missing.")
        return
    record = InstallRecord.load()
    keep_record = record is not None and bool(record.removable(UNINSTALL_KEYS + SETTINGS_KEYS))
    _detach_file_logging()
    if keep_record:
        for item in folder.iterdir():
            if item.name not in (paths.RECORD_NAME, paths.MARKER_FILE):
                _remove_path(item, lambda _msg: None)
        report(f"Removed launcher logs from {folder} (kept install record for a later uninstall).")
    else:
        shutil.rmtree(folder, ignore_errors=True)
        report(f"Removed launcher data folder {folder}")


# --------------------------------------------------------------------------- USB


def drive_root(path: Path) -> Optional[Path]:
    anchor = path.anchor
    return Path(anchor) if anchor else None


def is_removable_drive(root: Path) -> bool:
    if not sys.platform.startswith("win"):
        return str(root).startswith(("/media/", "/run/media/", "/Volumes/"))
    try:
        import ctypes

        DRIVE_REMOVABLE = 2
        return ctypes.windll.kernel32.GetDriveTypeW(str(root)) == DRIVE_REMOVABLE
    except (AttributeError, OSError):
        return False


def is_system_drive(root: Path) -> bool:
    system = os.environ.get("SystemDrive", "C:") + "\\"
    return str(root).upper() == system.upper()


class UsbWatcher:
    """Polls the drive the launcher runs from and fires once when it disappears."""

    def __init__(self, exe_path: Path, on_removed: Callable[[], None], interval: float = 2.0):
        self.exe_path = exe_path
        self.on_removed = on_removed
        self.interval = interval
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def watch_path(self) -> Path:
        # Watching the exe itself also catches a drive letter reused by another device.
        return self.exe_path

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="usb-watcher", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                present = self.watch_path.exists()
            except OSError:
                present = False
            if not present:
                log.info("Launcher drive removed: %s", self.exe_path)
                self.on_removed()
                return
