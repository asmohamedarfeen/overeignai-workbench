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

## 2. Three-Pass Reasoning Before Execution

Never jump straight into editing files or running commands. Before executing any implementation or architectural change, **think through the decision three times**, logically reasoning in each pass:

1. **Pass 1 — Problem & Constraints:** Clarify the exact objective, affected modules, API contracts, and system constraints (air-gap sovereignty, 24 GB unified memory budget, PRD alignment).
2. **Pass 2 — Alternatives & Edge Cases:** Compare at least two viable approaches, checking for hidden bugs, coupling, performance bottlenecks, or regressions in existing code.
3. **Pass 3 — Optimal Solution Selection:** Verify which approach is the cleanest, simplest, and most optimal long-term solution for this project.

**Convergence Rule:** If after three passes you still cannot determine the optimal solution, **keep iterating your reasoning** until you find it. Do not execute a guess or a suboptimal workaround.

---

## 3. Local Model Selection (24 GB Unified Memory Mac)

Whenever selecting, configuring, routing to, or recommending a local open-weight model for any task (planning, coding, vision, OCR, summarization, or embeddings):

- **Target Hardware:** Apple Silicon Mac with **24 GB Unified Memory**.
- **Memory Headroom:** Leave sufficient memory for macOS, FastAPI, React dev/build, Docker sandbox, and vector/OCR services. Keep active AI model footprints comfortably within **~14–18 GB total** so the machine runs smoothly without swap thrashing or OOM crashes.
- **Quantization & Sizing:** Always choose **quantized, memory-optimal models** (e.g., `Q4_K_M`, `Q4_0`, or 4-bit GGUF/MLX variants in the **3B–14B** parameter range depending on task).
  - *Example healthy fit:* `Qwen2.5-Coder-7B-Instruct-Q4_K_M` (~4.7 GB) or `Qwen3-8B/14B-Q4_K_M` (~5–9 GB), `Qwen2.5-VL-7B-Q4_K_M` (~5–6 GB), plus lightweight `BGE-M3` / `PaddleOCR`.
  - *Avoid:* Unquantized FP16 models >= 14B, or 32B/70B+ models that exceed 24 GB unified memory or starve the OS.
- **Sequential Loading:** When multiple specialized models are needed (e.g., Vision + Coder + Planner), configure the inference runtime to load/unload or keep only models that fit safely together in memory.

---

## 4. Regression Verification & Git Commit Discipline

Every completed coding task must end with both **verification** and a **Git commit**:

1. **Zero-Regression Check:** Before finishing, run the relevant test suite, type checks, linters, and build/sanity checks to verify that your changes work and **did not introduce any bugs into existing code**. Never claim tests pass without actually running them after your final edit.
2. **Repository Commit:** After verification passes, stage and commit your changes to the repository using Conventional Commits format:
   - `feat(scope): ...`
   - `fix(scope): ...`
   - `refactor(scope): ...`
   - `docs(scope): ...`
   - `test(scope): ...`
   *(Note: If the workspace is not yet initialized as a Git repository, notify the user before initializing or committing.)*

---

## 5. Radical Honesty & Directness (No Sycophancy)

When discussing ideas, architecture, feasibility, model choices, or code with the user:

- **Be 100% honest and direct.** Do not sugarcoat, hedge, or polish a "no" into a polite "yes, maybe" or "that could work."
- **If the answer is "no," say "No" clearly** and explain the technical reason factually.
- **Hold firm on "no."** Do not cave or flip to "yes" just to agree with the user; if the facts haven't changed, restate the "no" clearly and stand by it.
