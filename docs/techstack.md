# SovereignAI Workbench — Finalized Tech Stack (`docs/techstack.md`)

This document locks in the approved technology stack for **SovereignAI Workbench**, aligned with [AGENTS.md](../AGENTS.md), [SovereignAI_Workbench_PRD.md](./SovereignAI_Workbench_PRD.md), and [models.md](./models.md).

---

## 1. Frontend
- **Framework:** React + TypeScript
- **Build Tool:** Vite
- **Styling:** Tailwind CSS
- **Real-Time Streaming:** Server-Sent Events (SSE) / WebSockets for live agent plan steps, model routing rationale, and network egress telemetry
- **Location:** `frontend/src/` (all API calls strictly inside `frontend/src/services/`)

---

## 2. Backend & Agent Harness
- **API Framework:** Python + **FastAPI** + **Pydantic v2**
- **Agent Harness:** **PydanticAI** (typed `@agent.tool` execution, strict schema validation, automatic retry for quantized local models) + a custom **`StateLoop`** in `backend/app/modules/planner/` (`Plan -> Route -> Execute -> Observe -> Verify -> Iterate`)
- **Model Router:** Custom task-aware router in `backend/app/modules/router/` driven by `models/registry/models.yaml`
- **Architecture:** Feature-modular (`api/`, `service/`, `repository/`, `models/`, `schemas/` per module under `backend/app/modules/`)

---

## 3. Local AI Inference & Models
- **24 GB Mac (Dev / Demo Runtime):** **Ollama** (`llama.cpp` + Apple Metal) over loopback OpenAI-compatible API (`http://127.0.0.1:11434/v1`)
  - Runtime controls: `OLLAMA_MAX_LOADED_MODELS=2`, `OLLAMA_KEEP_ALIVE=5m`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KV_CACHE_TYPE=q8_0`
- **Enterprise GPU Server (Scale-Up):** **vLLM** (drop-in OpenAI-compatible swap via `models/registry/models.yaml`, zero FastAPI code changes)
- **Model Strategy:** Hybrid Resident + Fast On-Demand Swap (see [models.md](./models.md))
  - *Always Resident:* `qwen3.5:4b` (`Q4_K_M`), `nomic-embed-text`, `paddleocr` (PaddleOCR PP-OCRv4/v6)
  - *On-Demand Specialists:* `qwen3.5:9b` (`Q4_K_M`, reasoning & vision), `qwen2.5-coder:7b` (`Q4_K_M`, tool-free coding specialist)

---

## 4. Database & Local Hybrid RAG
- **Relational Database:** **PostgreSQL** (users, RBAC, task/step state checkpoints, model registry metadata, immutable audit logs)
- **ORM & Migrations:** **SQLAlchemy** + **Alembic** (migrations stored in `db/migrations/`)
- **Vector + Lexical Search:** **FAISS** (dense vectors) + **`rank_bm25`** (exact industrial tag/SOP matching) + local **BGE Reranker**

---

## 5. Multimodal, OCR & Deliverable Generation
- **OCR:** **PaddleOCR** (`paddleocr`, PP-OCRv4/v6) — on-device extraction from scanned PDFs, handwritten notes, forms
- **Vision:** **Qwen3.5 9B** (`qwen3.5:9b`) for P&IDs, technical drawings, and inspection photos
- **Deliverable Generators:**
  - Word (`.docx`): `python-docx`
  - PowerPoint (`.pptx`): `python-pptx`
  - Excel (`.xlsx`): `openpyxl`
  - PDF / Reports: `WeasyPrint` / Markdown-to-PDF

---

## 6. Execution Sandbox & Air-Gap Deployment
- **Code Execution Sandbox:** Ephemeral **Docker** containers via Python `docker` SDK with `--network=none`, read-only base mounts, and strict CPU/RAM/timeout limits
- **Reverse Proxy & TLS:** **Nginx** (`deploy/nginx/`)
- **Container Orchestration:** **Docker Compose** (`deploy/docker/`) with `internal: true` bridge networks (zero external egress)
- **Sovereignty Proof:** Live outbound egress monitor in `backend/app/core/` + `audit/` telemetry confirming `0 external calls`

---

## 7. Testing & Code Quality
- **Backend Testing:** `pytest`, `pytest-asyncio`, `httpx` (`testing/backend/`)
- **Frontend Testing:** `vitest` / `jest` + `playwright` E2E (`testing/frontend/`)
- **Linting & Formatting:** `ruff`, `black`, `isort` (Python); `eslint`, `prettier`, `tsc` (TypeScript)
