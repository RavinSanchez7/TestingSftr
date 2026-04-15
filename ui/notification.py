"""Desktop notification helper.

Uses plyer for cross-platform toast notifications, with a fallback to
a simple tkinter message window when plyer is unavailable.
"""
from __future__ import annotations

from utils.config_loader import load_config
from utils.logger import get_logger

logger = get_logger()

try:
    from plyer import notification as _plyer_notification
    _PLYER_OK = True
except Exception:
    _PLYER_OK = False


def show(title: str, message: str, severity: str = "info") -> None:
    """Show a desktop notification to the user."""
    cfg = load_config().get("notifications", {})
    if not cfg.get("enabled", True):
        return

    timeout = cfg.get("auto_dismiss_seconds", 8)
    icon_map = {"info": "ℹ️", "warning": "⚠️", "critical": "🚨"}
    prefix = icon_map.get(severity, "")
    full_title = f"{prefix} {title}".strip()

    logger.info("Notification: %s | %s", full_title, message[:120])

    if _PLYER_OK:
        try:
            _plyer_notification.notify(
                title=full_title,
                message=message,
                app_name=load_config().get("app_name", "PC Diagnostic Tool"),
                timeout=timeout,
            )
            return
        except Exception as exc:
            logger.warning("plyer notification failed: %s. Falling back to tkinter.", exc)

    _tkinter_fallback(full_title, message)


def _tkinter_fallback(title: str, message: str) -> None:
    """Show a simple tkinter messagebox if plyer is unavailable."""
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(title, message)
        root.destroy()
    except Exception as exc:
        logger.error("tkinter notification fallback failed: %s", exc)
