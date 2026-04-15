"""Central diagnostic engine.

Receives Issue objects from all monitors, enriches them with a suggested
fix plan, and forwards them to registered handlers (notification system,
remediation engine, dashboard).
"""
from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from monitors.base_monitor import Issue
from utils.logger import get_logger

logger = get_logger()


@dataclass
class DiagnosticReport:
    """An Issue enriched with a diagnosis and suggested action steps."""

    issue: Issue
    timestamp: datetime = field(default_factory=datetime.now)
    steps: list[str] = field(default_factory=list)
    auto_fixable: bool = False
    fix_code: str = ""         # key used by RemediationEngine to pick the right fixer

    def summary(self) -> str:
        lines = [
            f"[{self.timestamp:%Y-%m-%d %H:%M:%S}] {self.issue}",
            "  Suggested steps:",
        ]
        for i, step in enumerate(self.steps, 1):
            lines.append(f"    {i}. {step}")
        if self.auto_fixable:
            lines.append("  >> Auto-fix available.")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Knowledge base: maps issue code → diagnosis metadata
# ---------------------------------------------------------------------------

_KB: dict[str, dict] = {
    # ---- Network ----
    "DNS_FAILURE": {
        "steps": [
            "Check that your network cable is plugged in (or Wi-Fi is enabled).",
            "Restart your router/modem.",
            "Try flushing the DNS cache: run 'ipconfig /flushdns' in Command Prompt.",
            "Change your DNS server to 8.8.8.8 (Google) or 1.1.1.1 (Cloudflare).",
        ],
        "auto_fixable": True,
        "fix_code": "flush_dns",
    },
    "NO_INTERNET": {
        "steps": [
            "Check that your router/modem is powered on.",
            "Reconnect your Wi-Fi or plug in the network cable.",
            "Restart the network adapter.",
            "Restart your router/modem.",
        ],
        "auto_fixable": True,
        "fix_code": "reset_network_adapter",
    },
    "HIGH_LATENCY": {
        "steps": [
            "Move closer to your Wi-Fi router, or use a wired connection.",
            "Close bandwidth-heavy applications (video streaming, large downloads).",
            "Restart your router/modem.",
            "Contact your ISP if the issue persists.",
        ],
        "auto_fixable": True,
        "fix_code": "close_bandwidth_hogs",
    },
    # ---- Performance ----
    "HIGH_CPU": {
        "steps": [
            "Identify and close applications consuming excessive CPU.",
            "Restart any unresponsive programs.",
            "Check for malware or runaway background processes.",
            "Restart the computer if the issue persists.",
        ],
        "auto_fixable": True,
        "fix_code": "kill_high_cpu_procs",
    },
    "HIGH_RAM": {
        "steps": [
            "Close unused applications and browser tabs.",
            "Identify and terminate memory-heavy processes.",
            "Increase the virtual memory / paging file size.",
            "Consider adding more RAM if this happens frequently.",
        ],
        "auto_fixable": True,
        "fix_code": "kill_high_ram_procs",
    },
    # ---- Printer ----
    "PRINTER_OFFLINE": {
        "steps": [
            "Check the printer's power cable and turn it on.",
            "Check the USB or network cable connecting the printer.",
            "Go to Devices & Printers, right-click the printer, and select 'See what's printing'.",
            "Uncheck 'Use Printer Offline' if it is checked.",
            "Restart the Print Spooler service.",
        ],
        "auto_fixable": True,
        "fix_code": "set_printer_online",
    },
    "PRINTER_PAPER_JAM": {
        "steps": [
            "Turn off the printer.",
            "Open all covers and gently remove jammed paper – pull in the direction of paper travel.",
            "Check for torn pieces of paper and remove them.",
            "Close covers and turn the printer back on.",
        ],
        "auto_fixable": False,
        "fix_code": "",
    },
    "PRINTER_PAPER_OUT": {
        "steps": [
            "Open the paper tray.",
            "Fan the paper stack to prevent sticking.",
            "Load paper according to the tray's capacity markings.",
            "Close the tray firmly.",
        ],
        "auto_fixable": False,
        "fix_code": "",
    },
    "PRINTER_NO_TONER": {
        "steps": [
            "Open the printer cover.",
            "Remove the old ink or toner cartridge.",
            "Insert the new cartridge and click it into place.",
            "Close the cover and print a test page.",
        ],
        "auto_fixable": False,
        "fix_code": "",
    },
    "PRINTER_ERROR": {
        "steps": [
            "Check the printer's display panel for a specific error code.",
            "Turn the printer off, wait 30 seconds, and turn it back on.",
            "Restart the Print Spooler service.",
            "Reinstall the printer driver if the error persists.",
        ],
        "auto_fixable": True,
        "fix_code": "restart_print_spooler",
    },
}

# Catch-all for stuck jobs (code has printer name appended)
_STUCK_JOBS_PREFIX = "PRINTER_STUCK_JOBS_"
_KB[_STUCK_JOBS_PREFIX] = {
    "steps": [
        "Open 'Devices & Printers' and double-click the printer.",
        "Cancel all pending print jobs.",
        "Restart the Print Spooler service (auto-fix available).",
        "Try printing again.",
    ],
    "auto_fixable": True,
    "fix_code": "restart_print_spooler",
}


def _lookup(code: str) -> dict:
    if code in _KB:
        return _KB[code]
    # Prefix match (e.g. LOW_DISK_C_, PRINTER_STUCK_JOBS_HP*)
    for prefix, entry in _KB.items():
        if code.startswith(prefix):
            return entry
    return {
        "steps": ["Investigate the issue manually or contact IT support."],
        "auto_fixable": False,
        "fix_code": "",
    }


# ---------------------------------------------------------------------------

class DiagnosticEngine:
    """
    Subscribes to monitor callbacks, enriches issues, keeps a history,
    and notifies registered handlers.
    """

    def __init__(self) -> None:
        self._handlers: list[Callable[[DiagnosticReport], None]] = []
        self._history: list[DiagnosticReport] = []
        self._lock = threading.Lock()

    def register_handler(self, handler: Callable[[DiagnosticReport], None]) -> None:
        self._handlers.append(handler)

    def on_issue(self, issue: Issue) -> None:
        """Called by monitor callbacks."""
        kb = _lookup(issue.code)
        report = DiagnosticReport(
            issue=issue,
            steps=kb["steps"],
            auto_fixable=kb["auto_fixable"],
            fix_code=kb.get("fix_code", ""),
        )
        logger.info("Diagnosed: %s", report.summary())
        with self._lock:
            self._history.append(report)

        for handler in self._handlers:
            try:
                handler(report)
            except Exception as exc:
                logger.error("Handler %s raised: %s", handler, exc, exc_info=True)

    def get_history(self) -> list[DiagnosticReport]:
        with self._lock:
            return list(self._history)
