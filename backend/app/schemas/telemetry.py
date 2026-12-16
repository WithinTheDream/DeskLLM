"""Schemas for hardware profiling and runtime resource telemetry."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, Field


class GpuInfo(BaseModel):
    name: str
    vram_total_mb: float
    vram_used_mb: Optional[float] = None
    driver_version: Optional[str] = None
    utilization_percent: Optional[float] = None


class DiskInfo(BaseModel):
    mount_point: str
    total_gb: float
    free_gb: float


class HardwareProfile(BaseModel):
    """Reproducible snapshot of host hardware and software environment."""

    captured_at_utc: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    app_version: str
    git_commit: Optional[str] = None
    os_name: str
    os_release: str
    os_version: str
    architecture: str
    python_version: str
    cpu_model: str
    cpu_physical_cores: int
    cpu_logical_threads: int
    ram_total_gb: float
    ram_available_gb: float
    gpus: list[GpuInfo] = Field(default_factory=list)
    workspace_disk: DiskInfo
    installed_packages: dict[str, str] = Field(default_factory=dict)


class ResourceSnapshot(BaseModel):
    """Single point-in-time resource measurement separating system vs. process usage."""

    timestamp_monotonic_s: float
    system_cpu_percent: float
    system_ram_used_mb: float
    system_ram_available_mb: float
    system_ram_percent: float
    backend_rss_mb: float
    backend_cpu_percent: float
    inference_pid: Optional[int] = None
    inference_rss_mb: Optional[float] = None
    inference_vms_mb: Optional[float] = None
    inference_cpu_percent: Optional[float] = None
    gpu_utilization_percent: Optional[float] = None
    gpu_vram_used_mb: Optional[float] = None


class ResourceSummary(BaseModel):
    """Aggregated resource statistics over a monitored operation (load or inference)."""

    sample_count: int
    duration_ms: float
    system_cpu_mean_percent: float
    system_cpu_peak_percent: float
    system_ram_mean_mb: float
    system_ram_peak_mb: float
    backend_rss_mean_mb: float
    backend_rss_peak_mb: float
    inference_pid: Optional[int] = None
    inference_rss_mean_mb: Optional[float] = None
    inference_rss_peak_mb: Optional[float] = None
    inference_cpu_mean_percent: Optional[float] = None
    inference_cpu_peak_percent: Optional[float] = None
    gpu_utilization_mean_percent: Optional[float] = None
    gpu_vram_peak_mb: Optional[float] = None
    measurement_notes: str = (
        "Process RSS measured via psutil (WorkingSet on Windows, RSS on Linux). "
        "System RAM includes OS page cache; memory-mapped GGUF weights may appear in RSS."
    )
