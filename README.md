# SovereignAI Workbench — Local Setup & Run Guide

SovereignAI Workbench is a local-first, air-gapped multi-agent enterprise AI workbench built with **FastAPI** (backend), **React + TypeScript + Vite + Tailwind CSS** (frontend), and **Ollama** (local model inference).

---

## Prerequisites

- **Python**: `3.11` or `3.12` (`>=3.11,<3.13`)
- **Node.js & npm**: Node.js 18+ (for the Vite/React frontend)
- **Ollama**: Installed and running locally at `http://127.0.0.1:11434`
- **Docker** *(optional)*: Required only if you use the isolated `--network=none` code execution sandbox (`/api/sandbox`)

---

## 1. Pull Local Models (Ollama)

The model registry ([models/registry/models.yaml](models/registry/models.yaml)) is tuned for a 24 GB Unified Memory Apple Silicon Mac (`OLLAMA_MAX_LOADED_MODELS=2`, ~16 GB memory budget). Pull the configured models:

```bash
ollama pull qwen3.5:4b          # Resident router, planner & multimodal fast path (3.3 GB)
ollama pull nomic-embed-text    # Resident local embeddings for hybrid RAG (0.3 GB)
ollama pull qwen3.5:9b          # On-demand reasoning & vision/diagram analysis (6.6 GB)
ollama pull qwen2.5-coder:7b    # On-demand tool-free coding specialist (4.7 GB)
```

*(OCR uses `paddleocr` locally via Python/PaddleOCR PP-OCRv4/v6 — no Ollama pull required.)*

Verify Ollama is running and models are available:

```bash
ollama list
```

---

## 2. Backend Setup & Run (FastAPI)

From the `backend/` directory:

```bash
cd backend

# Create and activate a virtual environment (if not already present)
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies (including dev tools: pytest, ruff)
pip install -e ".[dev]"
```

Start the FastAPI server on `http://127.0.0.1:8000`:

```bash
cd backend
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Verify the backend health endpoint:

```bash
curl http://127.0.0.1:8000/health
```

FastAPI interactive API docs are available at `http://127.0.0.1:8000/docs`.

### Optional Backend Environment Variables

Configured via `SOVEREIGN_*` environment variables (or `backend/.env`):

| Variable | Default | Description |
| --- | --- | --- |
| `SOVEREIGN_APP_NAME` | `SovereignAI Workbench` | Application display name |
| `SOVEREIGN_OLLAMA_BASE_URL` | `http://127.0.0.1:11434/v1` | Local Ollama OpenAI-compatible endpoint |
| `SOVEREIGN_MODELS_REGISTRY_PATH` | `models/registry/models.yaml` | Path to model registry YAML |
| `SOVEREIGN_MAX_AGENT_STEPS` | `6` | Max planner/agent reasoning steps (`1`–`50`) |
| `SOVEREIGN_AUDIT_LOG_PATH` | `logs/audit.jsonl` | Path to JSONL audit log |

---

## 3. Frontend Setup & Run (React + Vite)

In a second terminal, from the `frontend/` directory:

```bash
cd frontend

# Install dependencies (if not already installed)
npm install

# Start the Vite dev server on http://localhost:5173
npm run dev
```

Vite proxies `/api` and `/health` requests to `http://127.0.0.1:8000`. Open **`http://localhost:5173`** in your browser.

---

## 4. Running Tests & Builds

### Backend Unit Tests

```bash
cd backend
.venv/bin/pytest -m "not integration" -q
```

*(Omit `-m "not integration"` to also run integration tests against your running local Ollama instance.)*

### Frontend Type-Check, Build & Lint

```bash
cd frontend
npm run build
npm run lint
```
