"""PC Issue Diagnostic Tool – main entry point.

Architecture overview
─────────────────────
  Monitors  ──issues──▶  DiagnosticEngine  ──reports──▶  RemediationEngine
                                │                               │
                                │ reports                       │ fix results
                                ▼                               ▼
                          Dashboard (UI)              Notification + Dashboard update
                                │
                          TrayApp (system tray)

Run with:
    python main.py

On Windows, the app hides to the system tray on startup.
On Linux/macOS it runs headlessly (useful for testing).
"""
from __future__ import annotations

import signal
import sys
import threading

from utils.logger import get_logger
from utils.config_loader import load_config
from monitors.network_monitor import NetworkMonitor
from monitors.performance_monitor import PerformanceMonitor
from monitors.printer_monitor import PrinterMonitor
from diagnostics.diagnostic_engine import DiagnosticEngine, DiagnosticReport
from remediation.remediation_engine import RemediationEngine
from ui.dashboard import Dashboard
from ui.tray import TrayApp
import ui.notification as notification

logger = get_logger()
_stop_event = threading.Event()


# ---------------------------------------------------------------------------
# Callbacks
# ---------------------------------------------------------------------------

def _on_report(report: DiagnosticReport, dashboard: Dashboard, tray: TrayApp) -> None:
    """Called by DiagnosticEngine for every new report."""
    dashboard.add_report(report)
    tray.set_severity(report.issue.severity)

    cfg = load_config().get("notifications", {})
    if cfg.get("enabled", True):
        steps_preview = ""
        if cfg.get("show_fix_details", True) and report.steps:
            steps_preview = "\n• " + "\n• ".join(report.steps[:3])
        body = report.issue.description + steps_preview
        notification.show(
            title=report.issue.title,
            message=body[:256],
            severity=report.issue.severity,
        )


def _on_fix_complete(
    report: DiagnosticReport,
    result_msg: str,
    dashboard: Dashboard,
) -> None:
    """Called by RemediationEngine after a fix attempt."""
    logger.info("Fix complete for %s: %s", report.issue.code, result_msg)
    dashboard.update_status(report, "fixed", result_msg)
    notification.show(
        title=f"Fixed: {report.issue.title}",
        message=result_msg,
        severity="info",
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    config = load_config()
    logger.info(
        "Starting %s v%s",
        config["app_name"],
        config["version"],
    )

    # --- UI layer ---
    dashboard = Dashboard()
    tray = TrayApp(dashboard=dashboard, on_quit=lambda: _stop_event.set())

    # --- Engines ---
    diag_engine = DiagnosticEngine()
    remed_engine = RemediationEngine(
        on_fix_complete=lambda r, msg: _on_fix_complete(r, msg, dashboard)
    )

    # Wire diagnostic → remediation
    diag_engine.register_handler(remed_engine.handle_report)
    # Wire diagnostic → UI/notifications
    diag_engine.register_handler(
        lambda r: _on_report(r, dashboard, tray)
    )

    # --- Monitors ---
    monitors = [
        NetworkMonitor(),
        PerformanceMonitor(),
        PrinterMonitor(),
    ]
    for mon in monitors:
        mon.register_callback(diag_engine.on_issue)
        mon.start()

    # --- System tray (background) ---
    tray.start()

    logger.info("All monitors running. Waiting for issues…")

    # Handle SIGINT / SIGTERM gracefully
    def _shutdown(signum, frame):  # noqa: ANN001
        logger.info("Shutdown signal received.")
        _stop_event.set()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    # Block main thread until quit is requested
    _stop_event.wait()

    # Teardown
    logger.info("Stopping monitors…")
    for mon in monitors:
        mon.stop()
    logger.info("PC Issue Diagnostic Tool stopped. Goodbye.")
    sys.exit(0)


if __name__ == "__main__":
    main()
