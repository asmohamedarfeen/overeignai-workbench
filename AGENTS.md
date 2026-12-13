# AGENTS.md — SovereignAI Workbench Project Rules

This file defines the mandatory operating rules for **all AI agents** working in this repository. Every agent must read and follow these rules on every task.

---

## 1. Mandatory Tech Stack

Always build within the project's established stack so components remain consistent, maintainable, and interoperable:

- **Backend:** Python with **FastAPI** (Pydantic, SQLAlchemy, Alembic).
- **Frontend:** **React** (TypeScript, Vite, Tailwind CSS).
- **Database & Retrieval:** PostgreSQL (metadata, RBAC, audit logs) + local vector/hybrid search (FAISS/Qdrant + BM25).
- **Execution Sandbox & Deployment:** Docker + Nginx (air-gapped, zero external egress).

Do not introduce alternative backend frameworks (e.g., Flask, Django, Node/Express) or frontend frameworks (e.g., Vue, Angular, Svelte).

---

## 2. Mandatory Project & Code Structure (Option A — Feature-Modular)

All code, configs, models, deployment files, tests, and documentation must be placed strictly in their designated folders. Do not dump new files into the repository root (only `AGENTS.md`, `README.md`, and `.gitignore` belong at root).

```text
sovereignai-workbench/
├── AGENTS.md
├── README.md
├── .gitignore
├── frontend/                  # React + TypeScript + Vite + Tailwind CSS
│   └── src/
│       ├── components/        # Reusable UI components
│       ├── pages/             # Route-level views
│       ├── layouts/           # App shell & navigation layouts
│       ├── hooks/             # Custom React hooks
│       ├── services/          # All backend API calls (never in UI components)
│       ├── store/             # Client state management
│       ├── routes/            # Router definitions
│       └── utils/             # Pure frontend helpers
├── backend/                   # FastAPI (Python)
│   ├── app/
│   │   ├── main.py            # FastAPI entrypoint
│   │   ├── core/              # Config, DB session, JWT/RBAC, egress monitor
│   │   └── modules/           # Isolated feature modules
│   │       ├── auth/          # Each module: api/, service/, repository/, models/, schemas/
│   │       ├── planner/       # AI Planning Manager
│   │       ├── router/        # Intelligent Model Router
│   │       ├── rag/           # Local Hybrid RAG (FAISS + BM25)
│   │       ├── vision_ocr/    # PaddleOCR + Qwen2.5-VL
│   │       ├── sandbox/       # Docker --network=none runner
│   │       ├── documents/     # DOCX, PPTX, XLSX, PDF generators
│   │       └── audit/         # Audit logs & sovereignty telemetry
│   └── pyproject.toml
├── db/                        # Database persistence & migrations
│   ├── migrations/            # Alembic migrations (every schema change requires one)
│   ├── schema/                # Reference schemas
│   └── seed/                  # Initial seed data
├── models/                    # Local AI model configs & offline bundles
│   ├── registry/              # Declarative models.yaml (router capability & RAM config)
│   ├── modelfiles/            # Ollama Modelfiles for air-gapped import
│   └── weights/               # Local .gguf / OCR weights (gitignored)
├── deploy/                    # Air-gapped deployment configs
│   ├── docker/                # Dockerfiles (backend, frontend, sandbox) & compose
│   ├── nginx/                 # Internal reverse proxy & TLS
│   └── scripts/               # Offline bundle & install scripts
├── docs/                      # PRD, problem statement, model architecture & API docs
└── testing/                   # Cross-stack test suites (unit, integration, e2e)
    ├── backend/
    └── frontend/
```

### Module & Layer Boundaries
- **Backend Modules (`backend/app/modules/<feature>/`):** Every feature module must separate `api/` (endpoints & validation only), `service/` (business logic & AI workflows), `repository/` (DB queries & transactions), `models/` (SQLAlchemy ORM), and `schemas/` (Pydantic). Never put business logic inside `api/`.
- **Frontend (`frontend/src/`):** Keep business logic and API calls out of UI components; all HTTP/WebSocket calls belong in `services/`, and never hardcode API URLs.
- **Models (`models/`):** Never commit `.gguf`, `.bin`, or `.safetensors` weights to Git; track only `registry/` configs and `modelfiles/`.

---

## 3. Three-Pass Reasoning Before Execution

Never jump straight into editing files or running commands. Before executing any implementation or architectural change, **think through the decision three times**, logically reasoning in each pass:

1. **Pass 1 — Problem & Constraints:** Clarify the exact objective, affected modules, API contracts, and system constraints (air-gap sovereignty, 24 GB unified memory budget, PRD alignment).
2. **Pass 2 — Alternatives & Edge Cases:** Compare at least two viable approaches, checking for hidden bugs, coupling, performance bottlenecks, or regressions in existing code.
3. **Pass 3 — Optimal Solution Selection:** Verify which approach is the cleanest, simplest, and most optimal long-term solution for this project.

**Convergence Rule:** If after three passes you still cannot determine the optimal solution, **keep iterating your reasoning** until you find it. Do not execute a guess or a suboptimal workaround.

---

## 4. Local Model Selection (24 GB Unified Memory Mac)

Whenever selecting, configuring, routing to, or recommending a local open-weight model for any task (planning, coding, vision, OCR, summarization, or embeddings):

- **Target Hardware:** Apple Silicon Mac with **24 GB Unified Memory**.
- **Memory Headroom:** Leave sufficient memory for macOS, FastAPI, React dev/build, Docker sandbox, and vector/OCR services. Keep active AI model footprints comfortably within **~14–16 GB total** so the machine runs smoothly without swap thrashing or OOM crashes.
- **Quantization & Sizing:** Always choose **quantized, memory-optimal models** (e.g., `Q4_K_M`, `Q4_0`, or 4-bit GGUF/MLX variants in the **3B–14B** parameter range depending on task).
  - *Default Hybrid Architecture:* Keep lightweight routing/retrieval (`Qwen3-4B`, `nomic-embed-text`, `PaddleOCR`) resident and load `7B–14B` specialists (`Qwen3-8B`/`14B`, `Qwen2.5-Coder-7B`, `Qwen2.5-VL-7B`) on demand via Ollama (`OLLAMA_MAX_LOADED_MODELS=2`).
  - *Avoid:* Unquantized FP16 models >= 14B, or 32B/70B+ models that exceed 24 GB unified memory or starve the OS.

---

## 5. Regression Verification & Git Commit Discipline

Every completed coding task must end with both **verification** and a **Git commit**:

1. **Zero-Regression Check:** Before finishing, run the relevant test suite, type checks, linters, and build/sanity checks to verify that your changes work and **did not introduce any bugs into existing code**. Never claim tests pass without actually running them after your final edit.
2. **Repository Commit:** After verification passes, stage and commit your changes to the repository using Conventional Commits format:
   - `feat(scope): ...`
   - `fix(scope): ...`
   - `refactor(scope): ...`
   - `docs(scope): ...`
   - `test(scope): ...`

---

## 6. Radical Honesty & Directness (No Sycophancy)

When discussing ideas, architecture, feasibility, model choices, or code with the user:

- **Be 100% honest and direct.** Do not sugarcoat, hedge, or polish a "no" into a polite "yes, maybe" or "that could work."
- **If the answer is "no," say "No" clearly** and explain the technical reason factually.
- **Hold firm on "no."** Do not cave or flip to "yes" just to agree with the user; if the facts haven't changed, restate the "no" clearly and stand by it.

---

## 7. Maximize Parallel Subagents

Whenever a task involves multiple independent workstreams (e.g., scaffolding or implementing separate `backend/app/modules/<feature>/` modules, frontend views/services, database migrations, deployment configs, research, or test suites):

- **Use the maximum number of subagents in parallel** instead of executing independent tasks sequentially in a single context.
- **Assign disjoint file/module ownership** to each subagent (leveraging Option A's isolated module structure) so parallel agents never conflict or overwrite each other's files.
- **Synthesize and verify:** Once all subagents complete, the parent agent must integrate their outputs, run the full zero-regression verification, and create the Git commit.
