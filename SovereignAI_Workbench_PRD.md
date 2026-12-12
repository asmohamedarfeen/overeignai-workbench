# SovereignAI Workbench — Product Requirements Document (PRD)

## 1. Executive Summary

**SovereignAI Workbench** is a self-hosted, air-gapped, on-premise Agentic AI platform built for confidential industrial, PSU, defence, and government environments. Powered by open-weight multimodal LLMs running entirely on local GPU infrastructure, it enables knowledge workers and engineers to execute multi-step reasoning, document understanding (OCR + vision), coding, engineering calculations, local RAG retrieval, and deliverable generation (Word, PowerPoint, Excel, PDF) with **zero external network egress**.

Unlike single-model chat wrappers, SovereignAI Workbench acts as an autonomous local workbench—automatically routing each task to the optimal open-weight model, executing tools and code inside isolated sandboxes, grounding outputs in internal SOPs and manuals, and providing live, verifiable proof that no data ever leaves the premises.

---

## 2. Vision

Build a trustworthy, auditable "enterprise AI employee" that operates 100% inside an organization's perimeter—matching the agentic productivity of modern cloud coding and knowledge assistants while guaranteeing complete data sovereignty.

---

## 3. Problem Statement

Organizations such as refineries (e.g., MRPL), PSUs, defence-linked manufacturing units, and government offices generate high volumes of routine yet sensitive knowledge work:
- Approval notes and board presentations
- Engineering calculations and internal automation scripts
- Review of scanned inspection reports, handwritten notes, and Piping & Instrument Diagrams (P&IDs)
- Vendor evaluations, financials, and internal correspondence

Because this data is strictly confidential, company policy prohibits sending it to cloud AI services (e.g., Claude, Codex, ChatGPT). Employees are forced to either perform this work manually—losing major productivity gains—or quietly paste sensitive material into public tools, creating severe data-leakage risks. While open-weight reasoning, coding, and vision models are now capable enough to power a real assistant, no turnkey, deployable, multi-model agentic workbench exists today for air-gapped industrial hardware.

---

## 4. Objectives

- **100% Air-Gapped Sovereignty:** Operate completely offline with zero external API calls, verifiable via live network egress monitoring and audit logs.
- **Pluggable Multi-Model Orchestration:** Run multiple open-weight models concurrently and add new models via configuration without redesigning the system.
- **Explainable Intelligent Routing:** Automatically select the best local model per task type (e.g., coding vs. document summarization vs. vision/OCR) and display the routing rationale.
- **True Agentic Execution:** Plan, decompose, call local tools, execute code in a sandbox, iterate on errors, and verify outputs before finishing.
- **Multimodal & Technical Document Intelligence:** Process scanned PDFs, handwritten notes, inspection photos, and engineering drawings (P&IDs) using on-device OCR and vision models.
- **Grounded Local Knowledge Base (RAG):** Retrieve and cite internal SOPs, manuals, and past correspondence using hybrid search (semantic + exact keyword/tag matching).
- **Real Enterprise Deliverables:** Produce formatted `.docx`, `.pptx`, `.xlsx`, `.pdf`, `.csv`, and verified code/calculation reports—not just chat text.
- **Hardware-Tiered Deployability:** Run smoothly on a single workstation/server with a mid-range GPU for demos, while scaling seamlessly to 70B–120B+ enterprise GPU servers.

---

## 5. Target Users & Personas

| Persona | Primary Workflows |
| :--- | :--- |
| **Process / Plant Engineers** | Reviewing P&IDs, running step-by-step engineering calculations, checking equipment tag history against SOPs. |
| **Plant Operators & Maintenance** | Extracting findings from scanned inspection reports and handwritten logs; summarizing shift handover notes. |
| **QA & Compliance Officers** | Auditing procedures against internal manuals, generating compliance checklists and formal approval notes. |
| **Internal Software / Automation Engineers** | Writing, debugging, and sandbox-testing scripts for internal tools and data pipelines. |
| **Project Managers & Leadership** | Generating board presentations (`.pptx`), vendor comparison spreadsheets (`.xlsx`), and executive summaries. |

---

## 6. Core Features & Functional Requirements

### 6.1 AI Planning Manager (Agentic Loop)
- **Plan -> Execute -> Observe -> Verify -> Iterate:** Decomposes complex requests into a visible, multi-step execution plan rather than answering in a single pass.
- **Iterative Self-Correction:** Inspects tool outputs and sandbox errors (e.g., failing Python script or missing file data) and retries/refines within a configurable step limit.
- **Tool Calling:** Natively invokes local file read/write, local RAG search, OCR/vision pipelines, spreadsheet processors, deterministic calculation runners, and sandboxed code execution.
- **Execution Trace:** Streams live step-by-step progress, tool invocations, and intermediate artifacts to the dashboard.

### 6.2 Intelligent Model Router & Pluggable Model Registry
- **Task-Aware Auto-Selection:** Classifies incoming tasks or sub-steps (e.g., `coding`, `reasoning/planning`, `document_summary`, `vision_ocr`, `quick_qa`) and routes to the most suitable local model.
- **Routing Criteria:** Evaluates task type, required context length, multimodal capability, available GPU VRAM, and latency/quality targets.
- **Explainable Routing:** Surfaces *which* model was chosen and *why* in the UI and audit logs (e.g., *"Routed to Qwen2.5-Coder 7B: detected Python script generation & unit verification task"*).
- **Zero-Redesign Model Onboarding:** Models are registered declaratively (via YAML/JSON registry or admin UI) against a unified local inference adapter (OpenAI-compatible Ollama / vLLM / llama.cpp endpoints) with capability tags, context limits, and VRAM requirements.

### 6.3 Local Knowledge Base (Hybrid RAG)
- **Multi-Format Ingestion:** Indexes internal SOPs, engineering manuals, inspection reports, PDFs, DOCX, XLSX/CSV, and past correspondence.
- **Hybrid Retrieval + Reranking:** Combines dense vector embeddings with lexical/BM25 matching so exact industrial identifiers (e.g., valve tags like `PV-104B`, SOP codes, part numbers) are retrieved accurately, followed by local cross-encoder reranking.
- **Verifiable Citations:** Every grounded claim links back to the exact source document, section, and page number.

### 6.4 On-Device OCR & Vision Intelligence
- **OCR Pipeline:** Extracts structured text, tables, and handwritten notes from scanned PDFs, forms, and images.
- **Technical Vision Analysis:** Analyzes inspection photographs, charts, schematics, and engineering drawings (such as P&IDs) to identify components, annotations, anomalies, and layout details.

### 6.5 Coding Assistant & Deterministic Engineering Calculations
- **Code Generation & Debugging:** Generates, explains, refactors, and tests code for internal tools locally.
- **Step-by-Step Calculations:** Offloads numerical and engineering formulas to Python execution in the sandbox, returning verified numerical results alongside full step-by-step derivations and assumptions (preventing LLM arithmetic hallucinations).

### 6.6 Isolated Execution Sandbox
- **Containerized Execution:** Runs generated Python, shell, and spreadsheet-processing scripts inside ephemeral, resource-limited Docker containers.
- **Network-Disabled by Default:** Sandbox containers run with `--network=none` (zero network access), read-only base mounts, strict CPU/RAM/timeout caps, and scoped workspace directories.

### 6.7 Enterprise Deliverable Generator
- **Structured Outputs:** Produces ready-to-use files stored in the local workspace and downloadable from the UI:
  - **Word (`.docx`):** Formal approval notes, inspection summaries, SOP drafts with headings, tables, and citations.
  - **PowerPoint (`.pptx`):** Board and management presentations with structured slides and summaries.
  - **Excel (`.xlsx`) & CSV:** Tabular analyses, vendor comparisons, and calculation sheets with formulas.
  - **PDF / Markdown / JSON:** Portable reports and machine-readable exports.

### 6.8 Enterprise Dashboard & Live Sovereignty Monitor
- **Workbench View:** Unified chat + task workspace with file upload, live agent plan/step viewer, and artifact preview/download.
- **System Telemetry:** Displays active tasks, selected model + routing reason, GPU/VRAM/RAM utilization, and tool execution status.
- **Live Network Egress Monitor (Air-Gap Proof):** Real-time counter and log of outbound network attempts (proving `0 external calls` during inference, OCR, RAG, and sandbox execution), plus an exportable sovereignty verification report.

### 6.9 Audit Logging & Access Control
- **Immutable Audit Trail:** Records user ID, timestamp, prompt/task ID, selected model(s), routing reason, tools invoked, files accessed/generated, execution duration, and network egress status.
- **Role-Based Access Control (RBAC):** Restricts access to sensitive document collections, admin model configuration, and audit logs by user role.

---

## 7. Recommended Local AI & Application Stack

### 7.1 Hardware-Tiered Model Profiles
To support both venue demonstrations on mid-range hardware and full-scale enterprise deployments:

| Role / Capability | Demo / Mid-Range GPU Profile (8–24 GB VRAM) | Enterprise Server Profile (48–160+ GB VRAM) |
| :--- | :--- | :--- |
| **Planner & General Reasoning** | Qwen3 8B / 14B (`Q4_K_M`) | Qwen3 32B / 72B / 120B-class |
| **Coding & Calculations** | Qwen2.5-Coder 7B / 14B (`Q4_K_M`) | Qwen2.5-Coder 32B / Qwen3-Coder |
| **Vision & Diagram Analysis** | Qwen2.5-VL 7B | Qwen2.5-VL 32B / 72B |
| **Fast Summarization / Triage** | Qwen3 4B / Llama-3.2 3B | Qwen3 8B / 14B |
| **OCR Engine** | PaddleOCR (on-device) | PaddleOCR (GPU-accelerated) |
| **Embeddings & Reranker** | BGE-M3 + BGE-Reranker-v2-m3 | BGE-M3 + BGE-Reranker-Large |

### 7.2 Application & Infrastructure Stack

| Layer | Technology |
| :--- | :--- |
| **Inference Runtime** | Ollama / vLLM / llama.cpp (unified OpenAI-compatible local endpoints) |
| **Backend API** | Python (FastAPI, Pydantic, SQLAlchemy, Alembic) |
| **Agent Orchestration** | LangGraph / PydanticAI (with custom Model Router & Tool Engine) |
| **Frontend UI** | React + Vite + TypeScript + Tailwind CSS |
| **Relational DB** | PostgreSQL (users, RBAC, task history, model registry, audit logs) |
| **Vector & Lexical Search** | FAISS / Qdrant + BM25 hybrid index |
| **Execution Sandbox** | Ephemeral Docker containers (`--network=none`) |
| **Deployment & Proxy** | Docker Compose + Nginx (internal TLS) |

---

## 8. High-Level Architecture

```text
User (Browser - Internal LAN)
 │
 ▼
Nginx (Internal Reverse Proxy)
 │
 ▼
React + TypeScript Dashboard (Workbench | Artifacts | Telemetry | Sovereignty Monitor)
 │
 ▼
FastAPI Backend (Auth/RBAC | Audit Logger | Model Registry | File Manager)
 │
 ▼
AI Planning Manager (Plan -> Execute -> Observe -> Verify -> Iterate)
 ├── Intelligent Model Router ──► Local Inference Gateway (Ollama / vLLM)
 │                                 ├── Reasoning / Planner Model
 │                                 ├── Coding Model
 │                                 ├── Vision Model (Qwen2.5-VL)
 │                                 └── Fast Summary Model
 ├── Multimodal & OCR Engine  ──► PaddleOCR + PDF/Image Preprocessor
 ├── Local Hybrid RAG         ──► BGE-M3 + FAISS/BM25 + BGE-Reranker
 ├── Deliverable Generator    ──► python-docx / python-pptx / openpyxl / WeasyPrint
 ├── Secure Code Sandbox      ──► Ephemeral Docker (--network=none)
 └── Sovereignty Monitor      ──► Egress Watcher & Zero-External-Call Verifier
```

---

## 9. Security & Air-Gap Requirements

1. **Air-Gapped Deployment:** All model weights, Python/JS dependencies, OCR models, and embedding models must be pre-bundled for offline installation (zero internet required at runtime).
2. **Zero External Egress:** Internal Docker bridge networks configured with `internal: true`; sandbox containers run with `--network=none`; backend HTTP clients restricted to loopback/internal subnets.
3. **Verifiable Proof:** Live network monitor tracks outbound socket/DNS/HTTP attempts and displays a verifiable `0 External Calls` badge and downloadable log.
4. **Authentication & RBAC:** JWT-based local authentication, hashed credentials, and role-scoped access to knowledge base collections.
5. **Data Protection:** Encrypted local storage at rest for uploaded documents, vector indices, and generated deliverables; no secrets or PII written to plain-text logs.
6. **Input & File Sanitization:** Strict file-type, size, and path-traversal validation on all uploads and agent file operations.

---

## 10. Non-Functional Requirements

- **Model Swappability:** Adding a new open-weight model must require only updating the model registry config and pulling/mounting weights locally—no core orchestration code changes.
- **Resilience & Graceful Degradation:** If VRAM is constrained, the router/inference layer must support sequential model loading/unloading or fallback to a smaller registered model rather than crashing.
- **Reproducibility:** Single-command `docker compose up` offline deployment with deterministic environment configuration.
- **Observability:** Structured JSON logs for all API, routing, agent step, and sandbox events.

---

## 11. End-to-End Acceptance & Demo Scenarios

The system is considered complete and demonstrable when all five scenarios pass end-to-end offline:

1. **Multi-Model Auto-Selection:** Submit a coding prompt and a document summarization prompt; verify the router selects distinct specialized models and displays the routing decision and rationale in the UI.
2. **Agentic Report-to-Approval-Note Workflow:** Upload a scanned inspection report PDF -> OCR & vision extract key findings -> local RAG cross-checks internal SOPs -> agent drafts and exports a formatted Word (`.docx`) approval note with citations.
3. **Verified Sandbox Coding & Calculation Task:** Request an engineering calculation or internal data-processing script -> coding model writes the script -> sandbox executes and verifies it (iterating if an error occurs) -> user receives verified code, execution output, and step-by-step calculation breakdown.
4. **Multimodal / Engineering Drawing Understanding:** Upload an engineering drawing (e.g., sample P&ID), handwritten note, or inspection photo -> vision + OCR pipeline accurately extracts components, text, and observations.
5. **Sovereignty & Zero-Egress Proof:** Throughout all scenarios, the live Network Monitor and audit logs visibly confirm **0 outbound external network calls**.

---

## 12. Success Metrics

| Metric | Target |
| :--- | :--- |
| **External Network Egress** | `0` outbound calls (100% air-gapped execution) |
| **Model Routing Accuracy** | >= 95% correct task-to-model selection across benchmark prompts |
| **Routing Decision Latency** | < 500 ms |
| **OCR Accuracy (Clean & Scanned Docs)** | >= 95% character/field accuracy on standard industrial samples |
| **End-to-End Agentic Task Completion** | >= 90% completion on multi-step benchmark workflows |
| **Simple Q&A / Chat Response Time** | < 10 s on target hardware tier (model-dependent) |
| **Sandbox Containment** | 100% of code executions isolated with `--network=none` and resource caps |

---

## 13. Unique Selling Propositions (USP)

1. **Provably Sovereign:** Not just "offline by policy"—includes a live network egress monitor and audit trail proving zero external calls.
2. **True Multi-Step Agentic Workbench:** Plans, uses local tools, executes & verifies code in a sandbox, and delivers real `.docx`/`.pptx`/`.xlsx` files.
3. **Explainable Multi-Model Routing:** Automatically matches each sub-task to the best local model and explains why.
4. **Industrial Multimodal & Hybrid RAG:** Combines on-device OCR, vision for P&IDs/drawings, and hybrid tag-aware search over internal SOPs.
5. **Future-Proof Pluggable Architecture:** Swap in newer, stronger open-weight models via config as the ecosystem evolves.

---

## 14. Phased Delivery Roadmap

- **Phase 1 — Core Sovereign Foundation (MVP):** FastAPI backend, React/Vite workbench UI, local inference gateway + pluggable model registry, intelligent model router (2+ task types), Docker sandbox (`--network=none`), and live network egress monitor.
- **Phase 2 — Multimodal & Knowledge Grounding:** PaddleOCR + Vision model pipeline for scanned PDFs/drawings, hybrid RAG (BGE-M3 + FAISS/BM25 + reranker) with citations, and `.docx`/`.xlsx`/`.pptx` deliverable generators.
- **Phase 3 — Enterprise Hardening:** PostgreSQL RBAC, immutable audit log exports, GPU/VRAM telemetry dashboard, sequential model-swap memory management, and full offline air-gapped installer bundle.
