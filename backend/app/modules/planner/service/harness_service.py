"""Agentic planning harness combining PydanticAI and a deterministic StateLoop."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.core.config import get_settings
from app.core.egress_monitor import get_egress_monitor
from app.core.logging import get_logger
from app.modules.audit.service.audit_service import get_audit_service
from app.modules.documents.schemas.document_schema import (
    DocumentSection,
    GenerateDocumentRequest,
)
from app.modules.documents.service.document_service import get_document_service
from app.modules.planner.schemas.planner_schema import (
    PlanStep,
    StepEvent,
    TaskRequest,
    TaskResult,
)
from app.modules.rag.schemas.rag_schema import SearchRequest
from app.modules.rag.service.rag_service import get_rag_service
from app.modules.router.schemas.router_schema import RouteDecision, RouteRequest, TaskType
from app.modules.router.service.router_service import get_router_service
from app.modules.sandbox.schemas.sandbox_schema import SandboxExecRequest
from app.modules.sandbox.service.sandbox_service import get_sandbox_service
from app.modules.vision_ocr.service.embed_service import get_embedding_service
from app.modules.vision_ocr.service.ocr_service import get_ocr_service
from app.modules.vision_ocr.service.vision_service import get_vision_service

try:
    from pydantic_ai import Agent
except ImportError:  # pragma: no cover - optional in minimal test environments
    Agent = None  # type: ignore[assignment,misc]

try:
    from pydantic_ai.models.openai import OpenAIChatModel as _OpenAIModel
except ImportError:
    try:
        from pydantic_ai.models.openai import OpenAIModel as _OpenAIModel  # type: ignore[no-redef]
    except ImportError:  # pragma: no cover
        _OpenAIModel = None  # type: ignore[assignment,misc]

try:
    from pydantic_ai.providers.openai import OpenAIProvider as _OpenAIProvider
except ImportError:  # pragma: no cover
    _OpenAIProvider = None  # type: ignore[assignment,misc]

_logger = get_logger(__name__)

_SYSTEM_PROMPT = (
    "You are SovereignAI Workbench, an air-gapped enterprise AI assistant. "
    "Execute the requested step concisely, accurately, and using only local tools and models.\n\n"
    "You have the following active local tools—use them whenever relevant:\n"
    "- rag_search_tool: Search the internal Knowledge Base, SOPs, and engineering manuals.\n"
    "- sandbox_exec_tool: Run and verify Python or bash code in the isolated "
    "--network=none sandbox.\n"
    "- ocr_extract_tool: Extract text from scanned documents, PDFs, or images.\n"
    "- vision_analyze_tool: Analyze diagrams, P&IDs, schematics, or photos.\n"
    "- generate_document_tool: Create downloadable .docx, .pptx, .xlsx, .md, or .json deliverables."
)


async def ocr_extract_tool(file_path: str) -> str:
    """Extract text from a local image or scanned document using PaddleOCR."""
    ocr_response = await asyncio.to_thread(get_ocr_service().extract_from_path, file_path)
    return ocr_response.text or "(no text detected)"


async def embed_text_tool(
    texts: list[str],
    model: str = "nomic-embed-text",
) -> dict[str, Any]:
    """Generate local vector embeddings via Ollama."""
    embed_response = await get_embedding_service().embed(texts, model=model)
    return {
        "model": embed_response.model,
        "dimensions": embed_response.dimensions,
        "count": len(embed_response.embeddings),
    }


async def vision_analyze_tool(
    file_path: str,
    prompt: str = "Analyze this engineering image, scan, or diagram.",
) -> str:
    """Analyze a local image or diagram using Qwen2.5-VL."""
    path = Path(file_path)
    data = await asyncio.to_thread(path.read_bytes)
    response = await get_vision_service().analyze_image(
        image_bytes=data,
        prompt=prompt,
        filename=path.name,
    )
    return response.analysis


async def rag_search_tool(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    """Search the local hybrid RAG knowledge base (FAISS + BM25)."""
    response = await get_rag_service().search(SearchRequest(query=query, top_k=top_k))
    return [hit.model_dump() for hit in response.hits]


async def sandbox_exec_tool(
    code: str,
    language: str = "python",
    timeout_seconds: int = 15,
) -> dict[str, Any]:
    """Execute Python or bash code in an isolated Docker --network=none sandbox."""
    lang = "bash" if language == "bash" else "python"
    result = await asyncio.to_thread(
        get_sandbox_service().execute,
        SandboxExecRequest(code=code, language=lang, timeout_seconds=timeout_seconds),
    )
    return result.model_dump()


async def generate_document_tool(
    title: str,
    format: str,
    sections: list[dict[str, Any]],
    filename: str | None = None,
) -> dict[str, Any]:
    """Generate a local enterprise deliverable (docx, pptx, xlsx, md, json)."""
    parsed_sections = [DocumentSection.model_validate(sec) for sec in sections]
    req = GenerateDocumentRequest(
        title=title,
        format=format,  # type: ignore[arg-type]
        sections=parsed_sections,
        filename=filename,
    )
    result = await asyncio.to_thread(get_document_service().generate, req)
    return result.model_dump()


def _build_openai_model(model_id: str, base_url: str) -> Any:
    """Construct a PydanticAI OpenAI-compatible model targeting local Ollama."""
    if _OpenAIModel is None:
        raise RuntimeError("pydantic-ai OpenAI model integration is not installed")

    if _OpenAIProvider is not None:
        provider = _OpenAIProvider(base_url=base_url, api_key="ollama")
        return _OpenAIModel(model_id, provider=provider)

    # Compatibility fallback for older pydantic-ai versions without OpenAIProvider.
    return _OpenAIModel(model_id, base_url=base_url, api_key="ollama")  # type: ignore[call-arg]


def _summarize(text: str, max_len: int = 240) -> str:
    """Return a single-line truncated summary for step reporting."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max_len - 3]}..."


@dataclass
class _LoopContext:
    """Mutable state carried across StateLoop iterations."""

    task_id: str
    request: TaskRequest
    effective_max_steps: int
    steps: list[PlanStep] = field(default_factory=list)
    models_used: list[str] = field(default_factory=list)
    extracted_text: str | None = None
    last_output: str = ""
    status: str = "completed"


class StateLoop:
    """Deterministic Plan -> Route -> Execute -> Verify -> Iterate orchestration loop."""

    def __init__(self, harness: WorkbenchHarness) -> None:
        """Bind the state loop to its parent :class:`WorkbenchHarness`."""
        self._harness = harness

    def plan_step(
        self, step_number: int, ctx: _LoopContext
    ) -> tuple[str, str, TaskType | None, bool]:
        """Plan the next action, prompt, optional task hint, and image flag."""
        if step_number == 1 and ctx.request.file_path and ctx.extracted_text is None:
            return (
                "ocr_extract",
                f"Extract text from file '{ctx.request.file_path}' for task: {ctx.request.prompt}",
                "ocr",
                True,
            )

        history_block = ""
        if ctx.request.history:
            recent = ctx.request.history[-6:]
            formatted = "\n".join(f"{msg.role.capitalize()}: {msg.content}" for msg in recent)
            history_block = f"Recent conversation:\n{formatted}\n\n"

        if ctx.extracted_text is not None:
            prompt = (
                f"{history_block}"
                f"User request: {ctx.request.prompt}\n\n"
                f"Extracted document text:\n{ctx.extracted_text}"
            )
            return ("synthesize_with_context", prompt, None, False)

        prompt = f"{history_block}{ctx.request.prompt}" if history_block else ctx.request.prompt
        return ("execute_task", prompt, None, False)

    def route_step(
        self,
        step_number: int,
        action: str,
        prompt: str,
        task_hint: TaskType | None,
        has_image: bool,
        ctx: _LoopContext,
    ) -> RouteDecision:
        """Select the optimal local model, assert local egress, and record audit telemetry."""
        settings = get_settings()
        egress_monitor = get_egress_monitor()
        egress_monitor.assert_local_url(settings.ollama_base_url)

        decision = get_router_service().select_model(
            RouteRequest(prompt=prompt, task_hint=task_hint, has_image=has_image)
        )
        get_audit_service().record_event(
            action="route_step",
            module="planner",
            actor="workbench_harness",
            status="success",
            details={
                "task_id": ctx.task_id,
                "step_number": step_number,
                "action": action,
                "task_type": decision.task_type,
                "model_id": decision.model_id,
                "rationale": decision.rationale,
            },
        )
        return decision

    async def execute_step(
        self,
        action: str,
        prompt: str,
        decision: RouteDecision,
        ctx: _LoopContext,
    ) -> str:
        """Execute a routed step via local OCR, embeddings, or PydanticAI agent."""
        if decision.task_type == "ocr" and ctx.request.file_path:
            text = await ocr_extract_tool(ctx.request.file_path)
            ctx.extracted_text = text
            return text

        if decision.task_type == "vision" and ctx.request.file_path:
            return await vision_analyze_tool(ctx.request.file_path, prompt)

        if decision.task_type == "embeddings":
            result = await embed_text_tool([prompt], model=decision.model_id)
            return (
                f"Generated {result['count']} embedding(s) "
                f"with {result['model']} (dim={result['dimensions']})."
            )

        return await self._harness.run_agent_prompt(model_id=decision.model_id, prompt=prompt)

    def verify_step(
        self,
        step_number: int,
        action: str,
        output: str,
        ctx: _LoopContext,
    ) -> bool:
        """Verify whether the step output completes the user request."""
        if not output.strip():
            return False

        # After OCR extraction, iterate once more to synthesize the user's prompt if steps remain.
        if action == "ocr_extract" and step_number < ctx.effective_max_steps:
            return False

        return True

    async def run(self, req: TaskRequest) -> AsyncIterator[StepEvent]:
        """Execute the full StateLoop, yielding structured :class:`StepEvent` items."""
        settings = get_settings()
        effective_max_steps = min(req.max_steps, settings.max_agent_steps)
        ctx = _LoopContext(
            task_id=uuid4().hex,
            request=req,
            effective_max_steps=effective_max_steps,
        )

        yield StepEvent(
            event="task_started",
            data={
                "task_id": ctx.task_id,
                "max_steps": effective_max_steps,
                "has_file": req.file_path is not None,
            },
        )

        for step_number in range(1, effective_max_steps + 1):
            action, step_prompt, task_hint, has_image = self.plan_step(step_number, ctx)
            yield StepEvent(
                event="step_planned",
                data={
                    "task_id": ctx.task_id,
                    "step_number": step_number,
                    "action": action,
                },
            )

            decision = self.route_step(
                step_number=step_number,
                action=action,
                prompt=step_prompt,
                task_hint=task_hint,
                has_image=has_image,
                ctx=ctx,
            )
            if decision.model_id not in ctx.models_used:
                ctx.models_used.append(decision.model_id)

            yield StepEvent(
                event="step_routed",
                data={
                    "task_id": ctx.task_id,
                    "step_number": step_number,
                    "task_type": decision.task_type,
                    "model_id": decision.model_id,
                    "rationale": decision.rationale,
                },
            )

            step_status = "completed"
            try:
                output = await self.execute_step(action, step_prompt, decision, ctx)
                ctx.last_output = output
            except ValueError:
                # Propagate egress/validation errors immediately without masking them.
                raise
            except Exception as exc:
                step_status = "failed"
                ctx.status = "failed"
                output = f"Step execution error: {exc}"
                ctx.last_output = output
                _logger.warning(f"Step {step_number} failed for task {ctx.task_id}: {exc}")

            plan_step = PlanStep(
                step_number=step_number,
                action=action,
                task_type=decision.task_type,
                model_id=decision.model_id,
                status=step_status,
                output_summary=_summarize(output),
            )
            ctx.steps.append(plan_step)

            yield StepEvent(
                event="step_executed",
                data={
                    "task_id": ctx.task_id,
                    "step": plan_step.model_dump(),
                },
            )

            if step_status == "failed":
                get_audit_service().record_event(
                    action="execute_step",
                    module="planner",
                    actor="workbench_harness",
                    status="error",
                    details={"task_id": ctx.task_id, "step_number": step_number, "error": output},
                )
                break

            verified = self.verify_step(step_number, action, output, ctx)
            get_audit_service().record_event(
                action="verify_step",
                module="planner",
                actor="workbench_harness",
                status="success",
                details={
                    "task_id": ctx.task_id,
                    "step_number": step_number,
                    "verified": verified,
                },
            )
            yield StepEvent(
                event="step_verified",
                data={
                    "task_id": ctx.task_id,
                    "step_number": step_number,
                    "verified": verified,
                },
            )

            if verified:
                break

        egress_stats = get_egress_monitor().get_stats()
        result = TaskResult(
            task_id=ctx.task_id,
            status=ctx.status,
            final_output=ctx.last_output,
            steps=ctx.steps,
            models_used=ctx.models_used,
            external_calls=int(egress_stats["external_calls"]),
        )
        yield StepEvent(event="task_completed", data=result.model_dump())


class WorkbenchHarness:
    """Multi-agent orchestration harness using PydanticAI and :class:`StateLoop`."""

    def __init__(self) -> None:
        """Initialize agent cache and StateLoop."""
        self._agents: dict[str, Any] = {}
        self._state_loop = StateLoop(self)

    def build_agent(self, model_id: str) -> Any:
        """Build or return a cached PydanticAI Agent bound to local Ollama."""
        if model_id in self._agents:
            return self._agents[model_id]

        if Agent is None:
            raise RuntimeError("pydantic-ai is not installed")

        settings = get_settings()
        get_egress_monitor().assert_local_url(settings.ollama_base_url)

        model = _build_openai_model(model_id=model_id, base_url=settings.ollama_base_url)
        agent: Any = Agent(model=model, system_prompt=_SYSTEM_PROMPT)

        if hasattr(agent, "tool_plain"):
            agent.tool_plain(ocr_extract_tool)
            agent.tool_plain(embed_text_tool)
            agent.tool_plain(vision_analyze_tool)
            agent.tool_plain(rag_search_tool)
            agent.tool_plain(sandbox_exec_tool)
            agent.tool_plain(generate_document_tool)

        self._agents[model_id] = agent
        return agent

    async def run_agent_prompt(self, model_id: str, prompt: str) -> str:
        """Execute a prompt against the local PydanticAI agent."""
        settings = get_settings()
        egress_monitor = get_egress_monitor()
        egress_monitor.assert_local_url(settings.ollama_base_url)
        egress_monitor.record_local_call(settings.ollama_base_url)

        agent = self.build_agent(model_id)
        result = await agent.run(prompt)
        output = getattr(result, "output", None)
        if output is None:
            output = getattr(result, "data", "")
        return str(output)

    async def stream_task(self, req: TaskRequest) -> AsyncIterator[StepEvent]:
        """Stream :class:`StepEvent` updates as the StateLoop executes *req*."""
        async for event in self._state_loop.run(req):
            yield event

    async def run_task(self, req: TaskRequest) -> TaskResult:
        """Run *req* to completion through the StateLoop and return :class:`TaskResult`."""
        final_payload: dict[str, Any] | None = None
        async for event in self.stream_task(req):
            if event.event == "task_completed":
                final_payload = event.data

        if final_payload is None:  # pragma: no cover - defensive guard
            raise RuntimeError("StateLoop exited without emitting task_completed")
        return TaskResult.model_validate(final_payload)


@lru_cache(maxsize=1)
def get_workbench_harness() -> WorkbenchHarness:
    """Return the singleton :class:`WorkbenchHarness` instance."""
    return WorkbenchHarness()
