# LocalMind AI — Standalone Desktop Migration Plan (Tauri v2)

**Target:** Package the existing LocalMind AI application (React + TypeScript + Vite + Tailwind + FastAPI + `llama.cpp` + local FAISS/E5 RAG + CLI benchmark runner) into a lightweight, installable Windows desktop application using **Tauri v2** (with cross-platform Linux compatibility where feasible).

---

## 1. Pre-Migration Environment Audit (Verified)

| Prerequisite | Status on Current Machine | Action Needed |
|---|---|---|
| **WebView2 Runtime** | Installed (`159.0.4402.55`) | Ready (native Windows 11 WebView2 — ~50–100 MB lighter than Electron Chromium). |
| **Node.js / npm** | Installed (`v22.18.0` / `10.9.3`) | Ready. |
| **Python venv + Backend** | Installed (`3.11.9`, 21/21 tests passing) | Ready; add `pyinstaller` for standalone frozen backend executable. |
| **Visual Studio 2022** | Installed (`C:\Program Files\Microsoft Visual Studio\2022\Community`) — **C++ MSVC linker (`link.exe`) NOT yet installed** | Install VS 2022 `Desktop development with C++` (`Microsoft.VisualStudio.Component.VC.Tools.x86.x64` + Windows 11 SDK) via Visual Studio Installer / `winget`. |
| **Rust Toolchain (`rustup`/`cargo`)** | Not installed | Install via `winget install Rustlang.Rustup` (default `x86_64-pc-windows-msvc` target). |

---

## 2. Target Desktop Architecture

```text
LocalMind AI.exe (Tauri v2 Rust Shell, ~8-15 MB)
 ├── Native WebView2 Window (loads bundled frontend/dist/ — NO Vite server in production)
 │    ├── Persistent window size & position (tauri-plugin-window-state)
 │    ├── Single-instance lock (tauri-plugin-single-instance)
 │    └── Native file/folder pickers (tauri-plugin-dialog)
 ├── Managed Local Backend Sidecar (PyInstaller localmind-backend.exe)
 │    ├── Bound strictly to 127.0.0.1:<ephemeral_free_port> (zero port conflicts)
 │    ├── Protected by per-launch 256-bit random X-LocalMind-Token header
 │    ├── Restricted CORS (tauri.localhost + localhost)
 │    ├── Startup health-check polling (/api/health) before showing main UI
 │    └── Graceful shutdown (/api/system/shutdown + OS Job Object cleanup on exit)
 ├── Bundled llama.cpp Inference Binary (resources/llama.cpp/llama-server.exe)
 │    └── Dynamically assigned localhost port + isolated process RAM tracking
 └── OS-Native Writable Storage (never writes mutable data to Program Files)
      ├── Windows: %APPDATA%\LocalMind AI\  (SQLite DB, docs, FAISS indexes, results, logs)
      ├── Linux:   ~/.local/share/localmind-ai/
      └── Configurable Models Folder (default: %LOCALAPPDATA%\LocalMind AI\models or user-chosen dir)
```

---

## 3. Packaging Strategy: Why PyInstaller `--onedir` + External Models?

1. **Why PyInstaller `--onedir` (not `--onefile`) for the Python FastAPI sidecar?**
   - Our RAG stack includes `torch` (CPU), `sentence-transformers`, `faiss-cpu`, `pymupdf`, and `scipy`.
   - `--onefile` decompresses hundreds of MB into `%TEMP%` on *every* launch (slow startup + antivirus false positives + temp disk churn).
   - `--onedir` bundles cleanly inside Tauri's installer resources (`resources/backend/`), starts in ~1–2 seconds, uses zero temp extraction, and leaves Python process RSS cleanly measurable.
2. **Why keep GGUF LLMs and optional embeddings outside the installer?**
   - Embedding all four `Qwen3-1.7B` GGUFs (`7.12 GB`) inside an installer would create an unusable 7+ GB installer.
   - Instead, the installer ships the lightweight desktop app + backend + `llama-server.exe`, and provides:
     - **Offline Import:** Select existing local `.gguf` files or an existing local `models/` folder + local `multilingual-e5-small/` embedding directory via native OS dialogs.
     - **Explicit User-Approved Download:** Optional download guidance/trigger only when requested by the user.
3. **Preserving Research Validity:**
   - The CLI benchmark runner (`research/benchmark/run_benchmark.py`) remains completely unchanged and shares the exact same core inference/RAG modules, controlled hyperparameters, and isolated RAM measurement methodology.

---

## 4. Incremental Implementation Phases

- **Increment 1 (Backend Desktop Readiness — Implementing Now):**
  - OS AppData directory configuration (`LOCALMIND_DATA_DIR`, `LOCALMIND_MODELS_DIR`, `LOCALMIND_LOGS_DIR`).
  - Dynamic localhost port selection for both FastAPI and `llama-server` (no port collisions).
  - Per-launch `LOCALMIND_AUTH_TOKEN` middleware + Tauri origin CORS support.
  - Graceful `/api/system/shutdown` endpoint + signal handlers to cleanly terminate `llama-server.exe`.
  - Local model management endpoints: `/api/models/import` (with GGUF header, SHA-256, and RAM/disk feasibility checks), `/api/models/storage` (configurable models & offline embedding folders), `/api/models/readiness`, and `/api/documents/import-path`.
- **Increment 2 (Frontend Desktop Bridge & UX — Implementing Now):**
  - `frontend/src/services/desktop.ts` abstraction supporting both Tauri IPC and standard browser dev mode.
  - Startup loading screen with health-check progress and actionable error recovery.
  - Native file/folder picker integration for importing GGUF models, changing model storage dir, configuring offline embeddings dir, and importing local PDF/DOCX/TXT docs.
  - Visibility-aware telemetry polling pause when window is hidden/minimized.
- **Increment 3 (Toolchain Setup & Tauri v2 Shell — Pending User Approval for Rust + VS C++ Build Tools):**
  - Install Rust (`rustup`), VS 2022 C++ Build Tools workload, and `pyinstaller`.
  - Initialize `frontend/src-tauri/` with Tauri v2, custom LocalMind AI icon set, capability-restricted permissions (`dialog`, `window-state`, `single-instance`), and Rust backend lifecycle supervisor (ephemeral port, auth token generation, health-check wait, Windows Job Object / graceful shutdown).
- **Increment 4 (PyInstaller Sidecar Packaging & Production Windows NSIS Installer):**
  - Build standalone `localmind-backend` via PyInstaller (`scripts/build_backend_sidecar.py`).
  - Build production Windows NSIS installer (`npm run tauri:build`) with desktop shortcut & Start Menu integration.
- **Increment 5 (Clean Desktop Acceptance Verification & Distribution Docs):**
  - Verify all 12 acceptance criteria end-to-end on the installed Windows desktop app (offline inference, RAG, persistence across restart, clean process shutdown with zero orphan `llama-server.exe` or backend processes).
  - Document installation, uninstallation, offline model/embedding import, and Linux build steps.
