"""Background resource monitor distinguishing system, backend, and inference processes."""

from __future__ import annotations

import os
import statistics
import threading
import time
from typing import Optional

import psutil

from app.schemas.telemetry import ResourceSnapshot, ResourceSummary
from app.services.monitoring.hardware import query_nvidia_gpus

BYTES_PER_MB = 1024 * 1024


def _collect_subtree_pids(pid: int) -> set[int]:
    """Return a set containing pid and all its living recursive child PIDs."""
    pids = {pid}
    try:
        proc = psutil.Process(pid)
        for child in proc.children(recursive=True):
            pids.add(child.pid)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    return pids


def _process_tree_memory_mb(
    proc: psutil.Process,
    exclude_pids: Optional[set[int]] = None,
) -> tuple[float, float]:
    """Sum RSS and VMS (in MB) across a process and its children, excluding specified PIDs."""
    excluded = exclude_pids or set()
    rss_total = 0
    vms_total = 0
    try:
        if proc.pid not in excluded:
            mem = proc.memory_info()
            rss_total += mem.rss
            vms_total += mem.vms
        for child in proc.children(recursive=True):
            if child.pid in excluded:
                continue
            try:
                cmem = child.memory_info()
                rss_total += cmem.rss
                vms_total += cmem.vms
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0.0, 0.0
    return rss_total / BYTES_PER_MB, vms_total / BYTES_PER_MB


class ResourceMonitor:
    """Context manager that samples CPU, RAM, and optional GPU telemetry in a background thread."""

    def __init__(
        self,
        inference_pid: Optional[int] = None,
        interval_s: float = 0.1,
        poll_gpu: bool = False,
    ) -> None:
        self.inference_pid = inference_pid
        self.interval_s = max(0.05, interval_s)
        self.poll_gpu = poll_gpu

        self._backend_proc = psutil.Process(os.getpid())
        self._inference_proc: Optional[psutil.Process] = None
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._start_t: float = 0.0
        self._end_t: float = 0.0
        self.snapshots: list[ResourceSnapshot] = []

    def _attach_inference_process(self) -> None:
        if self.inference_pid is None:
            return
        try:
            self._inference_proc = psutil.Process(self.inference_pid)
            # Prime CPU percent counter so subsequent non-blocking calls return meaningful deltas.
            self._inference_proc.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            self._inference_proc = None

    def _capture_once(self) -> ResourceSnapshot:
        sys_cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()

        # Exclude the separately tracked inference child process from backend RSS so memory is not double-counted.
        excluded_from_backend: set[int] = set()
        if self.inference_pid is not None and self.inference_pid != self._backend_proc.pid:
            excluded_from_backend = _collect_subtree_pids(self.inference_pid)

        backend_rss, _ = _process_tree_memory_mb(
            self._backend_proc, exclude_pids=excluded_from_backend
        )
        try:
            backend_cpu = self._backend_proc.cpu_percent(interval=None)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            backend_cpu = 0.0

        inf_rss: Optional[float] = None
        inf_vms: Optional[float] = None
        inf_cpu: Optional[float] = None
        if self._inference_proc is not None:
            try:
                if self._inference_proc.is_running():
                    inf_rss, inf_vms = _process_tree_memory_mb(self._inference_proc)
                    inf_cpu = self._inference_proc.cpu_percent(interval=None)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        gpu_util: Optional[float] = None
        gpu_vram: Optional[float] = None
        if self.poll_gpu:
            gpus = query_nvidia_gpus()
            if gpus:
                gpu_util = gpus[0].utilization_percent
                gpu_vram = gpus[0].vram_used_mb

        return ResourceSnapshot(
            timestamp_monotonic_s=time.perf_counter(),
            system_cpu_percent=round(sys_cpu, 2),
            system_ram_used_mb=round(vm.used / BYTES_PER_MB, 2),
            system_ram_available_mb=round(vm.available / BYTES_PER_MB, 2),
            system_ram_percent=round(vm.percent, 2),
            backend_rss_mb=round(backend_rss, 2),
            backend_cpu_percent=round(backend_cpu, 2),
            inference_pid=self.inference_pid,
            inference_rss_mb=round(inf_rss, 2) if inf_rss is not None else None,
            inference_vms_mb=round(inf_vms, 2) if inf_vms is not None else None,
            inference_cpu_percent=round(inf_cpu, 2) if inf_cpu is not None else None,
            gpu_utilization_percent=gpu_util,
            gpu_vram_used_mb=gpu_vram,
        )

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            self.snapshots.append(self._capture_once())
            self._stop_event.wait(self.interval_s)

    def start(self) -> "ResourceMonitor":
        self.snapshots = []
        self._stop_event.clear()
        psutil.cpu_percent(interval=None)
        self._backend_proc.cpu_percent(interval=None)
        self._attach_inference_process()
        self._start_t = time.perf_counter()
        # Capture an initial sample immediately so short operations still have data.
        self.snapshots.append(self._capture_once())
        self._thread = threading.Thread(target=self._loop, name="resource-monitor", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> ResourceSummary:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        self.snapshots.append(self._capture_once())
        self._end_t = time.perf_counter()
        return self.summarize()

    def summarize(self) -> ResourceSummary:
        duration_ms = round((self._end_t - self._start_t) * 1000.0, 2)
        if not self.snapshots:
            return ResourceSummary(
                sample_count=0,
                duration_ms=duration_ms,
                system_cpu_mean_percent=0.0,
                system_cpu_peak_percent=0.0,
                system_ram_mean_mb=0.0,
                system_ram_peak_mb=0.0,
                backend_rss_mean_mb=0.0,
                backend_rss_peak_mb=0.0,
                inference_pid=self.inference_pid,
            )

        sys_cpus = [s.system_cpu_percent for s in self.snapshots]
        sys_rams = [s.system_ram_used_mb for s in self.snapshots]
        be_rss = [s.backend_rss_mb for s in self.snapshots]
        inf_rss = [s.inference_rss_mb for s in self.snapshots if s.inference_rss_mb is not None]
        inf_cpu = [
            s.inference_cpu_percent for s in self.snapshots if s.inference_cpu_percent is not None
        ]
        gpu_utils = [
            s.gpu_utilization_percent
            for s in self.snapshots
            if s.gpu_utilization_percent is not None
        ]
        gpu_vrams = [s.gpu_vram_used_mb for s in self.snapshots if s.gpu_vram_used_mb is not None]

        return ResourceSummary(
            sample_count=len(self.snapshots),
            duration_ms=duration_ms,
            system_cpu_mean_percent=round(statistics.fmean(sys_cpus), 2),
            system_cpu_peak_percent=round(max(sys_cpus), 2),
            system_ram_mean_mb=round(statistics.fmean(sys_rams), 2),
            system_ram_peak_mb=round(max(sys_rams), 2),
            backend_rss_mean_mb=round(statistics.fmean(be_rss), 2),
            backend_rss_peak_mb=round(max(be_rss), 2),
            inference_pid=self.inference_pid,
            inference_rss_mean_mb=round(statistics.fmean(inf_rss), 2) if inf_rss else None,
            inference_rss_peak_mb=round(max(inf_rss), 2) if inf_rss else None,
            inference_cpu_mean_percent=round(statistics.fmean(inf_cpu), 2) if inf_cpu else None,
            inference_cpu_peak_percent=round(max(inf_cpu), 2) if inf_cpu else None,
            gpu_utilization_mean_percent=round(statistics.fmean(gpu_utils), 2)
            if gpu_utils
            else None,
            gpu_vram_peak_mb=round(max(gpu_vrams), 2) if gpu_vrams else None,
        )

    def __enter__(self) -> "ResourceMonitor":
        return self.start()

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()
