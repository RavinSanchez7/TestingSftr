"""Monitors CPU, RAM, and disk usage."""
from __future__ import annotations

import psutil

from utils.config_loader import load_config
from utils.logger import get_logger
from monitors.base_monitor import BaseMonitor, Issue

logger = get_logger()


class PerformanceMonitor(BaseMonitor):
    """
    Checks:
      - CPU usage above threshold
      - RAM usage above threshold
      - Disk usage above threshold (for each mounted partition)
    """

    def __init__(self) -> None:
        cfg = load_config()["monitoring"]
        super().__init__(interval_seconds=cfg["interval_seconds"])
        self._cpu_threshold: float = cfg["cpu_threshold_percent"]
        self._ram_threshold: float = cfg["ram_threshold_percent"]
        self._disk_threshold: float = cfg["disk_threshold_percent"]
        # Track previous readings to avoid duplicate alerts
        self._last_issue_codes: set[str] = set()

    # ------------------------------------------------------------------

    def _check(self) -> list[Issue]:
        issues: list[Issue] = []

        # CPU (non-blocking; 1-second sample)
        cpu = psutil.cpu_percent(interval=1)
        if cpu >= self._cpu_threshold:
            top_procs = self._top_processes("cpu_percent")
            issues.append(
                Issue(
                    category="performance",
                    code="HIGH_CPU",
                    title=f"High CPU usage: {cpu:.0f}%",
                    description=(
                        f"Your processor is running at {cpu:.0f}% capacity, "
                        "causing the system to become slow. "
                        f"Top processes: {top_procs}."
                    ),
                    severity="warning",
                    context={"cpu_percent": cpu, "top_processes": top_procs},
                )
            )

        # RAM
        ram = psutil.virtual_memory()
        ram_pct = ram.percent
        if ram_pct >= self._ram_threshold:
            top_procs = self._top_processes("memory_percent")
            issues.append(
                Issue(
                    category="performance",
                    code="HIGH_RAM",
                    title=f"High memory usage: {ram_pct:.0f}%",
                    description=(
                        f"Your computer is using {ram_pct:.0f}% of available RAM "
                        f"({self._bytes_to_gb(ram.used):.1f} GB / "
                        f"{self._bytes_to_gb(ram.total):.1f} GB). "
                        f"Top memory consumers: {top_procs}."
                    ),
                    severity="warning",
                    context={
                        "ram_percent": ram_pct,
                        "used_gb": round(self._bytes_to_gb(ram.used), 2),
                        "total_gb": round(self._bytes_to_gb(ram.total), 2),
                        "top_processes": top_procs,
                    },
                )
            )

        # Disk – check each partition
        for part in psutil.disk_partitions(all=False):
            try:
                usage = psutil.disk_usage(part.mountpoint)
            except PermissionError:
                continue
            disk_pct = usage.percent
            if disk_pct >= self._disk_threshold:
                code = f"LOW_DISK_{part.mountpoint.replace('/', '_').replace(':', '').strip('_')}"
                issues.append(
                    Issue(
                        category="performance",
                        code=code,
                        title=f"Low disk space on {part.mountpoint}: {disk_pct:.0f}% full",
                        description=(
                            f"Drive {part.mountpoint} is {disk_pct:.0f}% full "
                            f"({self._bytes_to_gb(usage.free):.1f} GB free of "
                            f"{self._bytes_to_gb(usage.total):.1f} GB). "
                            "Consider deleting unused files or moving data."
                        ),
                        severity="critical" if disk_pct >= 99 else "warning",
                        context={
                            "mountpoint": part.mountpoint,
                            "disk_percent": disk_pct,
                            "free_gb": round(self._bytes_to_gb(usage.free), 2),
                            "total_gb": round(self._bytes_to_gb(usage.total), 2),
                        },
                    )
                )

        # De-duplicate
        new_codes = {i.code for i in issues}
        fresh = [i for i in issues if i.code not in self._last_issue_codes]
        self._last_issue_codes = new_codes
        return fresh

    # ------------------------------------------------------------------

    @staticmethod
    def _top_processes(sort_key: str, n: int = 3) -> str:
        try:
            procs = []
            for p in psutil.process_iter(["name", sort_key]):
                try:
                    val = p.info.get(sort_key) or 0
                    procs.append((p.info["name"], val))
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            procs.sort(key=lambda x: x[1], reverse=True)
            return ", ".join(f"{name} ({val:.1f}%)" for name, val in procs[:n])
        except Exception:
            return "unknown"

    @staticmethod
    def _bytes_to_gb(b: int) -> float:
        return b / (1024 ** 3)
