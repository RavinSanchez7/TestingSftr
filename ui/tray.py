"""System-tray icon and menu (uses pystray + Pillow).

Falls back gracefully when pystray is not installed.
"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Callable

from utils.logger import get_logger

if TYPE_CHECKING:
    from ui.dashboard import Dashboard

logger = get_logger()

try:
    import pystray
    from PIL import Image, ImageDraw
    _PYSTRAY_OK = True
except ImportError:
    _PYSTRAY_OK = False
    logger.warning("pystray/Pillow not installed – system tray icon disabled.")


def _make_icon_image(color: str = "#4CAF50") -> "Image.Image":
    """Generate a simple coloured circle as the tray icon."""
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.ellipse([4, 4, size - 4, size - 4], fill=color, outline="#FFFFFF")
    return img


class TrayApp:
    """
    Manages the system-tray icon.
    The icon is green by default; turns yellow on warnings, red on criticals.
    """

    def __init__(
        self,
        dashboard: "Dashboard",
        on_quit: Callable[[], None],
    ) -> None:
        self._dashboard = dashboard
        self._on_quit = on_quit
        self._icon: "pystray.Icon | None" = None
        self._current_severity = "info"

    # ------------------------------------------------------------------

    def start(self) -> None:
        if not _PYSTRAY_OK:
            logger.info("TrayApp: running without tray icon.")
            return
        t = threading.Thread(target=self._run_tray, daemon=True)
        t.start()

    def set_severity(self, severity: str) -> None:
        """Update the tray icon colour to reflect the worst current issue."""
        if severity == self._current_severity:
            return
        self._current_severity = severity
        color_map = {"info": "#4CAF50", "warning": "#FF9800", "critical": "#F44336"}
        color = color_map.get(severity, "#4CAF50")
        if self._icon:
            self._icon.icon = _make_icon_image(color)

    # ------------------------------------------------------------------

    def _run_tray(self) -> None:
        menu = pystray.Menu(
            pystray.MenuItem("Open Dashboard", self._open_dashboard, default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._quit),
        )
        self._icon = pystray.Icon(
            name="PCDiagTool",
            icon=_make_icon_image(),
            title="PC Issue Diagnostic Tool",
            menu=menu,
        )
        self._icon.run()

    def _open_dashboard(self, icon=None, item=None) -> None:
        self._dashboard.open()

    def _quit(self, icon=None, item=None) -> None:
        if self._icon:
            self._icon.stop()
        self._on_quit()
