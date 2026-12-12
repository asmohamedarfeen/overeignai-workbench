# SovereignAI Workbench — Local Model Architecture (`models.md`)

This document defines the **Hybrid Resident + Fast On-Demand Swap** local model strategy for **SovereignAI Workbench**, optimized for an Apple Silicon Mac with **24 GB Unified Memory** while remaining extensible to multi-GPU enterprise servers.

---

## 1. Memory Budget (24 GB Unified Memory Mac)

To keep the system responsive without macOS swap thrashing or OOM crashes, total active AI memory (weights + KV cache + runtime overhead) must stay within **~14–16 GB**:

| Component | Estimated RAM | Notes |
| :--- | :--- | :--- |
| **macOS & System** | ~4–5 GB | OS, WindowServer, background services |
| **App & Sandbox Stack** | ~3–4 GB | Docker (PostgreSQL + `--network=none` sandbox), FastAPI, React/Vite, browser |
| **AI Model Budget (Safe Ceiling)** | **~14–16 GB** | Model weights + KV cache + OCR/embeddings |

---

## 2. Selected Architecture: Hybrid Resident + On-Demand Swap

Instead of forcing all heavy specialists into RAM simultaneously, lightweight routing/retrieval services stay **always resident**, while `7B–14B` specialist models load **on demand** from Apple Silicon SSD (~1–3 s swap time).

### 2.1 Always-Resident Tier (~3.5–4.5 GB Total)

These components stay loaded continuously for instant routing, retrieval, and OCR:

| Role | Model | Quantization / Format | Weights RAM | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Router & Fast Summarizer** | `Qwen3-4B` | `Q4_K_M` (GGUF) or 4-bit MLX | ~2.6 GB | Task classification, quick Q&A, fast document summaries |
| **Embeddings** | `nomic-embed-text` *(default)* or `BGE-M3` *(if multilingual/8k needed)* | FP16 / INT8 | ~0.3 GB *(or ~1.2 GB)* | Hybrid RAG dense vector indexing & query embedding |
| **OCR Engine** | `PaddleOCR` | On-device weights | ~0.3–0.5 GB | Text & table extraction from scanned PDFs, forms, and notes |

### 2.2 On-Demand Specialist Tier (Loaded per Task)

Only the active specialist(s) required for the current workflow step are kept in memory:

| Role | Model | Quantization / Format | Weights RAM | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Planner & Reasoning** | `Qwen3-8B` *(default)* or `Qwen3-14B` *(deep reasoning)* | `Q4_K_M` (GGUF) or 4-bit MLX | ~5.2 GB / ~9.0 GB | Multi-step planning, SOP synthesis, approval notes |
| **Coding & Calculations** | `Qwen2.5-Coder-7B-Instruct` | `Q4_K_M` (GGUF) or 4-bit MLX | ~4.7 GB | Internal tools, Python scripts, deterministic engineering calculations |
| **Vision & Engineering Drawings** | `Qwen2.5-VL-7B-Instruct` | `Q4_K_M` (GGUF) or 4-bit MLX | ~5.5 GB | P&IDs, inspection photos, scanned engineering diagrams |

---

## 3. Safe Concurrency Rules

- **Default Safe Combination (~13.5 GB peak with KV cache):**
  - Always-resident tier (`~3.5 GB`) + **one** `7B–14B` specialist (`~4.7–9.0 GB`) + KV cache (`~1.5–2.5 GB`).
- **Dual-Specialist Coding + Planning (~13.5–14.5 GB peak):**
  - `Qwen3-8B` (`~5.2 GB`) + `Qwen2.5-Coder-7B` (`~4.7 GB`) + `nomic-embed-text` (`~0.3 GB`) + `PaddleOCR` (`~0.5 GB`) can coexist comfortably; swap in `Qwen2.5-VL-7B` only when an image or P&ID is uploaded.
- **Avoid:** Loading `Qwen3-14B` (`~9.0 GB`) alongside `Qwen2.5-VL-7B` (`~5.5 GB`) or `Qwen2.5-Coder-7B` (`~4.7 GB`) simultaneously on 24 GB RAM.

---

## 4. Mandatory Inference Runtime Settings (Ollama / llama.cpp / MLX)

Configure the local inference runtime with these settings to prevent KV-cache memory spikes:

```env
# Keep at most 2 LLM models loaded simultaneously; evict LRU automatically
OLLAMA_MAX_LOADED_MODELS=2
# Unload idle specialist models after 5 minutes to free unified memory
OLLAMA_KEEP_ALIVE=5m
# Enable Flash Attention + quantized KV cache to halve context memory usage
OLLAMA_FLASH_ATTENTION=1
OLLAMA_KV_CACHE_TYPE=q8_0
# Force offline / loopback-only binding (air-gap compliance)
OLLAMA_HOST=127.0.0.1:11434
```

- **Context Window (`num_ctx`):** Default to `8192` (max `16384` for long SOPs). Avoid `32768+` on 24 GB RAM as KV cache grows linearly with context length.
- **Apple Silicon Acceleration:** Prefer `MLX` 4-bit (`mlx-lm` / `mlx-vlm`) or Ollama Metal-accelerated `Q4_K_M` GGUF builds.

---

## 5. Pluggable Model Registry Schema (Zero-Redesign Swappability)

New open-weight models are added declaratively via configuration without modifying orchestration or router code:

```yaml
# config/models.yaml
runtime:
  provider: "openai_compatible"
  base_url: "http://127.0.0.1:11434/v1"
  max_loaded_models: 2

models:
  - id: "qwen3:4b-q4_K_M"
    role: "router_summary"
    capabilities: ["routing", "summarization", "quick_qa"]
    ram_gb: 2.6
    num_ctx: 8192
    resident: true

  - id: "qwen3:8b-q4_K_M"
    role: "planner"
    capabilities: ["planning", "reasoning", "document_drafting"]
    ram_gb: 5.2
    num_ctx: 16384
    resident: false

  - id: "qwen2.5-coder:7b-instruct-q4_K_M"
    role: "coder"
    capabilities: ["coding", "debugging", "calculations"]
    ram_gb: 4.7
    num_ctx: 16384
    resident: false

  - id: "qwen2.5-vl:7b-instruct-q4_K_M"
    role: "vision"
    capabilities: ["vision", "diagram_analysis", "image_ocr"]
    ram_gb: 5.5
    num_ctx: 8192
    resident: false

  - id: "nomic-embed-text"
    role: "embeddings"
    capabilities: ["embeddings"]
    ram_gb: 0.3
    resident: true
```

---

## 6. Scaling to Enterprise GPU Servers

When deploying on an organization's dedicated GPU server (48–160+ GB VRAM), only `config/models.yaml` changes—the router, planner, RAG, and sandbox remain identical:

| Role | 24 GB Mac (Demo / Workstation) | Enterprise Server (48–160+ GB VRAM) |
| :--- | :--- | :--- |
| **Planner / Reasoning** | `Qwen3-8B` / `14B` (`Q4_K_M`) | `Qwen3-32B` / `72B` / `120B-class` |
| **Coding** | `Qwen2.5-Coder-7B` (`Q4_K_M`) | `Qwen2.5-Coder-32B` / `Qwen3-Coder` |
| **Vision** | `Qwen2.5-VL-7B` (`Q4_K_M`) | `Qwen2.5-VL-32B` / `72B` |
| **Embeddings** | `nomic-embed-text` | `BGE-M3` + `BGE-Reranker-Large` |
