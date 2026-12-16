"""Cross-platform hardware and software environment profiler for reproducibility."""

from __future__ import annotations

import importlib.metadata
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import psutil

from app import __version__
from app.schemas.telemetry import DiskInfo, GpuInfo, HardwareProfile

TRACKED_PACKAGES = [
    "pydantic",
    "httpx",
    "psutil",
    "fastapi",
    "uvicorn",
    "numpy",
    "pandas",
    "scipy",
    "sentence-transformers",
    "faiss-cpu",
    "pymupdf",
    "python-docx",
    "pytest",
]


def _get_cpu_model() -> str:
    """Return a human-readable CPU model string across Windows and Linux."""
    system = platform.system()
    if system == "Linux":
        cpuinfo = Path("/proc/cpuinfo")
        if cpuinfo.is_file():
            for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name"):
                    _, value = line.split(":", 1)
                    return value.strip()
    elif system == "Windows":
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
            ) as key:
                name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
                if name:
                    return str(name).strip()
        except OSError:
            pass
    return platform.processor() or "Unknown CPU"


def _get_git_commit(repo_root: Path) -> Optional[str]:
    if not shutil.which("git"):
        return None
    try:
        completed = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo_root),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if completed.returncode == 0:
            return completed.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def query_nvidia_gpus() -> list[GpuInfo]:
    """Query NVIDIA GPU specs and live utilization via nvidia-smi if available."""
    if not shutil.which("nvidia-smi"):
        return []
    try:
        completed = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,driver_version,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if completed.returncode != 0:
            return []
        gpus: list[GpuInfo] = []
        for raw_line in completed.stdout.splitlines():
            parts = [p.strip() for p in raw_line.split(",")]
            if len(parts) < 5:
                continue
            gpus.append(
                GpuInfo(
                    name=parts[0],
                    vram_total_mb=float(parts[1]),
                    vram_used_mb=float(parts[2]),
                    driver_version=parts[3],
                    utilization_percent=float(parts[4]),
                )
            )
        return gpus
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


def _get_installed_packages() -> dict[str, str]:
    versions: dict[str, str] = {}
    for pkg in TRACKED_PACKAGES:
        try:
            versions[pkg] = importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            continue
    return versions


def collect_hardware_profile(workspace_path: Path | None = None) -> HardwareProfile:
    """Capture a full hardware and software snapshot for experiment metadata."""
    target_path = (workspace_path or Path.cwd()).resolve()
    mem = psutil.virtual_memory()
    disk = shutil.disk_usage(str(target_path))

    return HardwareProfile(
        app_version=__version__,
        git_commit=_get_git_commit(target_path),
        os_name=platform.system(),
        os_release=platform.release(),
        os_version=platform.version(),
        architecture=platform.machine(),
        python_version=platform.python_version(),
        cpu_model=_get_cpu_model(),
        cpu_physical_cores=psutil.cpu_count(logical=False) or 1,
        cpu_logical_threads=psutil.cpu_count(logical=True) or 1,
        ram_total_gb=round(mem.total / (1024**3), 2),
        ram_available_gb=round(mem.available / (1024**3), 2),
        gpus=query_nvidia_gpus(),
        workspace_disk=DiskInfo(
            mount_point=str(target_path.anchor or target_path),
            total_gb=round(disk.total / (1024**3), 2),
            free_gb=round(disk.free / (1024**3), 2),
        ),
        installed_packages=_get_installed_packages(),
    )
