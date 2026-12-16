"""Package the LocalMind AI FastAPI backend as a standalone PyInstaller --onedir sidecar
and stage llama.cpp runtime binaries into frontend/src-tauri/resources/ for Tauri bundling.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
RESOURCES_DIR = REPO_ROOT / "frontend" / "src-tauri" / "resources"
BACKEND_STAGE = RESOURCES_DIR / "backend"
LLAMA_STAGE = RESOURCES_DIR / "llama.cpp"
BUILD_TMP = REPO_ROOT / "backend" / "build_sidecar"


def build_sidecar() -> None:
    is_win = platform.system() == "Windows"
    pyinstaller_bin = (
        REPO_ROOT / "backend" / ".venv" / "Scripts" / "pyinstaller.exe"
        if is_win
        else REPO_ROOT / "backend" / ".venv" / "bin" / "pyinstaller"
    )
    if not pyinstaller_bin.is_file():
        raise FileNotFoundError(f"PyInstaller not found at {pyinstaller_bin}. Install pyinstaller first.")

    dist_dir = BUILD_TMP / "dist"
    work_dir = BUILD_TMP / "work"
    spec_dir = BUILD_TMP / "spec"
    for d in (dist_dir, work_dir, spec_dir):
        d.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(pyinstaller_bin),
        "--noconfirm",
        "--onedir",
        "--name",
        "localmind-backend",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(spec_dir),
        "--paths",
        str(REPO_ROOT / "backend"),
        # Hidden imports needed by Uvicorn, FastAPI, Pydantic, SentenceTransformers, FAISS, PyMuPDF, python-docx
        "--hidden-import",
        "uvicorn.logging",
        "--hidden-import",
        "uvicorn.loops.auto",
        "--hidden-import",
        "uvicorn.protocols.http.auto",
        "--hidden-import",
        "uvicorn.protocols.websockets.auto",
        "--hidden-import",
        "uvicorn.lifespan.on",
        "--hidden-import",
        "multipart",
        "--hidden-import",
        "sentence_transformers",
        "--hidden-import",
        "faiss",
        "--hidden-import",
        "pymupdf",
        "--hidden-import",
        "docx",
        "--hidden-import",
        "scipy.stats",
        # Package data & importlib.metadata needed by transformers 5.x / sentence-transformers / kernels
        "--collect-data",
        "kernels",
        "--collect-data",
        "sentence_transformers",
        "--collect-data",
        "transformers",
        "--copy-metadata",
        "kernels",
        "--copy-metadata",
        "transformers",
        "--copy-metadata",
        "sentence-transformers",
        "--copy-metadata",
        "tokenizers",
        "--copy-metadata",
        "huggingface-hub",
        "--copy-metadata",
        "torch",
        "--copy-metadata",
        "safetensors",
        "--copy-metadata",
        "tqdm",
        "--copy-metadata",
        "regex",
        "--copy-metadata",
        "filelock",
        "--copy-metadata",
        "numpy",
        "--copy-metadata",
        "scipy",
        "--copy-metadata",
        "pyyaml",
        # Exclude heavy dev/test/UI packages not needed inside backend sidecar
        "--exclude-module",
        "pytest",
        "--exclude-module",
        "tkinter",
        "--exclude-module",
        "matplotlib",
        str(REPO_ROOT / "scripts" / "run_backend.py"),
    ]
    # Keep console subsystem so frozen sidecar logs cleanly (Tauri hides the window via CREATE_NO_WINDOW).

    print("Running PyInstaller to build standalone localmind-backend (--onedir)...")
    subprocess.run(cmd, check=True)

    built_dir = dist_dir / "localmind-backend"
    if not built_dir.is_dir():
        raise RuntimeError(f"Expected PyInstaller output at {built_dir}")

    if BACKEND_STAGE.exists():
        shutil.rmtree(BACKEND_STAGE)
    shutil.copytree(built_dir, BACKEND_STAGE)
    print(f"Staged standalone backend sidecar to: {BACKEND_STAGE}")


def stage_llama_binaries() -> None:
    src_llama = REPO_ROOT / "tools" / "llama.cpp"
    if not src_llama.is_dir():
        raise FileNotFoundError(f"llama.cpp binaries not found at {src_llama}")

    if LLAMA_STAGE.exists():
        shutil.rmtree(LLAMA_STAGE)
    LLAMA_STAGE.mkdir(parents=True, exist_ok=True)

    # Copy llama-server executable and required runtime DLLs/shared libs (skip unrelated CLI tools to keep installer lean)
    keep_prefixes = ("llama-server", "llama", "ggml", "mtmd", "lib")
    copied = 0
    for item in src_llama.iterdir():
        if not item.is_file():
            continue
        low = item.name.lower()
        if low.endswith(".dll") or low.endswith(".so") or low.startswith("llama-server"):
            shutil.copy2(item, LLAMA_STAGE / item.name)
            copied += 1
        elif any(low.startswith(p) for p in keep_prefixes) and low.endswith(".dylib"):
            shutil.copy2(item, LLAMA_STAGE / item.name)
            copied += 1

    print(f"Staged {copied} llama.cpp runtime files to: {LLAMA_STAGE}")


def main() -> int:
    build_sidecar()
    stage_llama_binaries()
    print("Desktop sidecar & inference runtime staging complete.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
