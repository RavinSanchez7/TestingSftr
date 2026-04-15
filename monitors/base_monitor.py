"""Base class that every monitor inherits from."""
from __future__ import annotations

import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable

from utils.logger import get_logger

logger = get_logger()


@dataclass
class Issue:
    """Represents a detected problem."""

    category: str          # "printer" | "network" | "performance" | ...
    code: str              # machine-readable code, e.g. "PRINTER_OFFLINE"
    title: str             # short human-readable title
    description: str       # detailed description
    severity: str          # "info" | "warning" | "critical"
    context: dict = field(default_factory=dict)   # extra data for remediation

    def __str__(self) -> str:
        return f"[{self.severity.upper()}] {self.category}/{self.code}: {self.title}"


class BaseMonitor(ABC):
    """
    Runs a polling loop in a background daemon thread.
    Subclasses implement `_check()` which returns a list of Issue objects.
    Detected issues are handed off to every registered callback.
    """

    def __init__(self, interval_seconds: float = 10) -> None:
        self.interval = interval_seconds
        self._callbacks: list[Callable[[Issue], None]] = []
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def register_callback(self, cb: Callable[[Issue], None]) -> None:
        self._callbacks.append(cb)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        logger.info("%s started (interval=%ss)", self.__class__.__name__, self.interval)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("%s stopped", self.__class__.__name__)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                issues = self._check()
                for issue in issues:
                    logger.debug("Issue detected: %s", issue)
                    for cb in self._callbacks:
                        cb(issue)
            except Exception as exc:
                logger.error("%s check error: %s", self.__class__.__name__, exc, exc_info=True)
            self._stop_event.wait(self.interval)

    @abstractmethod
    def _check(self) -> list[Issue]:
        """Return list of currently active issues."""
