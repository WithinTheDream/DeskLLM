# LocalMind AI — Phased Implementation Plan

Each phase has explicit, verifiable acceptance criteria. Do not advance to higher UI/optimization complexity until the current phase passes its acceptance criteria.

---

## Phase 0 — Feasibility Assessment & Architecture *(Current: Complete)*
- Inspect workspace, OS, CPU, RAM, GPU, disk, and installed dev tools.
- Evaluate model candidates (`Qwen3-1.7B`, `Qwen3-4B`) and embedding candidates (`intfloat/multilingual-e5-small`).
- Select inference engine (`llama.cpp` via `llama-server`) and pin architecture.
- Establish research risks, controlled variables, and experimental design (`E01`–`E08`).
- **Acceptance Criteria:** Hardware audit recorded; feasibility report, architecture doc, and repo scaffolding created.

## Phase 1 — Local AI Proof of Concept *(Current: Code Ready, Pending Model Approval)*
- Implement `HardwareInspector` and reproducibility metadata snapshotter.
- Implement `BaseInferenceProvider` + `LlamaCppServerProvider` (subprocess lifecycle, `/health`, streaming SSE + non-streaming `/v1/chat/completions`, native `timings` parsing, TTFT calculation).
- Implement `ResourceMonitor` (`psutil` background sampler for inference PID, backend PID, system RAM/CPU, and optional `nvidia-smi`).
- Implement `ModelRegistry` with SHA-256 verification and GGUF metadata tracking.
- Implement CLI proof-of-concept (`scripts/poc_inference.py`) and automated unit tests (`backend/tests/`).
- **Acceptance Criteria:**
  1. Automated unit tests pass (`pytest backend/tests`).
  2. With user-approved `llama-server` binary + 1 local GGUF model, `poc_inference.py` loads the model, generates an Indonesian response completely offline (network disconnected or localhost-only verified), and saves real latency, token speed, and memory telemetry JSON.

## Phase 2 — Local RAG Proof of Concept
- Implement document parsers (`PyMuPDF` for PDF with page numbers, `python-docx` for DOCX, native UTF-8 TXT/MD) with filename sanitization and checksum deduplication.
- Implement configurable chunker (chunk size, overlap, page/section metadata).
- Implement local `SentenceTransformers` embedding service (`intfloat/multilingual-e5-small`) cached locally for offline use.
- Implement persistent FAISS index (cosine similarity) + document/chunk metadata store (SQLite).
- Implement grounded Indonesian QA prompt template with abstention instruction and traceable citations.
- **Acceptance Criteria:** Ingest sample Indonesian academic PDFs/DOCX/TXT, answer document-grounded questions offline with page/document citations, and verify RAG-off vs. RAG-on pipeline switching.

## Phase 3 — Research Benchmarking Foundation
- Implement reproducible CLI benchmark runner (`research/benchmark/run_benchmark.py`).
- Support all 8 factorial configurations (`E01`–`E08`), warm-up runs, cold vs. steady-state tagging, randomized/counterbalanced ordering, failure/OOM logging, and checkpoint resume on interruption.
- Implement automated metrics (EM, Token-F1, Recall@k, Precision@k, MRR, retrieval latency, inference latency, peak RAM).
- Create pilot Indonesian academic dataset (20–30 manually verified QA pairs including unanswerable questions).
- **Acceptance Criteria:** Run a real multi-configuration pilot benchmark via CLI, persist raw JSONL + summary CSV, and verify zero fabricated data and consistent controlled variables.

## Phase 4 — Full-Stack Application (Assistant Mode)
- Implement FastAPI backend (`backend/app/main.py`) with OpenAPI schemas, SSE chat streaming, conversations CRUD, document upload/indexing/deletion (with FAISS rebuild), model switching, and live system telemetry endpoints.
- Implement React + TypeScript + Vite + Tailwind + shadcn/ui frontend with locally bundled fonts/assets, dark/light themes, Chat, Knowledge Base, Models, Performance Monitor, and Settings pages.
- **Acceptance Criteria:** End-to-end Assistant Mode works offline on `127.0.0.1` using the exact same core services as the CLI benchmark runner.

## Phase 5 — Research Dashboard & Optimization Analysis
- Implement Dataset Manager UI (JSON/CSV import, dev vs. held-out split protection, human 0/1/2 rubric grading UI for correctness & faithfulness).
- Implement Research Lab UI (non-blocking background experiment queue, live progress, cancellation, logs).
- Implement Experiment Results UI (Recharts visualizations, paired statistical tests via SciPy, Pareto frontier plot, hardware-budget filtering, CSV/JSON export).
- **Acceptance Criteria:** Launch, monitor, cancel/resume, analyze, and export real experiments from the UI without blocking Assistant Mode.

## Phase 6 — Testing, Offline Verification & Optimization
- Expand unit, integration, and system test suites (OOM handling, missing model, malformed PDF, interruption recovery, restart persistence).
- Execute documented offline verification test (network adapter disabled).
- Profile and fix any pipeline bottlenecks without altering experimental validity.
- **Acceptance Criteria:** All test suites green; offline verification checklist signed off.

## Phase 7 — Full Scientific Experiments (E01–E08)
- Finalize Indonesian academic document corpus and 200–300 manually verified evaluation QA pairs (dev + held-out split).
- Lock controlled variables and run complete factorial experiment (`E01`–`E08`) with repetitions.
- Conduct human rubric evaluation, statistical tests, and Pareto frontier analysis.
- **Acceptance Criteria:** Complete raw + processed results archived; conditional hardware recommendation derived strictly from measured evidence.

## Phase 8 — Academic Documentation & Defense Preparation
- Draft structured thesis support material (BAB I–V in formal Indonesian), architecture & methodology diagrams, reproducibility guide, and live defense demo script.
- **Acceptance Criteria:** All deliverables complete, traceable to real experiment IDs, and free of unverified claims.
