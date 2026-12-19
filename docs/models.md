# SovereignAI Workbench — Local Model Architecture (`models.md`)

This document defines the **Hybrid Resident + Fast On-Demand Swap** local model strategy and **OpenCode-inspired prompt/delegation harness** for **SovereignAI Workbench**, optimized for an Apple Silicon Mac with **24 GB Unified Memory** while remaining extensible to multi-GPU enterprise servers.

---

## 1. Memory Budget (24 GB Unified Memory Mac)

To keep the system responsive without macOS swap thrashing or OOM crashes, total active AI memory (weights + KV cache + runtime overhead) must stay within **~14–16 GB**:

| Component | Estimated RAM | Notes |
| :--- | :--- | :--- |
| **macOS & System** | ~4–5 GB | OS, WindowServer, background services |
| **App & Sandbox Stack** | ~3–4 GB | Docker (PostgreSQL + `--network=none` sandbox), FastAPI, React/Vite, browser |
| **AI Model Budget (Safe Ceiling)** | **~14–16 GB** | Model weights + KV cache + OCR/embeddings |

---

## 2. Active Local Model Roster (`models/registry/models.yaml`)

All models are registered declaratively in [models.yaml](file:///D:/harness/overeignai-workbench/models/registry/models.yaml) and routed via `ModelRouterService`:

### 2.1 Always-Resident Tier (~4.0 GB Weights)

| Model ID | Role | Quant | RAM | `num_ctx` | Tools | Prompt Template | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `qwen3.5:4b` | `router_planner` | `Q4_K_M` | 3.3 GB | `8192` | `true` | `qwen_fast` | Fast greetings, classification/routing, lightweight summaries, automatic fallback |
| `nomic-embed-text` | `embeddings` | `F16` | 0.3 GB | `2048` | `false` | *(none)* | Hybrid RAG embeddings (`search_document:` / `search_query:` prefixes) |
| `paddleocr` | `ocr` | `fp32` | 0.4 GB | `4096` | `false` | *(none)* | On-device PP-OCRv4 text & table extraction |

### 2.2 On-Demand Specialist Tier

| Model ID | Role | Quant | RAM | `num_ctx` | Tools | Prompt Template | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `qwen3.5:9b` | `general_reasoning` | `Q4_K_M` | 6.6 GB | `12288` | `true` | `qwen_orchestrator` / `qwen_vision` | Primary agent orchestrator, research/audit/plan runs, synthesis, multimodal vision/diagram/P&ID inspection |
| `qwen2.5vl:3b` | `vision_fast` | `Q4_K_M` | 3.2 GB | `8192` | `false` | `qwen_vision` | Lightweight fast vision-language model for quick photo inspection and visual OCR fallback |
| `qwen2.5-coder:7b` | `coding_specialist` | `Q4_K_M` | 4.7 GB | `8192` | `false` | `qwen_coder` | Tool-free coding specialist invoked via `delegate_coder_tool` for code generation, refactoring, and debugging |

### Why `qwen2.5-coder:7b` is Tool-Free Specialist-Delegated
In Ollama, `qwen2.5-coder:7b` emits raw JSON text rather than native structured tool calls when multi-tool schemas are attached. Instead of bypassing it completely, the harness uses an **OpenCode-style orchestrator + specialist split**:
1. **`qwen3.5:9b`** (native tool caller) researches the workspace/RAG, reads exact files, and plans changes.
2. **`delegate_coder_tool`** invokes **`qwen2.5-coder:7b` with `tools=[]`** and the dedicated `qwen_coder.txt` template + exact context to produce clean code/patches.
3. **`qwen3.5:9b`** applies minimal edits via `edit_file_tool`/`write_file_tool`, runs tests/sandbox checks, and reports verified results.
4. Both models are recorded in `models_used`, and a `model_switched` SSE event is streamed to the UI.

---

## 3. OpenCode-Inspired Modular Prompt Templates

System prompts live in `backend/app/modules/planner/prompts/` and are assembled dynamically by `prompt_builder.py` (analogous to OpenCode's `system.ts` + `instruction.ts`):

- **Model templates (`prompts/models/`):**
  - `qwen_fast.txt` — `qwen3.5:4b` concise chat/router template
  - `qwen_orchestrator.txt` — `qwen3.5:9b` research-first, read-before-edit engineering template
  - `qwen_coder.txt` — `qwen2.5-coder:7b` tool-free implementation & self-verification template
  - `qwen_vision.txt` — structured 5-section visual/diagram/P&ID inspection template
- **Agent profile templates (`prompts/agents/`):**
  - `build.txt` — 5-phase loop: `Research -> Plan -> Implement / Delegate -> Verify -> Report`
  - `plan.txt` — strict read-only phase (`CRITICAL: Plan mode ACTIVE`) with structured evidence/steps output
  - `explore.txt` — thoroughness-driven research, audit, review, comparison, and investigation profile
  - `compaction.txt` — structured compaction headers (`Goal`, `Instructions`, `Discoveries`, `Accomplished`, `Open Items`)
  - `synthesis.txt` — honest step-budget synthesis separating `Verified Findings` from `Remaining Unchecked Items`
- **Dynamic `<environment>` block:** Injects active model ID, role, profile, task type, OS, local date, workspace path, attached file, max steps, **only the tools actually equipped**, and bounded workspace `AGENTS.md` / `CONTEXT.md` instructions.

---

## 4. Safe Concurrency & Runtime Settings

```env
OLLAMA_MAX_LOADED_MODELS=2
OLLAMA_KEEP_ALIVE=5m
OLLAMA_FLASH_ATTENTION=1
OLLAMA_KV_CACHE_TYPE=q8_0
OLLAMA_HOST=127.0.0.1:11434
```

- Resident (`4.0 GB`) + `qwen2.5vl:3b` (`3.2 GB`) = **`7.2 GB` weights** for fast lightweight photo inspection.
- Resident (`4.0 GB`) + `qwen3.5:9b` (`6.6 GB`) = **`10.6 GB` weights** (comfortably inside the 16 GB budget).
- Dual-specialist peak (`qwen3.5:9b` + `qwen2.5-coder:7b` + OCR + embed) = **`12.0 GB` weights** (+ KV cache <= ~15 GB).
- Always keep `OLLAMA_HOST=127.0.0.1:11434` for zero external egress.

---

## 5. Scaling to Enterprise GPU Servers

When deploying on dedicated GPU servers (48–160+ GB VRAM), only `models/registry/models.yaml` changes:

| Role | 24 GB Mac (Workstation) | Enterprise Server (48–160+ GB VRAM) |
| :--- | :--- | :--- |
| **Orchestrator / Vision** | `qwen3.5:9b` (`Q4_K_M`) | `Qwen3.5-32B` / `72B` + dedicated VL |
| **Router / Fast Chat** | `qwen3.5:4b` (`Q4_K_M`) | `Qwen3.5-8B` |
| **Coding Specialist** | `qwen2.5-coder:7b` (`Q4_K_M`) | `Qwen2.5-Coder-32B` / `Qwen3-Coder` |
| **Embeddings** | `nomic-embed-text` | `BGE-M3` + `BGE-Reranker-Large` |
