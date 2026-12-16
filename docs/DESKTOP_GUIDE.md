# LocalMind AI — Standalone Desktop Installation & Offline Distribution Guide

LocalMind AI is packaged as a standalone **Tauri v2** desktop application using native Windows **WebView2** (or WebKitGTK on Linux), a frozen **PyInstaller** FastAPI + RAG backend sidecar, and bundled **`llama.cpp`** inference binaries—requiring **no Python, Node.js, or external browser** on the end user's computer.

---

## 1. Windows Installation & Uninstallation

### Installing (Windows 10 / 11 x64)
1. Locate the generated NSIS installer:
   ```text
   frontend/src-tauri/target/release/bundle/nsis/LocalMind AI_0.1.0_x64-setup.exe
   ```
2. Double-click the installer (installs in per-user mode—no Administrator elevation required).
3. Launch **LocalMind AI** from the **Windows Start Menu** or **Desktop shortcut**.
4. On startup, the desktop shell automatically:
   - Picks free ephemeral loopback ports on `127.0.0.1` (zero port conflicts).
   - Generates a fresh 256-bit random session token (`X-LocalMind-Token`) restricting local API access strictly to the desktop window.
   - Starts the managed `localmind-backend.exe` sidecar and waits for `/api/health`.
   - Enforces single-instance behavior and remembers your window size/position across restarts.

### Uninstalling
- Open **Windows Settings → Apps → Installed apps → LocalMind AI → Uninstall** (or run the uninstaller in `%LOCALAPPDATA%\LocalMind AI\uninstall.exe`).
- User data (`%APPDATA%\ai.localmind.desktop\`) and local model files (`%LOCALAPPDATA%\ai.localmind.desktop\models\`) are preserved separately from the protected program installation directory unless manually deleted.

---

## 2. Offline Model & Embedding Import Procedure (Zero Internet Required)

To avoid shipping a 7+ GB installer, quantized GGUF models and the offline embedding model are stored externally in user-writable folders and can be transferred via USB drive or local network without internet access:

### Step A — Import Local GGUF Quantized Language Models
1. Copy one or more verified `.gguf` files (e.g., `Qwen3-1.7B-Q4_K_M.gguf`, `Q5_K_M`, `Q8_0`, `BF16`) to any local folder on the target machine (or directly into `%LOCALAPPDATA%\ai.localmind.desktop\models\`).
2. Open **LocalMind AI → Models**:
   - Click **Import .gguf** to select an individual GGUF file via the native Windows file picker (verifies GGUF magic header, SHA-256 checksum, and RAM feasibility), **or**
   - Click **Models Folder** to point LocalMind AI to an entire directory of existing `.gguf` files and click **Scan**.
3. Click **Load Model** on your chosen quantization configuration.

### Step B — Import Offline Multilingual Embedding Model (for Local RAG)
1. On a machine with initial setup access, prepare the offline embedding folder once:
   ```powershell
   & backend\.venv\Scripts\python.exe scripts\download_embedding_model.py
   ```
   This saves `intfloat/multilingual-e5-small` (~470 MB, 384-dim) into `models/embeddings/multilingual-e5-small/`.
2. Copy that folder onto the offline machine (e.g., `%LOCALAPPDATA%\ai.localmind.desktop\models\embeddings\multilingual-e5-small\`).
3. Open **LocalMind AI → Settings → Local Storage & Offline Model Directories → Change** next to *Offline Embedding Model Directory* and select the copied folder.
4. LocalMind AI loads embeddings strictly with `local_files_only=True`—zero Hugging Face network calls.

---

## 3. Storage Architecture (OS-Native Writable Paths)

| Data Type | Windows Desktop Path | Linux Desktop Path |
|---|---|---|
| SQLite DB (conversations, metadata, settings) | `%APPDATA%\ai.localmind.desktop\data\database\localmind.db` | `~/.local/share/ai.localmind.desktop/data/database/localmind.db` |
| Imported Documents & FAISS Indexes | `%APPDATA%\ai.localmind.desktop\data\documents\` & `indexes\` | `~/.local/share/ai.localmind.desktop/data/` |
| Backend Logs | `%APPDATA%\ai.localmind.desktop\data\logs\backend.log` | `~/.local/share/ai.localmind.desktop/data/logs/backend.log` |
| Experiment Results | `%APPDATA%\ai.localmind.desktop\research\results\` | `~/.local/share/ai.localmind.desktop/research/results/` |
| Large GGUF Models (configurable) | `%LOCALAPPDATA%\ai.localmind.desktop\models\` | `~/.local/share/ai.localmind.desktop/models/` |

---

## 4. Developer Build Commands

### Desktop Development Mode (Fast Iteration, Uses Repo `backend/.venv` + Vite HMR)
```powershell
cd frontend
npm run tauri:dev
```

### Full Production Build (Windows Standalone App + NSIS Installer)
```powershell
# 1. (Optional) Regenerate custom multi-resolution app icons
& backend\.venv\Scripts\python.exe scripts\generate_icons.py

# 2. Freeze Python FastAPI + RAG backend (--onedir) & stage llama.cpp runtime DLLs
& backend\.venv\Scripts\python.exe scripts\build_backend_sidecar.py

# 3. Build React production bundle, Tauri v2 Rust executable, and Windows NSIS installer
cd frontend
npm run tauri:build
```

### Linux Build Support (Ubuntu 22.04 / 24.04)
1. Install Tauri v2 system prerequisites:
   ```bash
   sudo apt update && sudo apt install -y libwebkit2gtk-4.1-dev build-essential curl wget file libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev
   ```
2. Place Linux `llama-server` binaries into `tools/llama.cpp/`.
3. Run `python scripts/build_backend_sidecar.py`, then in `frontend/`:
   ```bash
   npm run tauri:build -- --bundles appimage,deb
   ```

---

## 5. Preserving Scientific Reproducibility
- Closing the desktop window sends an authenticated `POST /api/system/shutdown` to unload `llama-server.exe` cleanly and closes the Win32 Job Object (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`), preventing orphaned background processes.
- Telemetry polling pauses automatically when the desktop window is minimized/hidden (`document.hidden`).
- The CLI factorial benchmark runner (`research/benchmark/run_benchmark.py`) remains completely unchanged and shares the exact same underlying inference, embedding, retrieval, and resource-monitoring code as the desktop app.
