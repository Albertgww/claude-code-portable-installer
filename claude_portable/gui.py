"""Tkinter user interface (no third-party GUI dependencies)."""

from __future__ import annotations

import logging
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable, Optional

from . import APP_NAME, __version__, cleanup, installer, launcher, paths
from .platform_detect import PlatformInfo, detect_platform

log = logging.getLogger(__name__)

# Palette
BG = "#16171d"
CARD = "#1f2129"
BORDER = "#2c2f3a"
TEXT = "#e8e8ee"
MUTED = "#9a9caa"
ACCENT = "#d97757"
ACCENT_HOVER = "#e58b6d"
OK = "#5fbf7f"
WARN = "#e0b450"
ERR = "#e06c6c"
FONT = "Segoe UI" if sys.platform.startswith("win") else "Helvetica"
MONO = "Consolas" if sys.platform.startswith("win") else "Menlo"

DOCS_URL = "https://code.claude.com/docs/en/setup"


def enable_dpi_awareness() -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


class App:
    def __init__(self, root: tk.Tk, log_path: Path):
        self.root = root
        self.log_path = log_path
        self.platform: PlatformInfo = detect_platform()
        self.status = installer.ClaudeStatus(installed=False)
        self.busy = False
        self.events: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.exe_path = paths.executable_location()

        self._configure_window()
        self._configure_styles()
        self._build()
        self._poll_events()

        self.usb_watcher: Optional[cleanup.UsbWatcher] = None
        self._start_usb_watch()
        self.refresh_status()

    # ------------------------------------------------------------------ setup
    def _configure_window(self) -> None:
        self.root.title(f"{APP_NAME} {__version__}")
        self.root.configure(bg=BG)
        self.root.geometry("880x900")
        self.root.minsize(760, 680)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), bordercolor=BORDER)
        style.configure("Card.TFrame", background=CARD)
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Card.TLabel", background=CARD, foreground=TEXT)
        style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        style.configure("Key.TLabel", background=CARD, foreground=MUTED, font=(FONT, 10))
        style.configure("Value.TLabel", background=CARD, foreground=TEXT, font=(FONT, 10, "bold"))
        style.configure("CardTitle.TLabel", background=CARD, foreground=TEXT, font=(FONT, 12, "bold"))
        style.configure("Title.TLabel", background=BG, foreground=TEXT, font=(FONT, 20, "bold"))
        style.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=(FONT, 10))
        style.configure("Stage.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))

        style.configure("TButton", background=BORDER, foreground=TEXT, borderwidth=0, focusthickness=0,
                        padding=(14, 8), font=(FONT, 10))
        style.map("TButton", background=[("disabled", "#262833"), ("active", "#3a3e4c")],
                  foreground=[("disabled", "#5f6270")])
        style.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", font=(FONT, 10, "bold"))
        style.map("Accent.TButton", background=[("disabled", "#5a3c33"), ("active", ACCENT_HOVER)],
                  foreground=[("disabled", "#a08a84")])

        style.configure("TCheckbutton", background=CARD, foreground=TEXT, font=(FONT, 10))
        style.map("TCheckbutton", background=[("active", CARD)], foreground=[("disabled", "#5f6270")],
                  indicatorbackground=[("selected", ACCENT), ("!selected", BG)])
        style.configure("TEntry", fieldbackground=BG, foreground=TEXT, insertcolor=TEXT, bordercolor=BORDER)
        style.configure("Horizontal.TProgressbar", troughcolor=BG, background=ACCENT, bordercolor=CARD,
                        lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)

    def _card(self, parent: tk.Widget, title: str) -> ttk.Frame:
        outer = tk.Frame(parent, bg=BORDER, padx=1, pady=1)
        outer.pack(fill="x", pady=(0, 12))
        inner = ttk.Frame(outer, style="Card.TFrame", padding=(16, 12))
        inner.pack(fill="both", expand=True)
        ttk.Label(inner, text=title, style="CardTitle.TLabel").pack(anchor="w", pady=(0, 8))
        return inner

    def _kv(self, parent: tk.Widget, key: str, var: tk.StringVar) -> ttk.Label:
        row = ttk.Frame(parent, style="Card.TFrame")
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=key, style="Key.TLabel", width=18).pack(side="left")
        label = ttk.Label(row, textvariable=var, style="Value.TLabel", wraplength=560, justify="left")
        label.pack(side="left", fill="x", expand=True)
        return label

    def _build(self) -> None:
        main = ttk.Frame(self.root, padding=(22, 18))
        main.pack(fill="both", expand=True)

        header = ttk.Frame(main)
        header.pack(fill="x", pady=(0, 14))
        ttk.Label(header, text="Claude Code Portable", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            header,
            text="Unofficial portable helper. Installs Claude Code with Anthropic's official installer "
                 "and signs in with Anthropic's official login.",
            style="Subtitle.TLabel",
        ).pack(anchor="w")

        # System card
        sys_card = self._card(main, "This computer")
        self.os_var = tk.StringVar(value=self.platform.description)
        self.from_var = tk.StringVar(value=self._describe_location())
        self.cmd_var = tk.StringVar(value=self.platform.install_command or "Not supported")
        self._kv(sys_card, "Detected OS", self.os_var)
        self._kv(sys_card, "Running from", self.from_var)
        self._kv(sys_card, "Install command", self.cmd_var)

        # Claude card
        cc = self._card(main, "Claude Code")
        self.status_var = tk.StringVar(value="Checking...")
        self.auth_var = tk.StringVar(value="-")
        self.status_label = self._kv(cc, "Status", self.status_var)
        self._kv(cc, "Account", self.auth_var)

        self.progress = ttk.Progressbar(cc, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(10, 2))
        self.stage_var = tk.StringVar(value="")
        ttk.Label(cc, textvariable=self.stage_var, style="Stage.TLabel").pack(anchor="w")

        folder_row = ttk.Frame(cc, style="Card.TFrame")
        folder_row.pack(fill="x", pady=(10, 4))
        ttk.Label(folder_row, text="Project folder", style="Key.TLabel", width=18).pack(side="left")
        self.folder_var = tk.StringVar(value=str(paths.home()))
        ttk.Entry(folder_row, textvariable=self.folder_var).pack(side="left", fill="x", expand=True, padx=(0, 8))
        ttk.Button(folder_row, text="Browse...", command=self._browse).pack(side="left")

        buttons = ttk.Frame(cc, style="Card.TFrame")
        buttons.pack(fill="x", pady=(8, 0))
        self.install_btn = ttk.Button(buttons, text="Install Claude Code", style="Accent.TButton",
                                      command=self.install)
        self.install_btn.pack(side="left", padx=(0, 8))
        self.launch_btn = ttk.Button(buttons, text="Launch Claude Code", style="Accent.TButton",
                                     command=self.launch)
        self.launch_btn.pack(side="left", padx=(0, 8))
        self.login_btn = ttk.Button(buttons, text="Sign in", command=self.login)
        self.login_btn.pack(side="left", padx=(0, 8))
        self.update_btn = ttk.Button(buttons, text="Check for updates", command=self.update)
        self.update_btn.pack(side="left", padx=(0, 8))
        self.refresh_btn = ttk.Button(buttons, text="Refresh", command=self.refresh_status)
        self.refresh_btn.pack(side="left")

        # Cleanup card
        cl = self._card(main, "Cleanup (optional)")
        self.opt_signout = tk.BooleanVar(value=False)
        self.opt_uninstall = tk.BooleanVar(value=False)
        self.opt_settings = tk.BooleanVar(value=False)
        self.opt_launcher = tk.BooleanVar(value=True)
        self.opt_auto = tk.BooleanVar(value=False)
        grid = ttk.Frame(cl, style="Card.TFrame")
        grid.pack(fill="x")
        ttk.Checkbutton(grid, text="Sign out of Claude Code on this computer", variable=self.opt_signout
                        ).grid(row=0, column=0, sticky="w", padx=(0, 20), pady=2)
        self.cb_uninstall = ttk.Checkbutton(grid, text="Uninstall Claude Code (only if this tool installed it)",
                                            variable=self.opt_uninstall)
        self.cb_uninstall.grid(row=0, column=1, sticky="w", pady=2)
        self.cb_settings = ttk.Checkbutton(grid, text="Remove Claude Code settings/history created here",
                                           variable=self.opt_settings)
        self.cb_settings.grid(row=1, column=1, sticky="w", pady=2)
        ttk.Checkbutton(grid, text="Remove this launcher's logs", variable=self.opt_launcher
                        ).grid(row=1, column=0, sticky="w", padx=(0, 20), pady=2)

        bottom = ttk.Frame(cl, style="Card.TFrame")
        bottom.pack(fill="x", pady=(8, 0))
        self.auto_cb = ttk.Checkbutton(bottom, text="Run cleanup automatically when the USB drive is removed",
                                       variable=self.opt_auto)
        self.auto_cb.pack(side="left")
        self.cleanup_btn = ttk.Button(bottom, text="Clean up now", command=self.cleanup_now)
        self.cleanup_btn.pack(side="right")
        ttk.Label(cl, text="Existing user files and other software are never deleted. Only files this "
                           "launcher's install created are eligible.", style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

        # Footer is packed before the log so it is never squeezed off-screen.
        footer = ttk.Frame(main)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(footer, text=f"Log file: {self.log_path}", style="Subtitle.TLabel").pack(side="left")
        docs = ttk.Label(footer, text="Official docs", style="Subtitle.TLabel", cursor="hand2")
        docs.pack(side="right")
        docs.bind("<Button-1>", lambda _e: launcher.open_url(DOCS_URL))

        # Log
        log_outer = tk.Frame(main, bg=BORDER, padx=1, pady=1)
        log_outer.pack(fill="both", expand=True)
        self.log_text = tk.Text(log_outer, height=10, bg="#101116", fg="#c9cad6", insertbackground=TEXT,
                                relief="flat", font=(MONO, 9), wrap="word", padx=10, pady=8,
                                state="disabled", highlightthickness=0)
        scroll = ttk.Scrollbar(log_outer, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        for tag, color in (("ok", OK), ("warn", WARN), ("err", ERR), ("cmd", ACCENT)):
            self.log_text.tag_configure(tag, foreground=color)

        if not self.platform.supported:
            self.write("This operating system is not supported by the official installer.", "err")

    # --------------------------------------------------------------- helpers
    def _describe_location(self) -> str:
        root = cleanup.drive_root(self.exe_path)
        if root is None:
            return str(self.exe_path)
        kind = "removable drive" if cleanup.is_removable_drive(root) else (
            "system drive" if cleanup.is_system_drive(root) else "local/external drive")
        return f"{self.exe_path}  ({kind})"

    def _poll_events(self) -> None:
        try:
            while True:
                self.events.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def ui(self, fn: Callable[[], None]) -> None:
        """Schedule fn on the Tk thread (safe from worker threads)."""
        self.events.put(fn)

    def write(self, line: str, tag: str = "") -> None:
        log.info(line)

        def do() -> None:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line + "\n", tag or ())
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        self.ui(do)

    def set_progress(self, percent: int, stage: str) -> None:
        self.ui(lambda: (self.progress.configure(value=percent), self.stage_var.set(stage)))

    def run_task(self, name: str, work: Callable[[], None]) -> None:
        if self.busy:
            return
        self.busy = True
        self._update_buttons()

        def runner() -> None:
            try:
                work()
            except (installer.InstallError, launcher.LaunchError) as exc:
                self.write(f"Error: {exc}", "err")
                self.ui(lambda: self.stage_var.set(f"{name} failed"))
            except Exception as exc:  # noqa: BLE001 - surface unexpected errors to the user
                log.exception("%s failed", name)
                self.write(f"Unexpected error during {name}: {exc}", "err")
                self.ui(lambda: self.stage_var.set(f"{name} failed"))
            finally:
                def done() -> None:
                    self.busy = False
                    self._update_buttons()
                self.ui(done)

        threading.Thread(target=runner, name=name, daemon=True).start()

    def _update_buttons(self) -> None:
        installed = self.status.installed
        busy = self.busy
        ok = self.platform.supported

        def state(enabled: bool) -> list[str]:
            return ["!disabled"] if enabled else ["disabled"]

        self.install_btn.state(state(ok and not busy and not installed))
        self.install_btn.configure(text="Installed" if installed else "Install Claude Code")
        for btn in (self.launch_btn, self.login_btn, self.update_btn):
            btn.state(state(installed and not busy))
        self.refresh_btn.state(state(not busy))
        self.cleanup_btn.state(state(not busy))
        has_record = cleanup.InstallRecord.load() is not None
        self.cb_uninstall.state(state(has_record))
        self.cb_settings.state(state(has_record))
        if not has_record:
            self.opt_uninstall.set(False)
            self.opt_settings.set(False)

    def _working_dir(self) -> Path:
        return Path(self.folder_var.get().strip() or str(paths.home())).expanduser()

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.folder_var.get() or str(paths.home()))
        if chosen:
            self.folder_var.set(chosen)

    # --------------------------------------------------------------- actions
    def refresh_status(self) -> None:
        def work() -> None:
            self.set_progress(0, "Detecting Claude Code...")
            status = installer.detect_claude()
            auth = installer.auth_logged_in(status.path) if status.installed and status.path else None

            def apply() -> None:
                self.status = status
                self.status_var.set(status.summary() + (f"  -  {status.path}" if status.path else ""))
                self.status_label.configure(foreground=OK if status.installed else WARN)
                self.auth_var.set({True: "Signed in", False: "Not signed in", None: "-"}[auth]
                                  if status.installed else "-")
                self.progress.configure(value=100 if status.installed else 0)
                self.stage_var.set("Ready" if status.installed else "Claude Code is not installed yet")
                self._update_buttons()

            self.ui(apply)
            self.write(f"Detected OS: {self.platform.description}")
            self.write(f"Claude Code: {status.summary()}", "ok" if status.installed else "warn")

        self.run_task("Refresh", work)

    def install(self) -> None:
        def work() -> None:
            status = installer.install_claude(
                self.platform,
                on_line=lambda line: self.write(line, "cmd" if line.startswith("$ ") else ""),
                on_progress=self.set_progress,
                before_install=cleanup.InstallRecord.snapshot_before_install,
            )
            self.write("Claude Code is ready. Click 'Launch Claude Code' to start and sign in.", "ok")
            self.ui(lambda: setattr(self, "status", status))

        self.run_task("Install", work)
        self.root.after(500, self._refresh_when_idle)

    def _refresh_when_idle(self) -> None:
        if self.busy:
            self.root.after(500, self._refresh_when_idle)
        else:
            self.refresh_status()

    def update(self) -> None:
        def work() -> None:
            if self.status.path is None:
                raise installer.InstallError("Claude Code not found.")
            self.set_progress(30, "Checking for updates...")
            code = installer.update_claude(self.status.path, lambda line: self.write(line))
            self.write("Update check finished." if code == 0 else f"claude update exited with {code}",
                       "ok" if code == 0 else "err")
            self.set_progress(100, "Update check finished")

        self.run_task("Update", work)
        self.root.after(500, self._refresh_when_idle)

    def launch(self) -> None:
        try:
            if self.status.path is None:
                raise launcher.LaunchError("Claude Code not found.")
            launcher.launch_claude(self.platform, self.status.path, self._working_dir())
            self.write(f"Launched Claude Code in {self._working_dir()}. "
                       "If you are not signed in yet, follow the login prompt in that window.", "ok")
        except launcher.LaunchError as exc:
            self.write(f"Error: {exc}", "err")
            messagebox.showerror(APP_NAME, str(exc))

    def login(self) -> None:
        try:
            if self.status.path is None:
                raise launcher.LaunchError("Claude Code not found.")
            launcher.launch_login(self.platform, self.status.path, self._working_dir())
            self.write("Opened Claude Code's official sign-in flow in a new window. "
                       "Complete it in your browser, then click Refresh.", "ok")
        except launcher.LaunchError as exc:
            self.write(f"Error: {exc}", "err")
            messagebox.showerror(APP_NAME, str(exc))

    def _options(self) -> cleanup.CleanupOptions:
        return cleanup.CleanupOptions(
            sign_out=self.opt_signout.get(),
            uninstall=self.opt_uninstall.get(),
            remove_settings=self.opt_settings.get(),
            remove_launcher_data=self.opt_launcher.get(),
        )

    def cleanup_now(self) -> None:
        opts = self._options()
        chosen = [label for flag, label in (
            (opts.sign_out, "sign out of Claude Code"),
            (opts.uninstall, "uninstall Claude Code (files this tool installed)"),
            (opts.remove_settings, "remove Claude Code settings/history created by this tool's install"),
            (opts.remove_launcher_data, "remove this launcher's logs"),
        ) if flag]
        if not chosen:
            messagebox.showinfo(APP_NAME, "Select at least one cleanup option.")
            return
        if not messagebox.askyesno(APP_NAME, "This will:\n\n- " + "\n- ".join(chosen) +
                                   "\n\nRemoved files cannot be restored. Continue?"):
            return
        self._run_cleanup(opts)

    def _run_cleanup(self, opts: cleanup.CleanupOptions) -> None:
        binary = self.status.path

        def work() -> None:
            self.set_progress(50, "Cleaning up...")
            cleanup.run_cleanup(opts, binary, lambda line: self.write(line))
            self.set_progress(100, "Cleanup finished")

        self.run_task("Cleanup", work)
        self.root.after(500, self._refresh_when_idle)

    # ------------------------------------------------------------------- USB
    def _start_usb_watch(self) -> None:
        root = cleanup.drive_root(self.exe_path)
        frozen = getattr(sys, "frozen", False)
        if not frozen or root is None or cleanup.is_system_drive(root):
            self.auto_cb.state(["disabled"])
            return
        self.usb_watcher = cleanup.UsbWatcher(self.exe_path, lambda: self.ui(self._on_usb_removed))
        self.usb_watcher.start()

    def _on_usb_removed(self) -> None:
        self.write("USB drive removed.", "warn")
        if self.opt_auto.get():
            self.write("Running automatic cleanup...", "warn")
            self._run_cleanup(self._options())
        else:
            self.stage_var.set("USB drive removed. You can still use this window.")

    def _on_close(self) -> None:
        if self.busy and not messagebox.askyesno(APP_NAME, "A task is still running. Quit anyway?"):
            return
        if self.usb_watcher:
            self.usb_watcher.stop()
        self.root.destroy()


def run() -> None:
    log_path = paths.setup_logging()
    enable_dpi_awareness()
    root = tk.Tk()
    App(root, log_path)
    root.mainloop()
