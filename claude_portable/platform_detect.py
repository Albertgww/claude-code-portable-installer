"""Operating-system detection and selection of the official install command."""

from __future__ import annotations

import os
import platform
import sys
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

# Official Anthropic install commands (https://code.claude.com/docs/en/setup).
WINDOWS_INSTALL_COMMAND = "irm https://claude.ai/install.ps1 | iex"
UNIX_INSTALL_COMMAND = "curl -fsSL https://claude.ai/install.sh | bash"


class OSKind(str, Enum):
    WINDOWS = "Windows"
    MACOS = "macOS"
    LINUX = "Linux"
    WSL = "WSL"
    UNKNOWN = "Unknown"


@dataclass(frozen=True)
class PlatformInfo:
    kind: OSKind
    description: str
    install_command: str
    # argv used to run install_command (shell + flags + command).
    install_argv: tuple[str, ...]

    @property
    def is_windows(self) -> bool:
        return self.kind is OSKind.WINDOWS

    @property
    def supported(self) -> bool:
        return self.kind is not OSKind.UNKNOWN


def _read_text(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def is_wsl(environ: dict[str, str] | None = None, proc_version: str | None = None) -> bool:
    """Return True when running inside Windows Subsystem for Linux."""
    env = os.environ if environ is None else environ
    if env.get("WSL_DISTRO_NAME") or env.get("WSL_INTEROP"):
        return True
    text = _read_text("/proc/version") if proc_version is None else proc_version
    text = text.lower()
    return "microsoft" in text or "wsl" in text


def detect_os_kind(
    sys_platform: str | None = None,
    environ: dict[str, str] | None = None,
    proc_version: str | None = None,
) -> OSKind:
    plat = sys.platform if sys_platform is None else sys_platform
    if plat.startswith("win") or plat == "cygwin":
        return OSKind.WINDOWS
    if plat == "darwin":
        return OSKind.MACOS
    if plat.startswith("linux"):
        return OSKind.WSL if is_wsl(environ, proc_version) else OSKind.LINUX
    return OSKind.UNKNOWN


def _describe(kind: OSKind) -> str:
    machine = platform.machine() or "unknown arch"
    if kind is OSKind.WINDOWS:
        release, version = platform.release(), platform.version()
        try:
            build = int(version.split(".")[-1])
        except (ValueError, IndexError):
            build = 0
        # platform.release() reports "10" on Windows 11; build >= 22000 is Windows 11.
        if release == "10" and build >= 22000:
            release = "11"
        return f"Windows {release} (build {version}, {machine})"
    if kind is OSKind.MACOS:
        return f"macOS {platform.mac_ver()[0] or ''} ({machine})".replace("  ", " ")
    if kind in (OSKind.LINUX, OSKind.WSL):
        name = "Linux"
        for line in _read_text("/etc/os-release").splitlines():
            if line.startswith("PRETTY_NAME="):
                name = line.split("=", 1)[1].strip().strip('"')
                break
        prefix = "WSL - " if kind is OSKind.WSL else ""
        return f"{prefix}{name} ({machine})"
    return f"{platform.system() or 'Unknown OS'} ({machine})"


def install_command_for(kind: OSKind) -> tuple[str, tuple[str, ...]]:
    """Return (display command, argv) for the official installer on this OS."""
    if kind is OSKind.WINDOWS:
        # Force UTF-8 output so the installer's progress text decodes cleanly.
        ps = (
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
            "$ProgressPreference = 'SilentlyContinue'; "
            f"{WINDOWS_INSTALL_COMMAND}"
        )
        return WINDOWS_INSTALL_COMMAND, ("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps)
    if kind in (OSKind.MACOS, OSKind.LINUX, OSKind.WSL):
        return UNIX_INSTALL_COMMAND, ("bash", "-c", UNIX_INSTALL_COMMAND)
    return "", ()


def detect_platform() -> PlatformInfo:
    kind = detect_os_kind()
    command, argv = install_command_for(kind)
    return PlatformInfo(kind=kind, description=_describe(kind), install_command=command, install_argv=argv)
