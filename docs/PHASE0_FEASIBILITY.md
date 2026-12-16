# Phase 0 — Feasibility Assessment & Hardware Audit

**Project:** LocalMind AI  
**Audit Date:** 2026-12-16  
**Target Environment Audited:** Local development workstation

---

## 1. Audited Hardware & Software Environment

Measured directly from the local machine via WMI/CIM and `nvidia-smi`:

| Component | Specification | Assessment |
|---|---|---|
| **Operating System** | Microsoft Windows 11 Pro 64-bit (`10.0.26300`) | Note: Thesis prompt targets Ubuntu Linux as initial dev env, but current host is Windows 11 Pro (WSL not installed). All code will be strictly cross-platform (Python `pathlib`, standard subprocess/HTTP, no OS-specific shell assumptions) so it runs identically on Windows 11 and Ubuntu Linux. |
| **CPU** | Intel Core i5-10400F @ 2.90 GHz (6 physical cores / 12 logical threads, Comet Lake, AVX2/FMA) | Good consumer mid-range CPU for CPU-only baseline inference using 6 physical threads (`-t 6`). |
| **System RAM** | 15.92 GB total (~5.12 GB free during active desktop session; ~10–12 GB available when background apps are closed) | Viable for small language models (1.7B–4B). Requires closing browsers/apps during controlled benchmarks, especially for `F16` runs. |
| **GPU** | NVIDIA GeForce GTX 1660 SUPER, **6144 MiB (6 GB) VRAM**, Driver `610.88`, CUDA UMD `13.3` (Turing, SM 7.5) | CPU-only (`-ngl 0`) remains the **mandatory baseline** per research requirements. Optional GPU offloading can be benchmarked cleanly as an auxiliary configuration. |
| **Disk Storage** | `C:` 952.81 GB total (**84.08 GB free**); `D:` 13.86 GB free; `E:` 5.92 GB free | Sufficient on `C:` for GGUF quantization sets (~9–18 GB) + embeddings (~0.5 GB) + virtualenvs + experiment logs. |
| **Installed Toolchain** | Python `3.11.9`, Node.js `v22.18.0`, npm `10.9.3`, Git `2.47.1`, `winget`, `nvidia-smi` | Ready for Python backend and React frontend. |
| **Missing Tools** | `llama.cpp` (`llama-server` / `llama-cli`), `ollama`, C/C++ build tools (`cl`, `gcc`, `cmake`) | No local C++ compiler installed; therefore **official prebuilt `llama.cpp` binaries** are strongly preferred over compiling `llama-cpp-python` from source. |

---

## 2. Inference Engine Recommendation

**Primary Research Engine:** Official prebuilt **`llama.cpp` (`llama-server`)** controlled through a Python `InferenceProvider` abstraction (`LlamaCppServerProvider`).

### Why `llama-server` (Subprocess + Local HTTP `127.0.0.1`) over `llama-cpp-python` or `Ollama`?

1. **Zero C++ compilation friction:** Works out-of-the-box on both Windows 11 (no MSVC/CMake needed) and Ubuntu Linux via official `ggml-org/llama.cpp` release binaries.
2. **Exact scientific telemetry:** Returns native `timings` (`prompt_n`, `prompt_ms`, `prompt_per_sec`, `predicted_n`, `predicted_ms`, `predicted_per_sec`) alongside exact token counts and SSE streaming for Time-to-First-Token (TTFT).
3. **Clean process-level memory isolation:** Running inference in a dedicated local child process allows `psutil` to measure **inference process RSS/peak RAM independently** from the FastAPI server and embedding/FAISS process — essential for answering RQ1 and RQ3 (separating quantization memory savings from RAG memory overhead).
4. **OOM crash isolation:** If a heavy configuration (e.g., `F16`) exhausts RAM, the child process exits cleanly while the Python benchmark runner stays alive, logs the failure transparently, and proceeds to the next configuration.
5. **Reproducible quantization control:** Directly loads exact, SHA-256-verified `.gguf` files with explicit `--ctx-size`, `--threads`, `--n-gpu-layers`, `--seed`, and `--temp`.
6. **Provider abstraction:** `BaseInferenceProvider` allows adding an optional `OllamaProvider` later without coupling application or benchmark code to one runtime.

---

## 3. Initial Language Model Candidates & Hardware Feasibility

All candidates below must share a **single base checkpoint** across `F16`, `Q8_0`, `Q5_K_M`, and `Q4_K_M` to maintain experimental validity.

| Candidate | License | Native Context | Approx. GGUF Sizes (`Q4_K_M` / `Q5_K_M` / `Q8_0` / `F16`) | Total Disk (4 quants) | 16 GB RAM CPU-Only Feasibility | Indonesian Capability |
|---|---|---|---|---|---|---|
| **Qwen3-1.7B** *(Recommended Initial Primary)* | Apache 2.0 | 32,768 tokens | ~1.28 GB / ~1.48 GB / ~1.80 GB / ~4.07 GB | ~8.6 GB | **High** — All 4 quantizations (`E01`–`E08`) fit comfortably in 16 GB RAM even with OS + RAG embeddings (~0.8 GB). Fast enough for 200–300 question factorial runs on i5-10400F CPU. | Strong multilingual (100+ languages incl. Indonesian) |
| **Qwen3-4B** *(Strong Quality Candidate)* | Apache 2.0 | 32,768 tokens | ~2.50 GB / ~2.89 GB / ~4.28 GB / ~8.00 GB | ~17.7 GB | **Tight on F16** — `Q4_K_M`, `Q5_K_M`, `Q8_0` fit well; `F16` (~8 GB weights + KV cache + RAG + OS) approaches 12–13 GB RAM (requires closing desktop apps) and will run slowly on CPU-only (~2–4 tok/s). | Very strong Indonesian reasoning & extraction |
| **Qwen2.5-3B-Instruct** *(Fallback Alternative)* | Qwen Research / Apache 2.0 check required | 32,768 tokens | ~1.93 GB / ~2.22 GB / ~3.25 GB / ~6.18 GB | ~13.6 GB | **Moderate-High** — Middle ground between 1.7B and 4B if Qwen3-4B `F16` is too slow or tight. | Strong Indonesian |

### Critical Experimental Control Note for Qwen3 Models
Qwen3 supports hybrid **Thinking Mode** (`<think>...</think>`). Leaving thinking mode uncontrolled introduces huge variance in generated tokens and latency across quantizations.
- **Decision:** Explicitly disable thinking mode (`enable_thinking=False` / `--reasoning-budget 0`) across all controlled QA benchmarks by default, and record this flag in every experiment's metadata.

### Recommended Model Selection Strategy
1. **Phase 1 POC:** Download **one** lightweight file first (`Qwen3-1.7B` `Q4_K_M`, ~1.28 GB) after user approval to verify offline inference, timing accuracy, and Indonesian output quality.
2. **Pilot Quality Check (Phase 2–3):** Evaluate whether `Qwen3-1.7B` provides sufficient Indonesian academic QA quality, or whether upgrading to `Qwen3-4B` (testing `F16` feasibility on clean 16 GB RAM first, or transparently documenting `Q8_0` as baseline if `F16` swaps/fails) produces a stronger thesis study.

---

## 4. Recommended Embedding Model (Phase 2)

| Candidate | Parameters | Size on Disk | Dim | Indonesian Retrieval Notes |
|---|---|---|---|---|
| **`intfloat/multilingual-e5-small`** *(Recommended)* | ~118M | ~470 MB | 384 | Strong multilingual retrieval (MTEB); lightweight (~0.5 GB RAM); uses explicit `query: ` and `passage: ` prefixes. |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | ~118M | ~470 MB | 384 | Solid prefix-free baseline alternative if comparison is desired. |

---

## 5. Research Risks, Assumptions & Mitigations

| Risk / Limitation | Impact | Mitigation |
|---|---|---|
| **Windows 11 host vs. Ubuntu Linux mention** | OS-specific scripts or memory semantics (`RSS` vs `WorkingSet`) could differ. | Write cross-platform Python code; record exact OS + `psutil` memory definition (`rss` / `vms` / Windows working set) in experiment metadata. |
| **Background OS memory pressure (5.12 GB free right now)** | `F16` runs may swap to disk, distorting latency measurements. | Require a pre-benchmark checklist (close browsers/Discord/IDE heavy tabs), log available RAM before every run, and detect swap/memory spikes. |
| **Qwen3 thinking token inflation** | Unpredictable latency and token counts. | Disable thinking mode deterministically in controlled configs and log the exact template/flags. |
| **Official `Qwen/Qwen3-*-GGUF` may omit `F16`** | All 4 quants must derive from the **exact same base checkpoint**. | Verify provenance/SHA-256 of GGUF files from a single verified conversion repo (e.g., `unsloth/Qwen3-1.7B-GGUF` or converting directly from official HF safetensors with `llama.cpp`'s `convert_hf_to_gguf.py` + `llama-quantize` for maximum scientific rigor!). |
| **Automated metric bias on open-ended Indonesian answers** | EM / Token-F1 alone under-scores valid paraphrases. | Combine automated metrics (EM, F1, Recall@k, MRR) with a documented 0/1/2 human grading rubric separating **correctness** and **faithfulness**. |
| **Single-machine hardware generality** | Results cannot be claimed as universally optimal across all consumer PCs. | Frame all recommendations conditionally on the tested hardware profile (i5-10400F, 16 GB RAM, CPU-only baseline + optional GTX 1660 SUPER 6 GB). |
