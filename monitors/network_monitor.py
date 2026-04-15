"""Monitors internet connectivity and latency."""
from __future__ import annotations

import socket
import time
import urllib.request

from utils.config_loader import load_config
from utils.logger import get_logger
from monitors.base_monitor import BaseMonitor, Issue

logger = get_logger()


class NetworkMonitor(BaseMonitor):
    """
    Checks:
      - Internet reachability (HTTP GET to a well-known URL)
      - DNS resolution
      - Round-trip latency
    """

    def __init__(self) -> None:
        cfg = load_config()["monitoring"]
        super().__init__(interval_seconds=cfg["interval_seconds"])
        self._check_url: str = cfg["network_check_url"]
        self._timeout: int = cfg["network_timeout_seconds"]
        self._latency_threshold: int = cfg["latency_threshold_ms"]
        self._last_issue_codes: set[str] = set()

    # ------------------------------------------------------------------

    def _check(self) -> list[Issue]:
        issues: list[Issue] = []

        # 1. DNS check
        if not self._dns_ok():
            issues.append(
                Issue(
                    category="network",
                    code="DNS_FAILURE",
                    title="DNS resolution failed",
                    description=(
                        "Your computer cannot resolve domain names. "
                        "This may indicate a DNS server problem or no network connection."
                    ),
                    severity="critical",
                    context={"url": self._check_url},
                )
            )
            return issues  # no point checking further

        # 2. Connectivity + latency check
        latency_ms, connected = self._http_check()

        if not connected:
            issues.append(
                Issue(
                    category="network",
                    code="NO_INTERNET",
                    title="No internet connection",
                    description=(
                        "Unable to reach the internet. "
                        "Your network cable may be unplugged, Wi-Fi is off, "
                        "or the router/modem needs a restart."
                    ),
                    severity="critical",
                    context={"url": self._check_url},
                )
            )
        elif latency_ms > self._latency_threshold:
            issues.append(
                Issue(
                    category="network",
                    code="HIGH_LATENCY",
                    title="Unstable / slow connection detected",
                    description=(
                        f"Network latency is {latency_ms:.0f} ms "
                        f"(threshold: {self._latency_threshold} ms). "
                        "Your connection may be congested or the signal is weak."
                    ),
                    severity="warning",
                    context={"latency_ms": latency_ms, "threshold_ms": self._latency_threshold},
                )
            )

        # De-duplicate: only emit an issue if it wasn't present last cycle
        new_codes = {i.code for i in issues}
        fresh = [i for i in issues if i.code not in self._last_issue_codes]
        self._last_issue_codes = new_codes
        return fresh

    # ------------------------------------------------------------------

    def _dns_ok(self) -> bool:
        try:
            socket.getaddrinfo("google.com", None, socket.AF_INET)
            return True
        except OSError:
            return False

    def _http_check(self) -> tuple[float, bool]:
        """Returns (latency_ms, success)."""
        try:
            t0 = time.monotonic()
            with urllib.request.urlopen(self._check_url, timeout=self._timeout):
                pass
            latency_ms = (time.monotonic() - t0) * 1000
            return latency_ms, True
        except Exception:
            return 0.0, False
