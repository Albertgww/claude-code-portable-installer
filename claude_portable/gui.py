"""Minimal window: a QR code and a text box, nothing else.

Flow: install Claude Code (official installer, skipped if present) ->
show the official sign-in link as a QR code -> user types the code from their
phone into the box and presses Enter -> Claude Code opens in a terminal and
this window closes. Status and errors are drawn inside the QR area; click it
to retry after an error.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from typing import Callable, Optional

import qrcode

from . import APP_NAME, installer, launcher, onboarding, paths
from .auth_flow import LoginSession
from .cleanup import InstallRecord
from .phone_relay import PhoneRelay
from .platform_detect import PlatformInfo, detect_platform

log = logging.getLogger(__name__)

BG = "#16171d"
FIELD = "#101116"
TEXT = "#e8e8ee"
MUTED = "#6f7180"
ACCENT = "#d97757"
ERR = "#e06c6c"
FONT = "Segoe UI" if sys.platform.startswith("win") else "Helvetica"
MONO = "Consolas" if sys.platform.startswith("win") else "Menlo"
QR_SIZE = 300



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
    def __init__(self, root: tk.Tk):
        self.root = root
        self.platform: PlatformInfo = detect_platform()
        self.status = installer.ClaudeStatus(installed=False)
        self.events: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.login: Optional[LoginSession] = None
        self.retry: Optional[Callable[[], None]] = None
        self.ready_for_code = False
        self.relay: Optional[PhoneRelay] = None
        self.qr_targets: list[str] = []  # [phone page, direct sign-in link]; click QR to switch
        self.pending: Optional[dict] = None  # code sent from the phone, awaiting Claude Code's verdict

        root.title(APP_NAME)  # Taskbar only; the window has no title bar.
        root.configure(bg=BG)
        root.resizable(False, False)
        root.overrideredirect(True)  # Borderless: no header, no icon, no text.
        root.protocol("WM_DELETE_WINDOW", self._on_close)
        root.bind("<Escape>", lambda _e: self._on_close())

        frame = tk.Frame(root, bg=BG, padx=18, pady=18)
        frame.pack()
        # Drag the window by its dark edge.
        frame.bind("<ButtonPress-1>", self._drag_start)
        frame.bind("<B1-Motion>", self._drag_move)
        self.canvas = tk.Canvas(frame, width=QR_SIZE, height=QR_SIZE, bg="#ffffff", highlightthickness=0,
                                cursor="arrow")
        self.canvas.pack()
        self.canvas.bind("<Button-1>", lambda _e: self._on_canvas_click())

        self.entry_border = tk.Frame(frame, bg=MUTED, padx=1, pady=1)
        self.entry_border.pack(fill="x", pady=(14, 0))
        self.code_var = tk.StringVar()
        self.entry = tk.Entry(self.entry_border, textvariable=self.code_var, bg=FIELD, fg=TEXT,
                              insertbackground=TEXT, relief="flat", font=(MONO, 11), justify="center")
        self.entry.pack(fill="x", ipady=8)
        self.entry.bind("<Return>", lambda _e: self.submit_code())

        self._center_and_show()
        self._poll_events()
        self.start()

    def _center_and_show(self) -> None:
        self.root.update_idletasks()
        w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - w) // 2
        y = (self.root.winfo_screenheight() - h) // 2
        # Re-map so the position applies to the borderless window.
        self.root.withdraw()
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.deiconify()
        # Borderless windows have no taskbar button, so keep it on top to stay findable.
        self.root.attributes("-topmost", True)
        self.root.lift()
        self.root.focus_force()

    def _drag_start(self, event: tk.Event) -> None:
        self._drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())

    def _drag_move(self, event: tk.Event) -> None:
        dx, dy = self._drag_offset
        self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    # ------------------------------------------------------------- plumbing
    def _poll_events(self) -> None:
        try:
            while True:
                self.events.get_nowait()()
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    def ui(self, fn: Callable[[], None]) -> None:
        self.events.put(fn)

    def message(self, text: str, error: bool = False) -> None:
        """Draw status text inside the QR area."""
        self.canvas.delete("all")
        self.canvas.create_text(QR_SIZE // 2, QR_SIZE // 2, text=text, width=QR_SIZE - 40, justify="center",
                                fill=ERR if error else "#555555", font=(FONT, 11))
        self.canvas.configure(cursor="hand2" if error else "arrow")

    def fail(self, text: str, retry: Callable[[], None]) -> None:
        log.warning(text)
        self.retry = retry
        self.ready_for_code = False
        self.message(f"{text}\n\nClick here to try again.", error=True)

    # ------------------------------------------------------------- flow
    def start(self) -> None:
        self.retry = None
        if not self.platform.supported:
            self.fail("This operating system is not supported.", self.start)
            return
        self.message("Installing Claude Code...")

        def on_progress(_percent: int, stage: str) -> None:
            self.ui(lambda: self.message(stage))

        def work() -> None:
            try:
                status = installer.install_claude(self.platform, on_line=log.info, on_progress=on_progress,
                                                  before_install=InstallRecord.snapshot_before_install)
                signed_in = installer.auth_logged_in(status.path) if status.path else None
            except installer.InstallError as exc:
                self.ui(lambda: self.fail(str(exc), self.start))
                return
            except Exception as exc:  # noqa: BLE001
                log.exception("Install failed")
                self.ui(lambda: self.fail(f"Install failed: {exc}", self.start))
                return
            self.status = status
            self.ui(self.launch if signed_in else self.start_login)

        threading.Thread(target=work, daemon=True).start()

    def start_login(self) -> None:
        self.retry = None
        if self.login:
            self.login.cancel()
        if self.status.path is None:
            self.fail("Claude Code was not found.", self.start)
            return
        self.message("Getting sign-in link...")
        session = LoginSession(
            self.status.path,
            on_url=lambda url: self.ui(lambda: self._got_link(url)),
            on_output=lambda line: self.ui(lambda: self._login_output(line)),
            on_done=lambda code: self.ui(lambda: self._login_done(session, code)),
        )
        self.login = session
        try:
            session.start()
        except OSError as exc:
            self.fail(f"Could not start sign-in: {exc}", self.start_login)

    def _got_link(self, auth_url: str) -> None:
        """Prefer a QR for the phone page (paste instead of type); fall back to the direct link."""
        if self.relay:
            self.relay.stop()
        self.relay = PhoneRelay(auth_url, self._code_from_phone)
        self.qr_targets = [self.relay.url, auth_url] if self.relay.start() else [auth_url]
        self._show_qr(self.qr_targets[0])

    def _on_canvas_click(self) -> None:
        if self.retry:
            self.retry()
        elif self.ready_for_code and len(self.qr_targets) > 1:
            self.qr_targets.reverse()
            self._show_qr(self.qr_targets[0])

    def _code_from_phone(self, code: str) -> tuple[bool, str]:
        """Runs on the relay thread: pass the code to Claude Code and wait for the result."""
        if self.pending is not None:
            return False, "Already checking a code. Wait a moment."
        done = threading.Event()
        self.pending = {"event": done, "result": (False, "No answer from Claude Code. Try again.")}
        self.ui(lambda: self._submit(code))
        done.wait(30)
        result = self.pending["result"] if self.pending else (False, "Try again.")
        self.pending = None
        return result

    def _resolve_pending(self, ok: bool, message: str) -> None:
        if self.pending is not None:
            self.pending["result"] = (ok, message)
            self.pending["event"].set()

    def _show_qr(self, url: str) -> None:
        self.canvas.delete("all")
        self.canvas.configure(cursor="arrow")
        matrix = qr_matrix(url)
        n = len(matrix)
        cell = max(2, QR_SIZE // n)
        off = (QR_SIZE - cell * n) // 2
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    x0, y0 = off + x * cell, off + y * cell
                    self.canvas.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill="#000000", width=0)
        self.ready_for_code = True
        self.entry.focus_set()

    def _login_output(self, line: str) -> None:
        log.info("login: %s", line)
        lower = line.lower()
        if any(w in lower for w in ("doesn't", "invalid", "error", "failed", "expired", "wrong")):
            self._mark_entry(error=True)
            self._resolve_pending(False, "That code didn't work. Copy the whole code again and resend.")

    def _mark_entry(self, error: bool) -> None:
        self.entry_border.configure(bg=ERR if error else MUTED)
        if error:
            self.entry.select_range(0, "end")

    def submit_code(self) -> None:
        self._submit(self.code_var.get().strip())

    def _submit(self, code: str) -> None:
        if not self.ready_for_code or not code or self.login is None:
            self._resolve_pending(False, "The PC is not ready for a code yet.")
            return
        try:
            self.login.submit_code(code)
        except (RuntimeError, OSError) as exc:
            self._resolve_pending(False, "Sign-in expired on the PC. Scan the new QR code.")
            self.fail(str(exc), self.start_login)
            return
        self.entry_border.configure(bg=ACCENT)

    def _login_done(self, session: LoginSession, exit_code: int) -> None:
        if session is not self.login:
            return
        if exit_code == 0:
            self._resolve_pending(True, "Signed in. Claude Code is opening on the PC.")
            self.launch()
        else:
            self._resolve_pending(False, "Sign-in failed. Scan the new QR code on the PC.")
            self.fail("Sign-in did not finish.", self.start_login)

    def launch(self) -> None:
        try:
            onboarding.ensure_first_run_defaults()
        except OSError as exc:
            log.warning("Could not pre-set first-run defaults: %s", exc)
        try:
            if self.status.path is None:
                raise launcher.LaunchError("Claude Code was not found.")
            launcher.launch_claude(self.platform, self.status.path, paths.home())
        except launcher.LaunchError as exc:
            self.fail(str(exc), self.launch)
            return
        # Short delay so the phone page gets its "Signed in" reply first.
        self.root.after(1500, self._on_close)

    def _on_close(self) -> None:
        if self.login:
            self.login.cancel()
        if self.relay:
            self.relay.stop()
        self.root.destroy()


def run() -> None:
    paths.setup_logging()
    enable_dpi_awareness()
    root = tk.Tk()
    App(root)
    root.mainloop()

