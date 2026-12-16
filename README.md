# DeskLLM (LocalMind AI)

**Optimization of Offline AI Assistants Using Model Quantization and Retrieval-Augmented Generation on Consumer-Grade Hardware**  
*(Optimasi Asisten Kecerdasan Buatan Berbasis Offline Menggunakan Kuantisasi Model dan Retrieval-Augmented Generation pada Perangkat Komputasi Kelas Konsumen)*

DeskLLM (formerly LocalMind AI) is an undergraduate Informatics thesis desktop application and reproducible scientific research workbench. It evaluates the trade-offs between **answer accuracy**, **inference speed**, and **computational resource consumption** across GGUF model quantization formats (`BF16`/`F16`, `Q8_0`, `Q5_K_M`, `Q4_K_M`) and Retrieval-Augmented Generation (`Disabled` vs. `Enabled`) on consumer-grade hardware without relying on cloud AI APIs.

---

## Key Features

- **Fully Local Desktop App (Tauri v2 + React + FastAPI + llama.cpp):** Standalone Windows installer with bundled Python sidecar, dynamic loopback port, per-launch token authentication, single-instance lock, and zero orphan background processes.
- **Native Frosted Glass UI, Bilingual EN/ID & Appearance Controls:** Full **English & Bahasa Indonesia** interface toggle; Light, Dark, and System themes; optional Ambient Gradient background with intensity control; configurable Frosted Glass blur and Reduced Transparency mode; native `Ctrl + Scroll` / `Ctrl + +/-/0` application zoom (`75%–200%`).
- **Authorized Local Folder Access & Scoped RAG:** Offline multilingual embeddings (`intfloat/multilingual-e5-small`) + FAISS retrieval supporting individual document imports, one-time folder imports, and read-only **Linked Local Folders** with strict path/symlink boundary enforcement, sensitive-file exclusions, incremental mtime/SHA-256 sync, safe revocation, and per-conversation Knowledge Source selection.
- **Reproducible Scientific Benchmarking:** Controlled 8-configuration factorial CLI runner (`E01`–`E08`), process-isolated RAM telemetry, paired Wilcoxon signed-rank analysis, Pareto frontier evaluation, and CSV/JSON export.

---

## Project Status

| Phase | Milestone | Status |
|---|---|---|
| **Phase 0** | Feasibility assessment, hardware audit, architecture & plan | Completed |
| **Phase 1** | Local AI inference POC, telemetry, hardware profiler, unit tests | **Completed & Verified** (`16.38 tok/s` CPU-only on Qwen3-1.7B Q4_K_M) |
| **Phase 2** | Local RAG pipeline (parsing, chunking, embeddings, FAISS, citations) | **Completed & Verified** (PDF/DOCX/TXT/MD/CSV/JSON, offline E5-small + FAISS) |
| **Phase 3** | Reproducible CLI benchmark runner & pilot evaluation dataset | **Completed & Verified** (`E01`–`E08` pilot: 64 runs, 0 failures) |
| **Phase 4** | Full-stack FastAPI backend + React Assistant Mode | **Completed & Verified** |
| **Desktop & UI** | Standalone Tauri v2 Desktop App (`DeskLLM`), Frosted Glass UI, Linked Folders & Zoom | **Completed & Verified** (`DeskLLM_0.1.0_x64-setup.exe`, 25/25 `pytest` pass) |
| **Phase 5+** | Expanded 200–300 question dataset, full E01–E08 experiments & thesis manuscript | In Progress / Planned |

See [`docs/DESKTOP_GUIDE.md`](docs/DESKTOP_GUIDE.md), [`docs/IMPLEMENTATION_PLAN.md`](docs/IMPLEMENTATION_PLAN.md), and [`docs/PROGRESS.md`](docs/PROGRESS.md) for details.

---

## Repository Layout

```text
.
├── backend/                # FastAPI backend, llama.cpp inference, RAG, folder sync & tests
├── frontend/               # React + TypeScript + Vite + Tailwind + Tauri v2 desktop shell
├── research/               # Controlled CLI benchmark runner, evaluation metrics & pilot results
├── data/                   # Sample corpus & pilot dataset (runtime DBs/indexes ignored in git)
├── models/                 # Local GGUF models & offline embeddings (ignored in git)
├── tools/llama.cpp/        # Prebuilt llama.cpp binaries (ignored in git)
├── scripts/                # Setup, sidecar builder, icon generator & hardware profiler scripts
└── docs/                   # Desktop guide, architecture, implementation plan & progress log
```

---

## Quick Start (Development)

```powershell
# 1. Backend environment
python -m venv backend\.venv
backend\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt

# 2. Run automated backend tests (25 tests, no GGUF download required)
pytest backend\tests -v

# 3. Frontend dependencies
cd frontend
npm install

# 4. Run full-stack web dev mode (separate terminals)
# Terminal A: python scripts\run_backend.py --host 127.0.0.1 --port 8000
# Terminal B: cd frontend; npm run dev

# 5. Build standalone Windows desktop installer (Tauri v2)
# python scripts\build_backend_sidecar.py
# cd frontend; npm run tauri:build
```

Large model weights (`*.gguf`), offline embedding weights (`models/embeddings/`), `llama.cpp` binaries, and build artifacts are intentionally excluded from Git. See [`docs/DESKTOP_GUIDE.md`](docs/DESKTOP_GUIDE.md) for model download and offline import instructions.

---

## Guiding Principle

> The offline AI assistant is the implementation. Quantization and Retrieval-Augmented Generation are the proposed methods. Experimental evaluation and computational optimization are the scientific research.
