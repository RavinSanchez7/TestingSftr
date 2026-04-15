"""Remediation engine – applies automatic fixes for known issues.

Each fixer is a callable registered under a 'fix_code' key.
Fixers run in background threads so they never block the UI.
"""
from __future__ import annotations

import platform
import subprocess
import threading
from typing import Callable

import psutil

from diagnostics.diagnostic_engine import DiagnosticReport
from utils.logger import get_logger

logger = get_logger()
_IS_WINDOWS = platform.system() == "Windows"


# ---------------------------------------------------------------------------
# Individual fixer functions
# ---------------------------------------------------------------------------

def _flush_dns(report: DiagnosticReport) -> str:
    """Flush the DNS resolver cache."""
    if _IS_WINDOWS:
        result = subprocess.run(
            ["ipconfig", "/flushdns"],
            capture_output=True, text=True, timeout=15
        )
        if result.returncode == 0:
            return "DNS cache flushed successfully."
        return f"DNS flush failed: {result.stderr.strip()}"
    else:  # Linux/macOS (systemd-resolved)
        try:
            subprocess.run(
                ["systemd-resolve", "--flush-caches"],
                capture_output=True, timeout=10
            )
            return "DNS cache flushed (systemd-resolved)."
        except FileNotFoundError:
            return "DNS flush not supported on this platform."


def _reset_network_adapter(report: DiagnosticReport) -> str:
    """Disable then re-enable all active network adapters (Windows only)."""
    if not _IS_WINDOWS:
        return "Network adapter reset is only supported on Windows."
    messages = []
    for iface in psutil.net_if_stats():
        if psutil.net_if_stats()[iface].isup:
            for cmd in (
                ["netsh", "interface", "set", "interface", iface, "disable"],
                ["netsh", "interface", "set", "interface", iface, "enable"],
            ):
                subprocess.run(cmd, capture_output=True, timeout=15)
            messages.append(f"Reset adapter: {iface}")
    return "; ".join(messages) if messages else "No active adapters found."


def _close_bandwidth_hogs(report: DiagnosticReport) -> str:
    """Log high-bandwidth processes; close cannot be done safely automatically."""
    hogs = []
    for p in psutil.process_iter(["pid", "name", "connections"]):
        try:
            if len(p.info.get("connections") or []) > 5:
                hogs.append(p.info["name"])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    if hogs:
        return (
            "High-bandwidth processes identified: "
            + ", ".join(set(hogs))
            + ". Consider closing them manually."
        )
    return "No obvious bandwidth hogs found. Try restarting your router."


def _kill_high_cpu_procs(report: DiagnosticReport) -> str:
    """Terminate top CPU-consuming user processes (non-system)."""
    SYSTEM_NAMES = {
        "system", "registry", "smss.exe", "csrss.exe",
        "wininit.exe", "services.exe", "lsass.exe", "svchost.exe",
    }
    killed = []
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "username"]):
        try:
            name = (p.info["name"] or "").lower()
            if name not in SYSTEM_NAMES and (p.info["cpu_percent"] or 0) > 50:
                procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    procs.sort(key=lambda p: p.info.get("cpu_percent") or 0, reverse=True)
    for p in procs[:2]:   # kill at most 2 to avoid over-killing
        try:
            p.terminate()
            killed.append(p.info["name"])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    if killed:
        return f"Terminated high-CPU processes: {', '.join(killed)}."
    return "No user processes exceeded the CPU threshold for auto-kill."


def _kill_high_ram_procs(report: DiagnosticReport) -> str:
    """Terminate top memory-consuming user processes."""
    SYSTEM_NAMES = {
        "system", "registry", "smss.exe", "csrss.exe",
        "wininit.exe", "services.exe", "lsass.exe", "svchost.exe",
    }
    killed = []
    procs = []
    for p in psutil.process_iter(["pid", "name", "memory_percent"]):
        try:
            name = (p.info["name"] or "").lower()
            if name not in SYSTEM_NAMES and (p.info["memory_percent"] or 0) > 20:
                procs.append(p)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    procs.sort(key=lambda p: p.info.get("memory_percent") or 0, reverse=True)
    for p in procs[:2]:
        try:
            p.terminate()
            killed.append(p.info["name"])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

    if killed:
        return f"Terminated high-memory processes: {', '.join(killed)}."
    return "No user processes exceeded the RAM threshold for auto-kill."


def _restart_print_spooler(report: DiagnosticReport) -> str:
    """Restart the Windows Print Spooler service and clear the spool queue."""
    if not _IS_WINDOWS:
        return "Print Spooler restart is only supported on Windows."
    cmds = [
        ["net", "stop", "spooler"],
        ["cmd", "/c", "del", "/Q", "/F", r"C:\Windows\System32\spool\PRINTERS\*"],
        ["net", "start", "spooler"],
    ]
    for cmd in cmds:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode != 0:
            logger.warning("Spooler cmd %s failed: %s", cmd, result.stderr.strip())
    return "Print Spooler restarted and spool queue cleared."


def _set_printer_online(report: DiagnosticReport) -> str:
    """Attempt to set the default printer to online via PowerShell (Windows only)."""
    if not _IS_WINDOWS:
        return "Printer online fix is only supported on Windows."
    printer_name = report.issue.context.get("printer_name", "")
    ps_script = (
        f'$p = Get-WmiObject -Query "SELECT * FROM Win32_Printer WHERE Name = \'{printer_name}\'"; '
        f'$p.WorkOffline = $false; $p.Put()'
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True, text=True, timeout=20,
    )
    if result.returncode == 0:
        return f'Printer "{printer_name}" set to online.'
    return f'Could not set printer online: {result.stderr.strip()}'


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_FIXERS: dict[str, Callable[[DiagnosticReport], str]] = {
    "flush_dns": _flush_dns,
    "reset_network_adapter": _reset_network_adapter,
    "close_bandwidth_hogs": _close_bandwidth_hogs,
    "kill_high_cpu_procs": _kill_high_cpu_procs,
    "kill_high_ram_procs": _kill_high_ram_procs,
    "restart_print_spooler": _restart_print_spooler,
    "set_printer_online": _set_printer_online,
}


# ---------------------------------------------------------------------------

class RemediationEngine:
    """
    Receives DiagnosticReport objects, finds the appropriate fixer, and
    runs it in a daemon thread.  Calls back with the result message.
    """

    def __init__(
        self,
        on_fix_complete: Callable[[DiagnosticReport, str], None] | None = None,
    ) -> None:
        self._on_fix_complete = on_fix_complete

    def handle_report(self, report: DiagnosticReport) -> None:
        """Entry point called by DiagnosticEngine."""
        if not report.auto_fixable or not report.fix_code:
            logger.info(
                "Issue %s is not auto-fixable. Manual steps provided.",
                report.issue.code,
            )
            return

        fixer = _FIXERS.get(report.fix_code)
        if fixer is None:
            logger.warning("No fixer registered for fix_code=%s", report.fix_code)
            return

        thread = threading.Thread(
            target=self._run_fix,
            args=(report, fixer),
            daemon=True,
        )
        thread.start()

    def _run_fix(
        self,
        report: DiagnosticReport,
        fixer: Callable[[DiagnosticReport], str],
    ) -> None:
        logger.info("Applying fix '%s' for issue %s…", report.fix_code, report.issue.code)
        try:
            result_msg = fixer(report)
            logger.info("Fix result: %s", result_msg)
        except Exception as exc:
            result_msg = f"Fix failed with error: {exc}"
            logger.error("Fix error: %s", exc, exc_info=True)

        if self._on_fix_complete:
            try:
                self._on_fix_complete(report, result_msg)
            except Exception as exc:
                logger.error("on_fix_complete callback raised: %s", exc, exc_info=True)
