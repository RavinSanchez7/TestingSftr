"""Tkinter-based dashboard window.

Shows the live history of detected issues and their resolution status.
Launched from the system tray "Open Dashboard" menu item.
"""
from __future__ import annotations

import threading
import tkinter as tk
from tkinter import ttk, font as tkfont
from datetime import datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from diagnostics.diagnostic_engine import DiagnosticReport

from utils.logger import get_logger

logger = get_logger()

_SEV_COLOR = {
    "info": "#2196F3",
    "warning": "#FF9800",
    "critical": "#F44336",
}

_STATUS_ICON = {
    "detected": "🔍",
    "fixing": "🔧",
    "fixed": "✅",
    "manual": "📋",
}


class Dashboard:
    """
    A Tkinter window that displays a scrollable list of DiagnosticReports.
    Thread-safe: updates are posted via `after()`.
    """

    def __init__(self) -> None:
        self._root: tk.Tk | None = None
        self._tree: ttk.Treeview | None = None
        self._rows: dict[str, str] = {}   # issue.code -> tree item id
        self._lock = threading.Lock()
        self._open = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def open(self) -> None:
        """Open or bring the dashboard window to front (thread-safe)."""
        if self._open and self._root:
            self._root.after(0, self._root.deiconify)
            self._root.after(0, self._root.lift)
            return
        # Must run Tk in the main thread; spawn if needed
        t = threading.Thread(target=self._build_and_run, daemon=True)
        t.start()

    def add_report(self, report: "DiagnosticReport") -> None:
        """Called from any thread when a new report arrives."""
        if self._root and self._open:
            self._root.after(0, lambda: self._insert_row(report))

    def update_status(self, report: "DiagnosticReport", status: str, detail: str = "") -> None:
        """Update the status column of an existing row (thread-safe)."""
        if self._root and self._open:
            self._root.after(0, lambda: self._update_row(report, status, detail))

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _build_and_run(self) -> None:
        self._root = tk.Tk()
        self._root.title("PC Issue Diagnostic Tool – Dashboard")
        self._root.geometry("900x500")
        self._root.resizable(True, True)
        self._root.configure(bg="#1E1E2E")
        self._open = True

        self._build_header()
        self._build_tree()
        self._build_footer()

        self._root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._root.mainloop()
        self._open = False

    def _build_header(self) -> None:
        hdr = tk.Frame(self._root, bg="#12122A", pady=10)
        hdr.pack(fill="x")

        title_font = tkfont.Font(family="Segoe UI", size=14, weight="bold")
        tk.Label(
            hdr,
            text="🛡️  PC Issue Diagnostic Tool",
            font=title_font,
            bg="#12122A",
            fg="#E0E0E0",
        ).pack(side="left", padx=16)

        self._status_var = tk.StringVar(value="● Monitoring active")
        tk.Label(
            hdr,
            textvariable=self._status_var,
            font=("Segoe UI", 10),
            bg="#12122A",
            fg="#4CAF50",
        ).pack(side="right", padx=16)

    def _build_tree(self) -> None:
        frame = tk.Frame(self._root, bg="#1E1E2E")
        frame.pack(fill="both", expand=True, padx=10, pady=(5, 0))

        cols = ("time", "category", "title", "severity", "status", "detail")
        self._tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")

        style = ttk.Style()
        style.theme_use("default")
        style.configure(
            "Treeview",
            background="#252535",
            foreground="#E0E0E0",
            rowheight=28,
            fieldbackground="#252535",
            font=("Segoe UI", 10),
        )
        style.configure("Treeview.Heading", font=("Segoe UI", 10, "bold"), background="#12122A", foreground="#BBBBCC")
        style.map("Treeview", background=[("selected", "#3A3A5C")])

        widths = [130, 100, 280, 80, 80, 200]
        headings = ["Time", "Category", "Issue", "Severity", "Status", "Details"]
        for col, w, h in zip(cols, widths, headings):
            self._tree.heading(col, text=h)
            self._tree.column(col, width=w, anchor="w")

        vsb = ttk.Scrollbar(frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)

        self._tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

    def _build_footer(self) -> None:
        footer = tk.Frame(self._root, bg="#12122A", pady=6)
        footer.pack(fill="x", side="bottom")
        tk.Label(
            footer,
            text="Issues are auto-diagnosed and fixed where possible. Manual steps are shown in Details.",
            font=("Segoe UI", 9),
            bg="#12122A",
            fg="#888899",
        ).pack(padx=12, side="left")

    # ------------------------------------------------------------------

    def _insert_row(self, report: "DiagnosticReport") -> None:
        if self._tree is None:
            return
        issue = report.issue
        status_key = "fixing" if report.auto_fixable else "manual"
        icon = _STATUS_ICON.get(status_key, "")
        detail = "; ".join(report.steps[:2]) + "…" if report.steps else ""
        iid = self._tree.insert(
            "",
            0,
            values=(
                report.timestamp.strftime("%H:%M:%S"),
                issue.category.capitalize(),
                issue.title,
                issue.severity.capitalize(),
                f"{icon} {status_key.capitalize()}",
                detail,
            ),
            tags=(issue.severity,),
        )
        self._tree.tag_configure("critical", foreground="#FF6B6B")
        self._tree.tag_configure("warning", foreground="#FFD166")
        self._tree.tag_configure("info", foreground="#6BDFFF")
        with self._lock:
            self._rows[issue.code] = iid

    def _update_row(self, report: "DiagnosticReport", status: str, detail: str) -> None:
        if self._tree is None:
            return
        with self._lock:
            iid = self._rows.get(report.issue.code)
        if iid is None:
            return
        icon = _STATUS_ICON.get(status, "")
        current = list(self._tree.item(iid, "values"))
        current[4] = f"{icon} {status.capitalize()}"
        if detail:
            current[5] = detail
        self._tree.item(iid, values=current)

    def _on_close(self) -> None:
        self._open = False
        if self._root:
            self._root.withdraw()
