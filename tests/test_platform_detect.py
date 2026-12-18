from claude_portable.platform_detect import (
    UNIX_INSTALL_COMMAND,
    WINDOWS_INSTALL_COMMAND,
    OSKind,
    detect_os_kind,
    install_command_for,
    is_wsl,
)


def test_windows():
    assert detect_os_kind("win32", {}, "") is OSKind.WINDOWS


def test_macos():
    assert detect_os_kind("darwin", {}, "") is OSKind.MACOS


def test_linux():
    assert detect_os_kind("linux", {}, "Linux version 6.8.0-generic (gcc)") is OSKind.LINUX


def test_wsl_from_proc_version():
    text = "Linux version 5.15.153.1-microsoft-standard-WSL2"
    assert detect_os_kind("linux", {}, text) is OSKind.WSL


def test_wsl_from_env():
    assert is_wsl({"WSL_DISTRO_NAME": "Ubuntu"}, "")


def test_unknown():
    assert detect_os_kind("sunos5", {}, "") is OSKind.UNKNOWN


def test_install_commands_are_official():
    cmd, argv = install_command_for(OSKind.WINDOWS)
    assert cmd == "irm https://claude.ai/install.ps1 | iex" == WINDOWS_INSTALL_COMMAND
    assert argv[0] == "powershell.exe" and argv[-1].endswith(WINDOWS_INSTALL_COMMAND)
    for kind in (OSKind.MACOS, OSKind.LINUX, OSKind.WSL):
        cmd, argv = install_command_for(kind)
        assert cmd == "curl -fsSL https://claude.ai/install.sh | bash" == UNIX_INSTALL_COMMAND
        assert argv == ("bash", "-c", UNIX_INSTALL_COMMAND)
    assert install_command_for(OSKind.UNKNOWN) == ("", ())
