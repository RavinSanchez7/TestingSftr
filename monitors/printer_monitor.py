"""Monitors printers and print job failures.

On Windows this uses the win32print API.
On non-Windows platforms it falls back to a stub so the rest of the app
still runs (useful for development/testing on Linux/macOS).
"""
from __future__ import annotations

import platform
import subprocess

from utils.config_loader import load_config
from utils.logger import get_logger
from monitors.base_monitor import BaseMonitor, Issue

logger = get_logger()
_IS_WINDOWS = platform.system() == "Windows"

if _IS_WINDOWS:
    try:
        import win32print
        import win32con
        _WIN32PRINT_AVAILABLE = True
    except ImportError:
        _WIN32PRINT_AVAILABLE = False
        logger.warning("pywin32 not installed – printer monitoring disabled.")
else:
    _WIN32PRINT_AVAILABLE = False


# Win32 printer status flag masks
_PRINTER_STATUS_OFFLINE = 0x00000080
_PRINTER_STATUS_ERROR = 0x00000002
_PRINTER_STATUS_PAPER_JAM = 0x00000008
_PRINTER_STATUS_PAPER_OUT = 0x00000010
_PRINTER_STATUS_NO_TONER = 0x00100000
_PRINTER_STATUS_DOOR_OPEN = 0x00400000


class PrinterMonitor(BaseMonitor):
    """
    Periodically enumerates local printers and checks:
      - Printer offline
      - Printer in error state
      - Paper jam / paper out
      - Toner/ink out
      - Stuck print jobs
    """

    def __init__(self) -> None:
        cfg = load_config()["monitoring"]
        super().__init__(interval_seconds=cfg["interval_seconds"])
        self._last_issue_codes: set[str] = set()

    # ------------------------------------------------------------------

    def _check(self) -> list[Issue]:
        if not _WIN32PRINT_AVAILABLE:
            return self._check_stub()
        return self._check_windows()

    # ------------------------------------------------------------------
    # Windows implementation
    # ------------------------------------------------------------------

    def _check_windows(self) -> list[Issue]:
        issues: list[Issue] = []
        try:
            printers = win32print.EnumPrinters(
                win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS,
                None,
                2,
            )
        except Exception as exc:
            logger.warning("Could not enumerate printers: %s", exc)
            return []

        for printer_info in printers:
            printer_name = printer_info["pPrinterName"]
            status = printer_info.get("Status", 0)
            jobs = printer_info.get("cJobs", 0)

            # Check each known status flag
            if status & _PRINTER_STATUS_OFFLINE:
                issues.append(self._make_issue(
                    printer_name, "PRINTER_OFFLINE",
                    f'Printer "{printer_name}" is offline',
                    "The printer is turned off or disconnected. "
                    "Check the power cable, USB/network cable, or Wi-Fi connection.",
                    "critical",
                ))
            elif status & _PRINTER_STATUS_PAPER_JAM:
                issues.append(self._make_issue(
                    printer_name, "PRINTER_PAPER_JAM",
                    f'Paper jam on "{printer_name}"',
                    "A paper jam has been detected. Open the printer cover "
                    "and gently remove any stuck paper.",
                    "critical",
                ))
            elif status & _PRINTER_STATUS_PAPER_OUT:
                issues.append(self._make_issue(
                    printer_name, "PRINTER_PAPER_OUT",
                    f'"{printer_name}" is out of paper',
                    "The paper tray is empty. Reload paper to continue printing.",
                    "critical",
                ))
            elif status & _PRINTER_STATUS_NO_TONER:
                issues.append(self._make_issue(
                    printer_name, "PRINTER_NO_TONER",
                    f'"{printer_name}" is low on ink/toner',
                    "The printer is low on ink or toner. "
                    "Replace the cartridge to avoid print failures.",
                    "warning",
                ))
            elif status & _PRINTER_STATUS_ERROR:
                issues.append(self._make_issue(
                    printer_name, "PRINTER_ERROR",
                    f'"{printer_name}" reported an error',
                    "The printer is in an error state. "
                    "Check the printer display or manual for details.",
                    "critical",
                ))

            # Stuck jobs (jobs waiting but no active status)
            if jobs > 0 and status == 0:
                issues.append(self._make_issue(
                    printer_name, f"PRINTER_STUCK_JOBS_{printer_name}",
                    f'Print queue stuck on "{printer_name}" ({jobs} job(s))',
                    f'There are {jobs} print job(s) waiting but the printer '
                    "does not appear to be processing them. "
                    "The print spooler may need to be restarted.",
                    "warning",
                    {"job_count": jobs},
                ))

        new_codes = {i.code for i in issues}
        fresh = [i for i in issues if i.code not in self._last_issue_codes]
        self._last_issue_codes = new_codes
        return fresh

    # ------------------------------------------------------------------
    # Stub for non-Windows environments
    # ------------------------------------------------------------------

    def _check_stub(self) -> list[Issue]:
        """Returns no issues on non-Windows; only logs a debug note."""
        logger.debug("PrinterMonitor: non-Windows stub – no checks performed.")
        return []

    # ------------------------------------------------------------------

    @staticmethod
    def _make_issue(
        printer_name: str,
        code: str,
        title: str,
        description: str,
        severity: str,
        extra: dict | None = None,
    ) -> Issue:
        ctx = {"printer_name": printer_name}
        if extra:
            ctx.update(extra)
        return Issue(
            category="printer",
            code=code,
            title=title,
            description=description,
            severity=severity,
            context=ctx,
        )
