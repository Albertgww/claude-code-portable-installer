"""Tkinter user interface: an automatic install -> QR sign-in -> launch flow."""

from __future__ import annotations

import logging
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Callable, Optional

import qrcode

from . import APP_NAME, __version__, cleanup, installer, launcher, onboarding, paths
from .auth_flow import LoginSession
from .platform_detect import PlatformInfo, detect_platform

log = logging.getLogger(__name__)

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

STEPS = ("Install", "Sign in", "Launch")


def enable_dpi_awareness() -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass


def qr_matrix(text: str) -> list[list[bool]]:
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=3)
    qr.add_data(text)
    qr.make(fit=True)
    return qr.get_matrix()


class App:
    def __init__(self, root: tk.Tk, log_path: Path):
        self.root = root
        self.log_path = log_path
        self.platform: PlatformInfo = detect_platform()
        self.status = installer.ClaudeStatus(installed=False)
        self.events: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.exe_path = paths.executable_location()
        self.login: Optional[LoginSession] = None
        self.usb_watcher: Optional[cleanup.UsbWatcher] = None
        self.opt_auto = tk.BooleanVar(value=False)

        self._configure_window()
        self._configure_styles()
        self._build_shell()
        self._poll_events()
        self._start_usb_watch()
        self.start_flow()

    # ------------------------------------------------------------------ setup
    def _configure_window(self) -> None:
        self.root.title(f"{APP_NAME} {__version__}")
        self.root.configure(bg=BG)
        self.root.geometry("760x640")
        self.root.minsize(680, 600)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _configure_styles(self) -> None:
        s = ttk.Style(self.root)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=TEXT, font=(FONT, 10), bordercolor=BORDER)
        s.configure("TFrame", background=BG)
        s.configure("Card.TFrame", background=CARD)
        s.configure("TLabel", background=BG, foreground=TEXT)
        s.configure("Card.TLabel", background=CARD, foreground=TEXT, font=(FONT, 10))
        s.configure("CardBig.TLabel", background=CARD, foreground=TEXT, font=(FONT, 14, "bold"))
        s.configure("CardMuted.TLabel", background=CARD, foreground=MUTED, font=(FONT, 9))
        s.configure("Title.TLabel", background=BG, foreground=TEXT, font=(FONT, 18, "bold"))
        s.configure("Subtitle.TLabel", background=BG, foreground=MUTED, font=(FONT, 9))
        s.configure("TButton", background=BORDER, foreground=TEXT, borderwidth=0, focusthickness=0,
                    padding=(14, 8), font=(FONT, 10))
        s.map("TButton", background=[("disabled", "#262833"), ("active", "#3a3e4c")],
              foreground=[("disabled", "#5f6270")])
        s.configure("Accent.TButton", background=ACCENT, foreground="#ffffff", font=(FONT, 10, "bold"))
        s.map("Accent.TButton", background=[("disabled", "#5a3c33"), ("active", ACCENT_HOVER)])
        s.configure("TCheckbutton", background=CARD, foreground=TEXT)
        s.map("TCheckbutton", background=[("active", CARD)], foreground=[("disabled", "#5f6270")],
              indicatorbackground=[("selected", ACCENT), ("!selected", BG)])
        s.configure("Code.TEntry", fieldbackground="#101116", foreground=TEXT, insertcolor=TEXT,
                    bordercolor=ACCENT, padding=8)
        s.configure("Horizontal.TProgressbar", troughcolor=BG, background=ACCENT, bordercolor=CARD,
                    lightcolor=ACCENT, darkcolor=ACCENT, thickness=8)

    def _build_shell(self) -> None:
        main = ttk.Frame(self.root, padding=(22, 18))
        main.pack(fill="both", expand=True)

        header = ttk.Frame(main)
        header.pack(fill="x")
        ttk.Label(header, text="Claude Code Portable", style="Title.TLabel").pack(side="left")
        ttk.Label(header, text=self.platform.description, style="Subtitle.TLabel").pack(side="right")
        ttk.Label(main, text="Unofficial helper. Uses Anthropic's official installer and official sign-in.",
                  style="Subtitle.TLabel").pack(anchor="w", pady=(0, 12))

        steps = ttk.Frame(main)
        steps.pack(fill="x", pady=(0, 12))
        self.step_labels: list[tk.Label] = []
        for i, name in enumerate(STEPS):
            lbl = tk.Label(steps, text=f" {i + 1}  {name} ", bg=BG, fg=MUTED, font=(FONT, 10, "bold"),
                           padx=10, pady=4)
            lbl.pack(side="left", padx=(0, 8))
            self.step_labels.append(lbl)

        footer = ttk.Frame(main)
        footer.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(footer, text=f"Log: {self.log_path}", style="Subtitle.TLabel").pack(side="left")
        more = ttk.Label(footer, text="Cleanup options", style="Subtitle.TLabel", cursor="hand2")
        more.pack(side="right")
        more.bind("<Button-1>", lambda _e: self.open_cleanup_dialog())

        outer = tk.Frame(main, bg=BORDER, padx=1, pady=1)
        outer.pack(fill="both", expand=True)
        self.body = ttk.Frame(outer, style="Card.TFrame", padding=(20, 18))
        self.body.pack(fill="both", expand=True)

    def _set_step(self, index: int, failed: bool = False) -> None:
        for i, lbl in enumerate(self.step_labels):
            if i < index:
                lbl.configure(bg=BG, fg=OK, text=f" \u2713  {STEPS[i]} ")
            elif i == index:
                lbl.configure(bg=ERR if failed else ACCENT, fg="#ffffff", text=f" {i + 1}  {STEPS[i]} ")
            else:
                lbl.configure(bg=BG, fg=MUTED, text=f" {i + 1}  {STEPS[i]} ")

    def _clear_body(self) -> None:
        for child in self.body.winfo_children():
            child.destroy()

    # --------------------------------------------------------------- plumbing
    def _poll_events(self) -> None:
        try:
            while True:
                self.events.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def ui(self, fn: Callable[[], None]) -> None:
        self.events.put(fn)

    def log_line(self, line: str) -> None:
        log.info(line)
        self.ui(lambda: self._append_log(line))

    def _append_log(self, line: str) -> None:
        widget = getattr(self, "log_text", None)
        if widget is not None and widget.winfo_exists():
            widget.configure(state="normal")
            widget.insert("end", line + "\n")
            widget.see("end")
            widget.configure(state="disabled")

    def in_thread(self, work: Callable[[], None], on_error: Callable[[str], None]) -> None:
        def runner() -> None:
            try:
                work()
            except (installer.InstallError, launcher.LaunchError, RuntimeError) as exc:
                log.warning("Step failed: %s", exc)
                self.ui(lambda: on_error(str(exc)))
            except Exception as exc:  # noqa: BLE001 - show anything unexpected
                log.exception("Unexpected error")
                self.ui(lambda: on_error(f"Unexpected error: {exc}"))

        threading.Thread(target=runner, daemon=True).start()

    # ------------------------------------------------------------- pages
    def show_progress_page(self, title: str) -> None:
        self._clear_body()
        ttk.Label(self.body, text=title, style="CardBig.TLabel").pack(anchor="w")
        self.stage_var = tk.StringVar(value="Starting...")
        ttk.Label(self.body, textvariable=self.stage_var, style="CardMuted.TLabel").pack(anchor="w", pady=(4, 8))
        self.progress = ttk.Progressbar(self.body, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(0, 12))
        self.log_text = tk.Text(self.body, height=12, bg="#101116", fg="#c9cad6", relief="flat",
                                font=(MONO, 9), wrap="word", padx=10, pady=8, state="disabled",
                                highlightthickness=0)
        self.log_text.pack(fill="both", expand=True)

    def set_progress(self, percent: int, stage: str) -> None:
        def do() -> None:
            if getattr(self, "progress", None) is not None and self.progress.winfo_exists():
                self.progress.configure(value=percent)
                self.stage_var.set(stage)
        self.ui(do)

    def show_error_page(self, step: int, message: str, retry: Callable[[], None]) -> None:
        self._set_step(step, failed=True)
        self._clear_body()
        ttk.Label(self.body, text="Something went wrong", style="CardBig.TLabel").pack(anchor="w")
        tk.Label(self.body, text=message, bg=CARD, fg=ERR, font=(FONT, 10), wraplength=620,
                 justify="left").pack(anchor="w", pady=(8, 16))
        ttk.Button(self.body, text="Try again", style="Accent.TButton", command=retry).pack(anchor="w")
        ttk.Label(self.body, text=f"Details are in the log file: {self.log_path}",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(16, 0))

    # ------------------------------------------------------------- flow
    def start_flow(self) -> None:
        if not self.platform.supported:
            self.show_error_page(0, "This operating system is not supported by the official installer.",
                                 self.start_flow)
            return
        self._set_step(0)
        self.show_progress_page("Installing Claude Code")

        def work() -> None:
            status = installer.install_claude(
                self.platform,
                on_line=self.log_line,
                on_progress=self.set_progress,
                before_install=cleanup.InstallRecord.snapshot_before_install,
            )
            self.status = status
            self.set_progress(100, "Checking sign-in...")
            signed_in = installer.auth_logged_in(status.path) if status.path else None
            self.ui(lambda: self.launch_step() if signed_in else self.start_login())

        self.in_thread(work, lambda msg: self.show_error_page(0, msg, self.start_flow))

    def start_login(self) -> None:
        self._set_step(1)
        self._clear_body()
        if self.login:
            self.login.cancel()

        left = ttk.Frame(self.body, style="Card.TFrame")
        left.pack(side="left", fill="y", padx=(0, 22))
        self.qr_canvas = tk.Canvas(left, width=280, height=280, bg="#ffffff", highlightthickness=0)
        self.qr_canvas.pack()
        self.qr_canvas.create_text(140, 140, text="Getting sign-in link...", fill="#555555", font=(FONT, 10))

        right = ttk.Frame(self.body, style="Card.TFrame")
        right.pack(side="left", fill="both", expand=True)
        ttk.Label(right, text="Sign in with your phone", style="CardBig.TLabel").pack(anchor="w")
        steps = ("1. Scan the QR code with your phone camera.\n"
                 "2. Sign in with your Claude account (Pro, Max, Team or Enterprise).\n"
                 "3. Type the code shown on your phone below.")
        ttk.Label(right, text=steps, style="Card.TLabel", justify="left", wraplength=360).pack(anchor="w", pady=(8, 14))

        self.code_var = tk.StringVar()
        entry = ttk.Entry(right, textvariable=self.code_var, style="Code.TEntry", font=(MONO, 11))
        entry.pack(fill="x")
        entry.bind("<Return>", lambda _e: self.submit_code())
        entry.focus_set()

        row = ttk.Frame(right, style="Card.TFrame")
        row.pack(fill="x", pady=(10, 0))
        self.submit_btn = ttk.Button(row, text="Sign in", style="Accent.TButton", command=self.submit_code)
        self.submit_btn.pack(side="left")
        self.copy_btn = ttk.Button(row, text="Copy link", command=self.copy_link)
        self.copy_btn.pack(side="left", padx=8)
        ttk.Button(row, text="New link", command=self.start_login).pack(side="left")

        self.login_msg = tk.Label(right, text="", bg=CARD, fg=MUTED, font=(FONT, 9), wraplength=360,
                                  justify="left")
        self.login_msg.pack(anchor="w", pady=(12, 0))
        self.submit_btn.state(["disabled"])
        self.copy_btn.state(["disabled"])

        if self.status.path is None:
            self.show_error_page(1, "Claude Code was not found.", self.start_flow)
            return
        session = LoginSession(
            self.status.path,
            on_url=lambda url: self.ui(lambda: self._show_qr(url)),
            on_output=lambda line: self.ui(lambda: self._login_output(line)),
            on_done=lambda code: self.ui(lambda: self._login_done(session, code)),
        )
        self.login = session
        try:
            session.start()
        except OSError as exc:
            self.show_error_page(1, f"Could not start sign-in: {exc}", self.start_login)

    def _show_qr(self, url: str) -> None:
        if not self.qr_canvas.winfo_exists():
            return
        self.qr_canvas.delete("all")
        matrix = qr_matrix(url)
        size = len(matrix)
        cell = max(2, 280 // size)
        offset = (280 - cell * size) // 2
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    x0, y0 = offset + x * cell, offset + y * cell
                    self.qr_canvas.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill="#000000", width=0)
        self.submit_btn.state(["!disabled"])
        self.copy_btn.state(["!disabled"])

    def _login_output(self, line: str) -> None:
        if not getattr(self, "login_msg", None) or not self.login_msg.winfo_exists():
            return
        lower = line.lower()
        if "paste code" in lower or "opening browser" in lower or "browser didn't open" in lower:
            return
        color = ERR if any(w in lower for w in ("doesn't", "invalid", "error", "failed", "expired")) else MUTED
        self.login_msg.configure(text=line, fg=color)
        self.submit_btn.state(["!disabled"])

    def submit_code(self) -> None:
        code = self.code_var.get().strip()
        if not code:
            self.login_msg.configure(text="Type the code shown on your phone.", fg=WARN)
            return
        try:
            assert self.login is not None
            self.login.submit_code(code)
        except (RuntimeError, OSError, AssertionError) as exc:
            self.login_msg.configure(text=str(exc) or "Sign-in is not running.", fg=ERR)
            return
        self.submit_btn.state(["disabled"])
        self.login_msg.configure(text="Checking code...", fg=MUTED)

    def copy_link(self) -> None:
        if self.login and self.login.url:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.login.url)
            self.login_msg.configure(text="Link copied.", fg=OK)

    def _login_done(self, session: LoginSession, exit_code: int) -> None:
        if session is not self.login:
            return  # A replaced session ended; ignore.
        if exit_code == 0:
            log.info("Sign-in finished")
            self.launch_step()
        else:
            self.show_error_page(1, f"Sign-in did not finish (exit code {exit_code}). Get a new link and try again.",
                                 self.start_login)

    def launch_step(self) -> None:
        self._set_step(2)
        try:
            onboarding.ensure_first_run_defaults()
        except OSError as exc:
            log.warning("Could not pre-set first-run defaults: %s", exc)
        try:
            if self.status.path is None:
                raise launcher.LaunchError("Claude Code was not found.")
            launcher.launch_claude(self.platform, self.status.path, paths.home())
        except launcher.LaunchError as exc:
            self.show_error_page(2, str(exc), self.launch_step)
            return
        self.show_done_page()

    def show_done_page(self) -> None:
        self._set_step(3)
        self._clear_body()
        ttk.Label(self.body, text="Claude Code is ready", style="CardBig.TLabel").pack(anchor="w")
        ttk.Label(self.body, text=f"It opened in a new terminal window ({paths.home()}).\n"
                                  "Claude Code asks once whether you trust the folder: that safety prompt is kept.",
                  style="Card.TLabel", justify="left").pack(anchor="w", pady=(8, 18))
        row = ttk.Frame(self.body, style="Card.TFrame")
        row.pack(anchor="w")
        ttk.Button(row, text="Open another terminal", style="Accent.TButton",
                   command=self.launch_step).pack(side="left")
        ttk.Button(row, text="Cleanup...", command=self.open_cleanup_dialog).pack(side="left", padx=8)
        auto = ttk.Checkbutton(self.body, text="Clean up automatically when the USB drive is removed",
                               variable=self.opt_auto)
        auto.pack(anchor="w", pady=(18, 0))
        if self.usb_watcher is None:
            auto.state(["disabled"])

    # ------------------------------------------------------------- cleanup
    def open_cleanup_dialog(self) -> None:
        win = tk.Toplevel(self.root, bg=CARD, padx=20, pady=16)
        win.title("Cleanup")
        win.transient(self.root)
        win.resizable(False, False)
        ttk.Label(win, text="Cleanup", style="CardBig.TLabel").pack(anchor="w", pady=(0, 8))
        has_record = cleanup.InstallRecord.load() is not None
        self.opt_signout = getattr(self, "opt_signout", tk.BooleanVar(value=True))
        self.opt_uninstall = getattr(self, "opt_uninstall", tk.BooleanVar(value=has_record))
        self.opt_settings = getattr(self, "opt_settings", tk.BooleanVar(value=False))
        self.opt_launcher = getattr(self, "opt_launcher", tk.BooleanVar(value=True))
        if not has_record:
            self.opt_uninstall.set(False)
            self.opt_settings.set(False)
        for text, var, enabled in (
            ("Sign out of Claude Code on this computer", self.opt_signout, True),
            ("Uninstall Claude Code (only if this tool installed it)", self.opt_uninstall, has_record),
            ("Remove Claude Code settings/history created by this tool", self.opt_settings, has_record),
            ("Remove this launcher's logs", self.opt_launcher, True),
        ):
            cb = ttk.Checkbutton(win, text=text, variable=var)
            cb.pack(anchor="w", pady=2)
            if not enabled:
                cb.state(["disabled"])
        ttk.Label(win, text="Existing user files and other software are never deleted.",
                  style="CardMuted.TLabel").pack(anchor="w", pady=(8, 12))
        row = ttk.Frame(win, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Button(row, text="Clean up now", style="Accent.TButton",
                   command=lambda: (self._confirm_cleanup(win))).pack(side="left")
        ttk.Button(row, text="Close", command=win.destroy).pack(side="left", padx=8)

    def _options(self) -> cleanup.CleanupOptions:
        get = lambda name, default: getattr(self, name).get() if hasattr(self, name) else default  # noqa: E731
        return cleanup.CleanupOptions(
            sign_out=get("opt_signout", True),
            uninstall=get("opt_uninstall", cleanup.InstallRecord.load() is not None),
            remove_settings=get("opt_settings", False),
            remove_launcher_data=get("opt_launcher", True),
        )

    def _confirm_cleanup(self, win: tk.Toplevel) -> None:
        opts = self._options()
        if not any((opts.sign_out, opts.uninstall, opts.remove_settings, opts.remove_launcher_data)):
            messagebox.showinfo(APP_NAME, "Select at least one option.", parent=win)
            return
        if not messagebox.askyesno(APP_NAME, "Run the selected cleanup now? Removed files cannot be restored.",
                                   parent=win):
            return
        win.destroy()
        self.run_cleanup(opts)

    def run_cleanup(self, opts: cleanup.CleanupOptions) -> None:
        if self.login:
            self.login.cancel()
        self.show_progress_page("Cleaning up")
        binary = self.status.path or installer.find_claude_binary()

        def work() -> None:
            self.set_progress(50, "Cleaning up...")
            cleanup.run_cleanup(opts, binary, self.log_line)
            self.set_progress(100, "Cleanup finished. You can close this window.")

        self.in_thread(work, lambda msg: self.show_error_page(2, msg, lambda: self.run_cleanup(opts)))

    # ------------------------------------------------------------------- USB
    def _start_usb_watch(self) -> None:
        root = cleanup.drive_root(self.exe_path)
        if not getattr(sys, "frozen", False) or root is None or cleanup.is_system_drive(root):
            return
        self.usb_watcher = cleanup.UsbWatcher(self.exe_path, lambda: self.ui(self._on_usb_removed))
        self.usb_watcher.start()

    def _on_usb_removed(self) -> None:
        log.info("USB drive removed")
        if self.opt_auto.get():
            self.run_cleanup(self._options())

    def _on_close(self) -> None:
        if self.login:
            self.login.cancel()
        if self.usb_watcher:
            self.usb_watcher.stop()
        self.root.destroy()


def run() -> None:
    log_path = paths.setup_logging()
    enable_dpi_awareness()
    root = tk.Tk()
    App(root, log_path)
    root.mainloop()
