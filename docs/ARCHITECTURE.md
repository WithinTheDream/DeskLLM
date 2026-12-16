# LocalMind AI — System Architecture

## 1. Architectural Principles

1. **Single Shared Core for Assistant & Research Modes:** Both Assistant Mode (chat UI) and Research Mode (CLI benchmark runner & Research Dashboard) invoke the exact same inference, embedding, retrieval, and telemetry services. This eliminates measurement drift between the product and the experiment harness.
2. **Modular Layered Design:** Clear separation between Presentation, Application API, AI & Retrieval Services, Research Instrumentation, and Local Data Persistence.
3. **Hardware-Aware & Process-Isolated Inference:** The local LLM runs in a dedicated `llama-server` child process bound exclusively to `127.0.0.1`, enabling exact process memory tracking, clean model switching, and graceful OOM recovery.
4. **Offline-First & Local-Only:** All inference, embeddings, FAISS vector search, SQLite persistence, and frontend assets run locally with zero cloud AI dependencies.

---

## 2. Layered Architecture Overview

```mermaid
flowchart TB
    subgraph Presentation["Presentation Layer (Phase 4-5)"]
        UI["React + TypeScript + Tailwind + shadcn/ui"]
        AssistantUI["Assistant Mode (Chat, Knowledge Base, Models)"]
        ResearchUI["Research Mode (Lab, Datasets, Results, Pareto)"]
        CLI["CLI Benchmark Runner (Phase 1 & 3)"]
    end

    subgraph Application["Application Layer (FastAPI — Phase 4)"]
        API["REST & SSE Streaming API (127.0.0.1:8000)"]
        ChatOrch["Chat & QA Orchestrator"]
        DocMgr["Document Manager"]
        ModelMgr["Model Registry & Lifecycle Manager"]
        ExpMgr["Experiment Orchestrator"]
    end

    subgraph AIServices["AI & Retrieval Layer (Phase 1-2)"]
        InfAbs["InferenceProvider Abstraction"]
        LlamaSrv["LlamaCppServerProvider (llama-server subprocess)"]
        Parser["Document Parser (PyMuPDF / python-docx / TXT)"]
        Chunker["Configurable Text Chunker"]
        Embedder["Local Embedding Service (SentenceTransformers)"]
        FAISS["FAISS Vector Index (Cosine Similarity)"]
        PromptMgr["Grounded Prompt & Citation Builder"]
    end

    subgraph Research["Research & Telemetry Layer (Phase 1, 3, 5)"]
        HW["Hardware Profiler"]
        Mon["Resource Monitor (psutil + nvidia-smi)"]
        Bench["Benchmark Runner (E01-E08 Factorial)"]
        Eval["Evaluation & Metrics (EM, F1, Recall@k, MRR, Rubric)"]
        Stats["Statistical Analysis & Pareto Frontier"]
    end

    subgraph Data["Local Data Layer"]
        SQLite["SQLite Database"]
        DocStore["Local Document Store"]
        VecStore["Persistent FAISS Indexes"]
        ModelStore["Local GGUF Models + registry.json"]
        ResStore["Raw & Processed Experiment JSON/CSV"]
    end

    UI --> API
    CLI --> InfAbs
    CLI --> Bench
    API --> ChatOrch & DocMgr & ModelMgr & ExpMgr
    ChatOrch --> InfAbs & FAISS & PromptMgr
    DocMgr --> Parser --> Chunker --> Embedder --> FAISS
    ModelMgr --> InfAbs --> LlamaSrv
    ExpMgr --> Bench --> InfAbs & FAISS & Mon & Eval
    Eval --> Stats
    LlamaSrv --> ModelStore
    FAISS --> VecStore
    DocMgr --> DocStore & SQLite
    Bench --> ResStore & SQLite
```

---

## 3. Question-Answering Pipelines

### RAG-Enabled (`E02`, `E04`, `E06`, `E08`)
1. Receive user question.
2. Encode question using local embedding model (`query: ...` prefix for E5) and measure `embedding_ms`.
3. Search local FAISS index (L2-normalized inner product = Cosine Similarity) for top-`k` passages and measure `retrieval_ms`.
4. Build grounded prompt treating retrieved passages strictly as untrusted reference text (never executable instructions), requesting inline citations or abstention if unsupported.
5. Stream/generate response from `llama-server` and capture `ttft_ms`, `prompt_ms`, `prompt_tps`, `gen_tps`, `total_ms`, token counts, and peak RAM/CPU/VRAM.
6. Return answer + traceable source metadata (document title, page/section, similarity score, snippet).

### RAG-Disabled (`E01`, `E03`, `E05`, `E07`)
1. Bypass embedding and FAISS retrieval completely (`retrieval_ms = 0`).
2. Format question with matched base system prompt (identical formatting/parameters minus retrieval context).
3. Run local inference and capture identical telemetry metrics.

---

## 4. Telemetry & Memory Measurement Methodology

To distinguish **system-wide** from **application-specific** consumption (Section 13D & 16):
- **System-wide:** `psutil.virtual_memory()`, `psutil.cpu_percent()`.
- **Inference process (`llama-server` PID):** Dedicated background sampler thread polls `rss_bytes`, `vms_bytes`, and process `cpu_percent` at a fixed interval (default 100 ms) during model load and inference, capturing baseline, mean, and **peak RSS**.
- **Backend / Embedding process (current Python PID):** Sampled separately so RAG embedding + FAISS memory overhead can be quantified independently from LLM quantization memory.
- **GPU / VRAM (optional):** Queried via `nvidia-smi` when an NVIDIA GPU is present, explicitly logging `gpu_layers = 0` during CPU-only baseline runs.
- **Documented Limitation:** OS page caching and memory-mapped GGUF files (`mmap`) affect RSS reporting; therefore both `mmap` configuration and pre-run available system RAM are recorded in every run's metadata.
