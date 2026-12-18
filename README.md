# Claude Code Portable Installer (unofficial)

A single Windows `.exe` you can carry on a USB drive to install and launch
[Claude Code](https://code.claude.com/docs/en/setup) on any Windows computer.

**Download:** [ClaudePortable.exe](../../releases/latest/download/ClaudePortable.exe)
(SHA-256 in [ClaudePortable.exe.sha256](../../releases/latest/download/ClaudePortable.exe.sha256))

> Unofficial community tool, not affiliated with or endorsed by Anthropic.
> It only runs Anthropic's **official** installer and **official** login flow.

## What it does

| Feature | How |
| --- | --- |
| OS detection | Windows, macOS, Linux, WSL (`platform_detect.py`) |
| Install | Windows: `irm https://claude.ai/install.ps1 \| iex` &nbsp; macOS/Linux/WSL: `curl -fsSL https://claude.ai/install.sh \| bash` |
| No needless reinstalls | Detects `claude` on PATH or in `%USERPROFILE%\.local\bin` and verifies it with `claude --version` |
| Progress + errors | Installer output streamed live into the window, staged progress bar, exit codes reported |
| Launch | Opens Claude Code in a new terminal, ready to use |
| Sign in | Runs the official `claude auth login --claudeai` (Claude subscription, no method picker). The sign-in link is shown as a **QR code** and is never opened in a browser on the PC. Scan it, sign in on your phone, type the code back |
| No first-run questions | Adds `"theme": "dark"` and `"hasCompletedOnboarding": true` to `~/.claude.json` only if missing. The folder-trust safety prompt is kept |
| Updates | Runs the official `claude update` |
| Portable | Runs straight from the USB. PyInstaller unpacks to the host's `%TEMP%` (never the USB); logs go to `%LOCALAPPDATA%\ClaudePortableInstaller` |
| Optional cleanup | Module `cleanup.py` (no UI in the window; window is only QR + code box) |

### Cleanup safety

* Before installing, the launcher records which Claude Code paths already
  existed. Cleanup only removes paths **this launcher's install created**.
* Only the paths from Anthropic's uninstall docs are eligible:
  `%USERPROFILE%\.local\bin\claude.exe`, `%USERPROFILE%\.local\share\claude`,
  and (separate opt-in) `%USERPROFILE%\.claude`, `%USERPROFILE%\.claude.json`.
* If Claude Code was already installed, uninstall is disabled.
* `~/.local/bin` is removed only if it was created by the install and is empty.
* Symlinks are unlinked, never followed. Nothing else is touched.
* Sign-out uses `claude auth logout`. The launcher never reads, copies or
  moves credentials.

## Using it

1. Copy `ClaudePortable.exe` to the USB drive.
2. On the target PC, double-click it. Windows SmartScreen may warn because the
   exe is unsigned: click **More info > Run anyway** (verify the SHA-256 first).
3. It installs Claude Code automatically (skipped if already installed).
4. Scan the QR code. It opens a small page served by the PC over Wi-Fi: tap **Sign in** (Anthropic's official page), copy the code it shows, come back and paste it: it is sent to the PC the moment it is pasted. No typing on the PC. (Phone and PC must be on the same network; Windows may ask once to allow the app through the firewall. Click the QR to switch to the plain sign-in link and type the code in the box instead.)
5. Claude Code opens in a terminal and the window closes. The window is borderless and centered, with no title bar, icon or taskbar button: only the QR code and the code box. Errors show inside the QR area (click to retry). Esc closes it; drag it by the dark edge.

Requirements on the target PC: Windows 10 1809+ (x64), internet access,
PowerShell (built in). Git for Windows is optional (Claude Code uses PowerShell
without it). Python is **not** needed.

## Build it yourself

Needs Windows, Python 3.10+ with Tcl/Tk (python.org installer), internet.

```powershell
git clone https://github.com/Albertgww/claude-code-portable-installer.git
cd claude-code-portable-installer
.\build.ps1                      # or: .\build.ps1 -Python "py -3.13"
```

`build.ps1` creates `.venv-build`, installs `requirements-build.txt`
(PyInstaller, Pillow for the icon, pytest), generates the icon, runs the tests,
then runs `pyinstaller --clean --noconfirm ClaudePortable.spec`.
Output: `dist\ClaudePortable.exe` plus a `.sha256` file.

Manual equivalent:

```powershell
py -3 -m venv .venv-build
.\.venv-build\Scripts\pip install -r requirements-build.txt
.\.venv-build\Scripts\python assets\make_icon.py
.\.venv-build\Scripts\python -m pytest -q
.\.venv-build\Scripts\python -m PyInstaller --clean --noconfirm ClaudePortable.spec
```

Run from source (any OS with Python + Tk): `python run.py`.

GitHub Actions (`.github/workflows/build.yml`) builds the exe on every push and
attaches it to a release when a `v*` tag is pushed.

## Project layout

```
run.py                       entry point (PyInstaller target)
claude_portable/
  platform_detect.py         OS detection + official install command
  installer.py               detect / install / update / auth status
  launcher.py                open Claude Code or its login in a terminal
  auth_flow.py               QR sign-in: drives claude auth login, no local browser
  onboarding.py              pre-sets theme / onboarding flags
  phone_relay.py             Wi-Fi page: paste the code on the phone, sent to the PC
  cleanup.py                 install record, safe cleanup, USB watcher
  process_utils.py           hidden subprocesses, PATH refresh, output streaming
  paths.py                   host-side data folder, logging
  gui.py                     Tkinter UI
tests/                       pytest suite (cleanup safety, OS detection)
ClaudePortable.spec          PyInstaller onefile, windowed, no UPX
build.ps1                    one-command build
```

## Notes

* Antivirus tools sometimes flag PyInstaller onefile exes. UPX is disabled to
  reduce this. Build from source if in doubt.
* USB-removal cleanup is best effort: it fires when the exe's path disappears.
  Files in use (for example a running Claude Code) can't be removed; close
  Claude Code first.

## License

MIT






