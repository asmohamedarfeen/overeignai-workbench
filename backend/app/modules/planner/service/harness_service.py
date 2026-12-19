"""Lightweight OpenCode-style agentic session harness using PydanticAI."""

from __future__ import annotations

import asyncio
import functools
import inspect
import json
import os
import time
from collections.abc import AsyncIterator, Callable
from contextvars import ContextVar, Token
from functools import lru_cache
from pathlib import Path
from typing import Any, cast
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
from app.modules.planner.repository.session_repository import (
    SessionRepository,
    compact_history_summary,
    get_session_repository,
)
from app.modules.planner.schemas.planner_schema import (
    ChatMessage,
    IntentKind,
    StepEvent,
    TaskRequest,
    TaskResult,
    ToolCallRecord,
)
from app.modules.planner.service.classifier import (
    classify_task,
    has_vision_context,
    is_image_path,
)
from app.modules.planner.service.prompt_builder import (
    AgentProfile,
    build_coder_system_prompt,
    build_system_prompt,
    resolve_agent_profile,
)
from app.modules.planner.service.workspace_tools import (
    edit_file_tool,
    list_directory_tool,
    read_file_tool,
    reset_active_session,
    reset_active_workspace,
    run_workspace_command_tool,
    search_files_tool,
    search_session_history_tool,
    set_active_session,
    set_active_workspace,
    write_file_tool,
)
from app.modules.rag.schemas.rag_schema import SearchRequest
from app.modules.rag.service.rag_service import get_rag_service
from app.modules.router.schemas.router_schema import RouteDecision, RouteRequest, TaskType
from app.modules.router.service.router_service import get_router_service, matches_keyword
from app.modules.sandbox.schemas.sandbox_schema import SandboxExecRequest
from app.modules.sandbox.service.sandbox_service import get_sandbox_service
from app.modules.vision_ocr.service.embed_service import get_embedding_service
from app.modules.vision_ocr.service.ocr_service import get_ocr_service, is_low_signal_ocr_text
from app.modules.vision_ocr.service.vision_service import get_vision_service

try:
    os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
    from pydantic_ai import Agent
    from pydantic_ai.capabilities import ProcessHistory as _ProcessHistory
    from pydantic_ai.exceptions import UsageLimitExceeded as _UsageLimitExceeded
    from pydantic_ai.messages import ModelRequest as _ModelRequest
    from pydantic_ai.messages import ToolReturnPart as _ToolReturnPart
    from pydantic_ai.usage import UsageLimits as _UsageLimits
except ImportError:  # pragma: no cover - optional in minimal test environments
    Agent = None  # type: ignore[assignment,misc]
    _ProcessHistory = None  # type: ignore[assignment,misc]
    _UsageLimitExceeded = None  # type: ignore[assignment,misc]
    _ModelRequest = None  # type: ignore[assignment,misc]
    _ToolReturnPart = None  # type: ignore[assignment,misc]
    _UsageLimits = None  # type: ignore[assignment,misc]

try:
    from pydantic_ai.models.openai import OpenAIChatModel as _OpenAIModel
    from pydantic_ai.models.openai import OpenAIChatModelSettings as _OpenAIChatModelSettings
except ImportError:
    _OpenAIChatModelSettings = None  # type: ignore[assignment,misc]
    try:
        from pydantic_ai.models.openai import OpenAIModel as _OpenAIModel  # type: ignore[no-redef]
    except ImportError:  # pragma: no cover
        _OpenAIModel = None  # type: ignore[assignment,misc]

try:
    from pydantic_ai.providers.ollama import OllamaProvider as _OllamaProvider
except ImportError:  # pragma: no cover
    _OllamaProvider = None  # type: ignore[assignment,misc]

try:
    from pydantic_ai.providers.openai import OpenAIProvider as _OpenAIProvider
except ImportError:  # pragma: no cover
    _OpenAIProvider = None  # type: ignore[assignment,misc]

_logger = get_logger(__name__)

_MAX_IDENTICAL_TOOL_CALLS = 3

_TOOL_PHASES: dict[str, str] = {
    "rag_search_tool": "research",
    "ocr_extract_tool": "research",
    "vision_analyze_tool": "research",
    "list_directory_tool": "research",
    "read_file_tool": "research",
    "search_files_tool": "research",
    "search_session_history_tool": "research",
    "embed_text_tool": "research",
    "delegate_coder_tool": "specialist",
    "write_file_tool": "build",
    "edit_file_tool": "build",
    "generate_document_tool": "build",
    "sandbox_exec_tool": "verify",
    "run_workspace_command_tool": "verify",
}

_active_delegation_ctx: ContextVar[dict[str, Any] | None] = ContextVar(
    "_active_delegation_ctx", default=None
)


_VISION_TOOL_FOLLOWUP_KEYWORDS: tuple[str, ...] = (
    "docx",
    ".docx",
    "pptx",
    ".pptx",
    "xlsx",
    ".xlsx",
    "pdf",
    ".pdf",
    "report",
    "deliverable",
    "spreadsheet",
    "presentation",
    "slide deck",
    "rag",
    "knowledge base",
    "sop",
    "search",
    "lookup",
    "workspace",
    "repo",
    "repository",
    "codebase",
    "folder",
    "directory",
    "write file",
    "edit file",
    "create file",
    "read file",
    "list files",
    "search files",
    "sandbox",
    "execute",
    "python",
    "typescript",
    "javascript",
    "sql",
    "script",
    "code",
    "implement",
    "refactor",
    "debug",
    "pytest",
    "unit test",
    "embed",
    "embedding",
    "vector",
    "generate document",
    "create document",
    "export",
)


def _vision_followup_needs_tools(user_prefix: str) -> bool:
    """Return True when the user's request alongside precomputed vision context needs tools."""
    if not user_prefix or not user_prefix.strip():
        return False
    return any(matches_keyword(user_prefix, kw) for kw in _VISION_TOOL_FOLLOWUP_KEYWORDS)


def _record_model_used(models_used: list[str], model_id: str) -> None:
    """Append *model_id* to *models_used* when not already the most recent entry."""
    if not models_used or models_used[-1] != model_id:
        models_used.append(model_id)


async def _emit_model_switch(
    ctx: dict[str, Any] | None,
    *,
    from_model: str,
    to_model: str,
    role: str,
    reason: str,
) -> None:
    """Record *to_model* in session ``models_used`` and emit a ``model_switched`` event."""
    if ctx is None:
        return
    models_used: list[str] = ctx["models_used"]
    event_queue: asyncio.Queue[StepEvent | None] = ctx["event_queue"]
    _record_model_used(models_used, to_model)
    await event_queue.put(
        StepEvent(
            event="model_switched",
            data={
                "task_id": ctx.get("task_id"),
                "session_id": ctx.get("session_id"),
                "from_model": from_model,
                "to_model": to_model,
                "role": role,
                "reason": reason,
            },
        )
    )


async def ocr_extract_tool(file_path: str) -> str:
    """Extract text from a local image or document using PaddleOCR, with vision fallback."""
    ctx = _active_delegation_ctx.get()
    if ctx is not None:
        _record_model_used(ctx["models_used"], "paddleocr")

    ocr_response = await asyncio.to_thread(get_ocr_service().extract_from_path, file_path)
    if not is_low_signal_ocr_text(ocr_response.text, ocr_response.blocks):
        return ocr_response.text

    if not is_image_path(file_path):
        return "(no text detected in document by PaddleOCR)"

    path = Path(file_path)
    minimal_text = ocr_response.text.strip()
    vision_model_id = get_router_service().get_preferred_model_id("vision")
    user_prompt = str(ctx.get("user_prompt") or "").strip() if ctx is not None else ""
    fallback_prompt = (
        user_prompt
        or "Describe and analyze what is shown in this image, "
        "including visible objects and any readable text."
    )
    await _emit_model_switch(
        ctx,
        from_model="paddleocr",
        to_model=vision_model_id,
        role="general_reasoning",
        reason=(
            "PaddleOCR returned empty or low-signal text; "
            f"falling back to local vision analysis ({vision_model_id})."
        ),
    )
    try:
        data = await asyncio.to_thread(path.read_bytes)
        vision_response = await get_vision_service().analyze_image(
            image_bytes=data,
            prompt=fallback_prompt,
            filename=path.name,
        )
    except Exception as exc:
        _logger.warning(
            "Vision fallback (%s) failed after low-signal OCR on %s: %s",
            vision_model_id,
            path.name,
            exc,
        )
        if ctx is not None:
            get_audit_service().record_event(
                action="vision_fallback_after_ocr",
                module="planner",
                actor="workbench_harness",
                status="error",
                details={
                    "task_id": ctx.get("task_id"),
                    "session_id": ctx.get("session_id"),
                    "filename": path.name,
                    "vision_model": vision_model_id,
                    "error": str(exc),
                },
            )
        return (
            f"PaddleOCR detected no readable text in '{path.name}', "
            f"and automatic vision analysis ({vision_model_id}) failed: {exc}"
        )

    resolved_model = vision_response.model or vision_model_id
    if ctx is not None:
        _record_model_used(ctx["models_used"], resolved_model)
        get_audit_service().record_event(
            action="vision_fallback_after_ocr",
            module="planner",
            actor="workbench_harness",
            status="success",
            details={
                "task_id": ctx.get("task_id"),
                "session_id": ctx.get("session_id"),
                "filename": path.name,
                "vision_model": resolved_model,
                "ocr_text_length": len(minimal_text),
            },
        )
    if minimal_text:
        return (
            f"[Visual analysis via {resolved_model} "
            f"(PaddleOCR returned minimal/low-signal text: {minimal_text!r})]\n"
            f"{vision_response.analysis}"
        )
    return (
        f"[Visual analysis via {resolved_model} "
        f"(PaddleOCR detected no readable text)]\n"
        f"{vision_response.analysis}"
    )


async def embed_text_tool(
    texts: list[str],
    model: str | None = None,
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
    use_fast_model: bool = False,
) -> str:
    """Analyze a local image with qwen3.5:9b (or lightweight qwen2.5vl:3b if use_fast_model)."""
    ctx = _active_delegation_ctx.get()
    path = Path(file_path)
    data = await asyncio.to_thread(path.read_bytes)
    target_model: str | None = None
    target_role = "general_reasoning"
    if use_fast_model:
        target_model = get_router_service().get_fast_vision_model_id()
        target_role = "vision_fast"
    response = await get_vision_service().analyze_image(
        image_bytes=data,
        prompt=prompt,
        filename=path.name,
        model=target_model,
    )
    if ctx is not None:
        resolved_model = (
            response.model
            or target_model
            or get_router_service().get_preferred_model_id("vision")
        )
        active_model = str(ctx.get("active_model_id") or "")
        if active_model and active_model != resolved_model:
            await _emit_model_switch(
                ctx,
                from_model=active_model,
                to_model=resolved_model,
                role=target_role,
                reason=f"Invoked local vision analysis ({resolved_model}) for {path.name}.",
            )
        else:
            _record_model_used(ctx["models_used"], resolved_model)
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


async def delegate_coder_tool(
    task: str,
    context: str = "",
    language: str = "python",
) -> str:
    """Delegate code generation, refactoring, or debugging to the tool-free coding specialist."""
    ctx = _active_delegation_ctx.get()
    harness: WorkbenchHarness = ctx["harness"] if ctx is not None else get_workbench_harness()
    decision = get_router_service().select_model(
        RouteRequest(prompt=f"{task}\n{context}", task_hint="coding")
    )
    coder_model_id = decision.model_id
    coder_system_prompt = build_coder_system_prompt(language=language)
    coder_prompt = f"Task:\n{task.strip()}"
    if context.strip():
        coder_prompt = f"{coder_prompt}\n\nRelevant Code / Context:\n{context.strip()}"

    from_model = ""
    if ctx is not None:
        from_model = str(ctx.get("active_model_id") or "")
        models_used: list[str] = ctx["models_used"]
        event_queue: asyncio.Queue[StepEvent | None] = ctx["event_queue"]
        _record_model_used(models_used, coder_model_id)
        await event_queue.put(
            StepEvent(
                event="model_switched",
                data={
                    "task_id": ctx.get("task_id"),
                    "session_id": ctx.get("session_id"),
                    "from_model": from_model,
                    "to_model": coder_model_id,
                    "role": decision.role,
                    "reason": f"Delegated {language} coding subtask to {coder_model_id}",
                },
            )
        )

    try:
        output = await harness.run_agent_prompt(
            model_id=coder_model_id,
            prompt=coder_prompt,
            tools=[],
            system_prompt=coder_system_prompt,
            thinking=False,
        )
    except Exception as exc:
        _logger.warning(f"Coding specialist {coder_model_id} failed: {exc}")
        if ctx is not None:
            get_audit_service().record_event(
                action="specialist_delegated",
                module="planner",
                actor="workbench_harness",
                status="error",
                details={
                    "task_id": ctx.get("task_id"),
                    "session_id": ctx.get("session_id"),
                    "from_model": from_model,
                    "to_model": coder_model_id,
                    "role": decision.role,
                    "language": language,
                    "error": str(exc),
                },
            )
        raise RuntimeError(
            f"Coding specialist ({coder_model_id}) unavailable: {exc}. "
            "Proceed directly with your own implementation and verify it with tools."
        ) from exc

    if ctx is not None:
        get_audit_service().record_event(
            action="specialist_delegated",
            module="planner",
            actor="workbench_harness",
            status="success",
            details={
                "task_id": ctx.get("task_id"),
                "session_id": ctx.get("session_id"),
                "from_model": from_model,
                "to_model": coder_model_id,
                "role": decision.role,
                "language": language,
            },
        )
    return output


_READ_ONLY_TOOLS: list[Callable[..., Any]] = [
    rag_search_tool,
    ocr_extract_tool,
    vision_analyze_tool,
    list_directory_tool,
    read_file_tool,
    search_files_tool,
    search_session_history_tool,
]

_ALL_TOOLS: list[Callable[..., Any]] = [
    rag_search_tool,
    sandbox_exec_tool,
    ocr_extract_tool,
    vision_analyze_tool,
    generate_document_tool,
    embed_text_tool,
    list_directory_tool,
    read_file_tool,
    search_files_tool,
    write_file_tool,
    edit_file_tool,
    run_workspace_command_tool,
    search_session_history_tool,
    delegate_coder_tool,
]


def _estimate_message_chars(message: Any) -> int:
    """Rough character length of all parts in a PydanticAI ModelMessage."""
    total = 0
    for part in getattr(message, "parts", ()):
        content = getattr(part, "content", None)
        if content is not None:
            total += len(str(content))
        args = getattr(part, "args", None)
        if args is not None:
            total += len(str(args))
    return total


def _compact_in_turn_history(messages: list[Any], max_total_chars: int = 9_000) -> list[Any]:
    """Keep in-turn tool-loop history well inside Ollama's 8192-token context window.

    Preserves the initial system+user message (index 0) and the latest 2 messages
    while compacting older tool outputs, dropping oldest middle pairs, and capping
    multi-tool return bursts so prompt + tool schemas always stay comfortably below 8192 tokens.
    """
    if len(messages) <= 2:
        return messages

    compacted: list[Any] = [messages[0]]
    middle = messages[1:-2]
    tail = list(messages[-2:])

    for msg in middle:
        if (
            _ModelRequest is not None
            and _ToolReturnPart is not None
            and isinstance(msg, _ModelRequest)
        ):
            new_parts = []
            changed = False
            for part in msg.parts:
                if isinstance(part, _ToolReturnPart):
                    text = str(part.content)
                    if len(text) > 300:
                        part = _ToolReturnPart(
                            tool_name=part.tool_name,
                            content=f"{text[:220]}... [compacted]",
                            tool_call_id=part.tool_call_id,
                            metadata=part.metadata,
                            timestamp=part.timestamp,
                        )
                        changed = True
                new_parts.append(part)
            if changed:
                msg = _ModelRequest(parts=new_parts, instructions=msg.instructions)
        compacted.append(msg)

    compacted.extend(tail)

    # Drop oldest middle response+request pairs if total size still risks overflowing n_ctx.
    while (
        len(compacted) > 3
        and sum(_estimate_message_chars(m) for m in compacted) > max_total_chars
    ):
        if len(compacted) >= 5:
            del compacted[1:3]
        else:
            del compacted[1]

    # Guard against multi-tool return bursts in the latest message exceeding budget.
    if sum(_estimate_message_chars(m) for m in compacted) > max_total_chars:
        for idx in range(1, len(compacted)):
            msg = compacted[idx]
            if (
                _ModelRequest is not None
                and _ToolReturnPart is not None
                and isinstance(msg, _ModelRequest)
            ):
                tool_returns = [p for p in msg.parts if isinstance(p, _ToolReturnPart)]
                per_part_cap = max(800, 6_000 // max(1, len(tool_returns)))
                new_parts = []
                changed = False
                for part in msg.parts:
                    if isinstance(part, _ToolReturnPart):
                        text = str(part.content)
                        if len(text) > per_part_cap:
                            part = _ToolReturnPart(
                                tool_name=part.tool_name,
                                content=f"{text[:per_part_cap]}\n... [truncated to fit context]",
                                tool_call_id=part.tool_call_id,
                                metadata=part.metadata,
                                timestamp=part.timestamp,
                            )
                            changed = True
                    new_parts.append(part)
                if changed:
                    compacted[idx] = _ModelRequest(parts=new_parts, instructions=msg.instructions)

    return compacted


def _build_openai_model(
    model_id: str,
    base_url: str,
    thinking: bool = False,
    temperature: float | None = None,
) -> Any:
    """Construct a PydanticAI OpenAI-compatible model targeting local Ollama."""
    if _OpenAIModel is None:
        raise RuntimeError("pydantic-ai OpenAI model integration is not installed")

    model_settings: Any = None
    # Qwen3/Qwen3.5 enable thinking by default in Ollama, burning 800+ hidden tokens per turn.
    # Disable reasoning when thinking=False for fast chat/tool steps; set generous max_tokens
    # so multi-step agent responses aren't cut off by a small provider default.
    if _OpenAIChatModelSettings is not None:
        settings_kwargs: dict[str, Any] = {"max_tokens": 4096}
        if not thinking and model_id.startswith("qwen3"):
            settings_kwargs["openai_reasoning_effort"] = "none"
        if temperature is not None:
            settings_kwargs["temperature"] = temperature
        model_settings = _OpenAIChatModelSettings(**settings_kwargs)

    if _OllamaProvider is not None:
        provider = _OllamaProvider(base_url=base_url, api_key="ollama")
        return _OpenAIModel(model_id, provider=provider, settings=model_settings)

    if _OpenAIProvider is not None:
        provider = _OpenAIProvider(base_url=base_url, api_key="ollama")
        return _OpenAIModel(model_id, provider=provider, settings=model_settings)

    return _OpenAIModel(model_id, base_url=base_url, api_key="ollama")  # type: ignore[call-arg]


def _summarize(text: str, max_len: int = 240) -> str:
    """Return a single-line truncated summary for tool and step reporting."""
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max_len - 3]}..."


def _format_prompt_with_context(
    prompt: str,
    history: list[ChatMessage],
    file_path: str | None = None,
    workspace_path: str | None = None,
    context_summary: str | None = None,
) -> str:
    """Format the user prompt with rolling memory, recent turns, and file/workspace context."""
    parts: list[str] = []
    if context_summary and context_summary.strip():
        parts.append(f"Earlier session memory:\n{context_summary.strip()}")

    if history:
        recent = history[-6:]
        formatted_turns: list[str] = []
        for msg in recent:
            content = msg.content.strip()
            if len(content) > 1200:
                content = f"{content[:1197]}..."
            formatted_turns.append(f"{msg.role.capitalize()}: {content}")
        parts.append("Recent conversation:\n" + "\n".join(formatted_turns))

    if workspace_path:
        parts.append(
            f"Active workspace folder: {workspace_path}\n"
            "Focus on this folder using relative paths (e.g. 'src/...') with "
            "list_directory_tool, read_file_tool, search_files_tool, write_file_tool, "
            "edit_file_tool, and run_workspace_command_tool. Explicit absolute paths outside "
            "this folder are also accessible if needed."
        )

    if file_path:
        if is_image_path(file_path):
            parts.append(
                f"Attached local image: {file_path}\n"
                "Use vision_analyze_tool to inspect this image visually (or ocr_extract_tool "
                "when only verbatim text extraction is requested; it automatically falls back "
                "to visual analysis if OCR finds no readable text)."
            )
        else:
            parts.append(
                f"Attached local file: {file_path}\n"
                "Inspect, OCR, or analyze this file with the appropriate local tool if needed."
            )

    parts.append(prompt)
    return "\n\n".join(parts)


class _ToolCallTracker:
    """Tracks live tool calls, enforces a doom-loop guard, and emits SSE events."""

    def __init__(
        self,
        task_id: str,
        session_id: str,
        event_queue: asyncio.Queue[StepEvent | None],
        active_model_id: str | None = None,
    ) -> None:
        self._task_id = task_id
        self._session_id = session_id
        self._queue = event_queue
        self.active_model_id = active_model_id
        self.records: list[ToolCallRecord] = []
        self._last_signature: tuple[str, str] | None = None
        self._repeat_count = 0
        self._seen_counts: dict[tuple[str, str], int] = {}

    def _tool_model_id(self, tool_name: str) -> str | None:
        """Return the model ID attributed to *tool_name*."""
        if tool_name == "delegate_coder_tool":
            return get_router_service().get_preferred_model_id("coding")
        if tool_name == "ocr_extract_tool":
            return get_router_service().get_preferred_model_id("ocr")
        if tool_name == "embed_text_tool":
            return get_router_service().get_preferred_model_id("embeddings")
        if tool_name == "vision_analyze_tool":
            return get_router_service().get_preferred_model_id("vision")
        return self.active_model_id

    def wrap(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        """Wrap an async tool function to stream events and guard against doom loops."""
        sig = inspect.signature(fn)
        phase = _TOOL_PHASES.get(fn.__name__)

        @functools.wraps(fn)
        async def _wrapped(*args: Any, **kwargs: Any) -> Any:
            bound = sig.bind(*args, **kwargs)
            bound.apply_defaults()
            args_dict = dict(bound.arguments)
            call_id = uuid4().hex[:12]
            signature = (fn.__name__, json.dumps(args_dict, sort_keys=True, default=str))
            tool_model_id = self._tool_model_id(fn.__name__)

            if signature == self._last_signature:
                self._repeat_count += 1
            else:
                self._last_signature = signature
                self._repeat_count = 1
            seen_count = self._seen_counts.get(signature, 0) + 1
            self._seen_counts[signature] = seen_count

            await self._queue.put(
                StepEvent(
                    event="tool_call",
                    data={
                        "task_id": self._task_id,
                        "session_id": self._session_id,
                        "call_id": call_id,
                        "tool_name": fn.__name__,
                        "args": args_dict,
                        "model_id": tool_model_id,
                        "phase": phase,
                    },
                )
            )

            if (
                self._repeat_count > _MAX_IDENTICAL_TOOL_CALLS
                or seen_count > _MAX_IDENTICAL_TOOL_CALLS
            ):
                summary = (
                    f"Doom-loop guard: '{fn.__name__}' already called "
                    f"{seen_count} times with identical arguments."
                )
                record = ToolCallRecord(
                    call_id=call_id,
                    tool_name=fn.__name__,
                    args=args_dict,
                    status="blocked",
                    output_summary=summary,
                    model_id=tool_model_id,
                    duration_ms=0,
                    phase=phase,
                )
                self.records.append(record)
                await self._queue.put(
                    StepEvent(
                        event="tool_result",
                        data={
                            "task_id": self._task_id,
                            "session_id": self._session_id,
                            "call_id": call_id,
                            "tool_name": fn.__name__,
                            "status": "blocked",
                            "output_summary": summary,
                            "model_id": tool_model_id,
                            "duration_ms": 0,
                            "phase": phase,
                        },
                    )
                )
                return (
                    f"{summary} Stop repeating this call and synthesize your answer "
                    "from the information already gathered."
                )

            started = time.perf_counter()
            try:
                result = await fn(*args, **kwargs)
                status = "completed"
                summary = _summarize(
                    json.dumps(result, default=str) if not isinstance(result, str) else result,
                    max_len=320,
                )
            except Exception as exc:
                status = "failed"
                summary = _summarize(f"Tool error: {exc}", max_len=320)
                result = summary
            duration_ms = max(0, int((time.perf_counter() - started) * 1000))

            record = ToolCallRecord(
                call_id=call_id,
                tool_name=fn.__name__,
                args=args_dict,
                status=status,
                output_summary=summary,
                model_id=tool_model_id,
                duration_ms=duration_ms,
                phase=phase,
            )
            self.records.append(record)
            await self._queue.put(
                StepEvent(
                    event="tool_result",
                    data={
                        "task_id": self._task_id,
                        "session_id": self._session_id,
                        "call_id": call_id,
                        "tool_name": fn.__name__,
                        "status": status,
                        "output_summary": summary,
                        "model_id": tool_model_id,
                        "duration_ms": duration_ms,
                        "phase": phase,
                    },
                )
            )
            if len(self.records) >= 30 and isinstance(result, dict):
                return {
                    **result,
                    "_budget_note": (
                        f"{len(self.records)} tool calls executed. "
                        "Synthesize your final response now unless strictly blocked."
                    ),
                }
            return result

        return _wrapped


class SessionLoop:
    """OpenCode-style session loop supporting fast chat and tool-equipped agent runs."""

    def __init__(self, harness: WorkbenchHarness) -> None:
        """Bind the session loop to its parent :class:`WorkbenchHarness`."""
        self._harness = harness

    def _ensure_session(self, req: TaskRequest) -> tuple[str, list[ChatMessage], str]:
        """Resolve or create the session in SQLite and return ``(session_id, history, summary)``."""
        repo = self._harness.session_repo
        if req.session_id:
            existing = repo.get_session(req.session_id)
            if existing is not None:
                if existing.messages:
                    summary = compact_history_summary(existing.messages, keep_recent=6)
                    if summary:
                        repo.update_context_summary(existing.id, summary)
                    else:
                        summary = repo.get_context_summary(existing.id)
                    history: list[ChatMessage] = []
                    for msg in existing.messages[-6:]:
                        content = msg.content
                        if msg.role == "assistant" and msg.tool_calls:
                            tool_notes = "; ".join(
                                f"{tc.tool_name}({tc.status}): {_summarize(tc.output_summary, 120)}"
                                for tc in msg.tool_calls[:5]
                            )
                            content = f"{content}\n[Tools used: {tool_notes}]"
                        history.append(ChatMessage(role=msg.role, content=content))
                else:
                    summary = repo.get_context_summary(existing.id)
                    history = list(req.history)
                return existing.id, history, summary
            created = repo.create_session(mode=req.mode, session_id=req.session_id)
            return created.id, list(req.history), ""

        created = repo.create_session(mode=req.mode)
        return created.id, list(req.history), ""

    def _select_model(
        self,
        prompt: str,
        intent: IntentKind,
        task_type: str,
        has_file: bool,
    ) -> RouteDecision:
        """Select the optimal local model via :class:`ModelRouterService`."""
        settings = get_settings()
        get_egress_monitor().assert_local_url(settings.ollama_base_url)

        router = get_router_service()
        if intent == "chat":
            # Keep fast conversational turns on resident qwen3.5:4b for instant response.
            return router.select_model(RouteRequest(prompt=prompt, task_hint="routing"))

        hint: TaskType | None = None
        valid_task_types = (
            "routing",
            "summarization",
            "planning",
            "coding",
            "vision",
            "ocr",
            "embeddings",
        )
        if task_type in valid_task_types:
            hint = cast(TaskType, task_type)

        normalized = prompt.lower()
        deep_research_kws = (
            "research",
            "investigate",
            "deep dive",
            "audit",
            "review",
            "analyze",
            "compare",
            "evaluate",
        )
        if hint in (None, "routing", "summarization") and any(
            kw in normalized for kw in deep_research_kws
        ):
            hint = "planning"

        decision = router.select_model(
            RouteRequest(prompt=prompt, task_hint=hint, has_image=has_file)
        )
        # Non-tool specialist models (e.g. qwen2.5-coder:7b emits raw JSON text when multi-tool
        # schemas are attached in Ollama) are orchestrated by qwen3.5:9b, which delegates code
        # generation/refactoring cleanly via tool-free delegate_coder_tool.
        if decision.model_id == "qwen2.5-coder:7b" or (
            not decision.supports_tools
            and decision.model_id not in ("paddleocr", "nomic-embed-text")
        ):
            return router.select_model(RouteRequest(prompt=prompt, task_hint="planning"))
        # Non-chat specialized models (paddleocr, nomic-embed-text) cannot serve LLM chat turns;
        # use the resident Qwen3.5 model while keeping OCR/embedding tools available.
        if decision.model_id in ("paddleocr", "nomic-embed-text"):
            return router.select_model(RouteRequest(prompt=prompt, task_hint="routing"))
        return decision

    async def run(self, req: TaskRequest) -> AsyncIterator[StepEvent]:
        """Execute a chat or agentic turn and stream :class:`StepEvent` items."""
        task_id = uuid4().hex
        session_id, history, context_summary = self._ensure_session(req)
        repo = self._harness.session_repo

        has_file = req.file_path is not None
        has_image = is_image_path(req.file_path)
        has_workspace = bool(req.workspace_path and req.workspace_path.strip())
        has_precomputed_vision = (
            has_vision_context(req.prompt) and not has_file and not has_workspace
        )
        intent, task_type = classify_task(
            req.prompt,
            req.mode,
            has_file=has_file,
            has_workspace=has_workspace,
            file_path=req.file_path,
        )
        decision = self._select_model(req.prompt, intent, task_type, has_file=has_image)
        user_prefix = req.prompt.split("[Attached Vision Context", 1)[0].strip()
        needs_vision_synthesis_only = (
            has_precomputed_vision
            and req.mode != "build"
            and not _vision_followup_needs_tools(user_prefix)
        )
        profile: AgentProfile = (
            "chat"
            if intent == "chat"
            else (
                "synthesis"
                if needs_vision_synthesis_only
                else resolve_agent_profile(req.mode, decision.task_type, req.prompt)
            )
        )

        get_audit_service().record_event(
            action="session_routed",
            module="planner",
            actor="workbench_harness",
            status="success",
            details={
                "task_id": task_id,
                "session_id": session_id,
                "mode": req.mode,
                "intent": intent,
                "profile": profile,
                "task_type": decision.task_type,
                "model_id": decision.model_id,
                "prompt_template": decision.prompt_template,
                "num_ctx": decision.num_ctx,
            },
        )

        yield StepEvent(
            event="session_started",
            data={
                "session_id": session_id,
                "task_id": task_id,
                "mode": req.mode,
                "intent": intent,
                "profile": profile,
                "task_type": decision.task_type,
                "model_id": decision.model_id,
                "rationale": decision.rationale,
                "estimated_ram_gb": decision.estimated_ram_gb,
                "num_ctx": decision.num_ctx,
                "prompt_template": decision.prompt_template,
            },
        )

        repo.append_message(
            session_id=session_id,
            role="user",
            content=req.prompt,
            intent=intent,
        )
        repo.update_session_title_if_default(session_id, req.prompt)

        status = "completed"
        final_output = ""
        tool_calls: list[ToolCallRecord] = []
        models_used: list[str] = [decision.model_id]
        active_model = decision.model_id

        if intent == "chat":
            chat_system_prompt = build_system_prompt(
                model_id=decision.model_id,
                profile="chat",
                tool_names=(),
                task_type=decision.task_type,
                prompt_template=decision.prompt_template,
                role=decision.role,
            )
            prompt_text = _format_prompt_with_context(
                req.prompt,
                history,
                context_summary=context_summary,
            )
            try:
                final_output = await self._harness.run_agent_prompt(
                    model_id=decision.model_id,
                    prompt=prompt_text,
                    tools=[],
                    system_prompt=chat_system_prompt,
                    thinking=req.thinking,
                )
            except ValueError:
                raise
            except Exception as exc:
                if decision.model_id != "qwen3.5:4b":
                    _logger.warning(
                        f"Chat model {decision.model_id} failed ({exc}); falling back to qwen3.5:4b"
                    )
                    yield StepEvent(
                        event="model_switched",
                        data={
                            "task_id": task_id,
                            "session_id": session_id,
                            "from_model": decision.model_id,
                            "to_model": "qwen3.5:4b",
                            "role": "router_planner",
                            "reason": f"Fallback after {decision.model_id} error: {exc}",
                        },
                    )
                    try:
                        _record_model_used(models_used, "qwen3.5:4b")
                        active_model = "qwen3.5:4b"
                        fb_prompt = build_system_prompt(
                            model_id="qwen3.5:4b",
                            profile="chat",
                            tool_names=(),
                            task_type=decision.task_type,
                            prompt_template="qwen_fast",
                            role="router_planner",
                        )
                        final_output = await self._harness.run_agent_prompt(
                            model_id="qwen3.5:4b",
                            prompt=prompt_text,
                            tools=[],
                            system_prompt=fb_prompt,
                            thinking=req.thinking,
                        )
                    except Exception as fb_exc:
                        status = "failed"
                        final_output = f"Chat execution error: {fb_exc}"
                        _logger.warning(f"Chat task {task_id} fallback failed: {fb_exc}")
                else:
                    status = "failed"
                    final_output = f"Chat execution error: {exc}"
                    _logger.warning(f"Chat task {task_id} failed: {exc}")
        else:
            event_queue: asyncio.Queue[StepEvent | None] = asyncio.Queue()
            tracker = _ToolCallTracker(
                task_id=task_id,
                session_id=session_id,
                event_queue=event_queue,
                active_model_id=decision.model_id,
            )
            if needs_vision_synthesis_only:
                base_tools: list[Callable[..., Any]] = []
            else:
                base_tools = _READ_ONLY_TOOLS if req.mode == "plan" else _ALL_TOOLS
            wrapped_tools = [tracker.wrap(tool) for tool in base_tools]
            equipped_names = [tool.__name__ for tool in base_tools]
            system_prompt = build_system_prompt(
                model_id=decision.model_id,
                profile=profile,
                tool_names=equipped_names,
                workspace_path=req.workspace_path,
                file_path=req.file_path,
                task_type=decision.task_type,
                prompt_template=decision.prompt_template,
                role=decision.role,
                max_steps=req.max_steps,
            )
            prompt_text = _format_prompt_with_context(
                req.prompt,
                history,
                file_path=req.file_path,
                workspace_path=req.workspace_path,
                context_summary=context_summary,
            )

            async def _synthesize_from_progress(target_model: str) -> str:
                progress_lines = [
                    f"- {tc.tool_name} ({tc.status}): {tc.output_summary}"
                    for tc in tracker.records[-25:]
                ]
                progress_block = "\n".join(progress_lines) or "(no tool calls recorded)"
                synthesis_prompt = (
                    f"Original user request:\n{req.prompt}\n\n"
                    f"Tool findings gathered so far ({len(tracker.records)} total calls):\n"
                    f"{progress_block}\n\n"
                    "The step budget for tool exploration was reached. "
                    "Provide the clearest, most complete final answer possible from the findings "
                    "above, and note any remaining unchecked items if relevant."
                )
                synthesis_system_prompt = build_system_prompt(
                    model_id=target_model,
                    profile="synthesis",
                    tool_names=(),
                    workspace_path=req.workspace_path,
                    file_path=req.file_path,
                    task_type=decision.task_type,
                )
                return await self._harness.run_agent_prompt(
                    model_id=target_model,
                    prompt=synthesis_prompt,
                    tools=[],
                    system_prompt=synthesis_system_prompt,
                    thinking=req.thinking,
                )

            deleg_ctx: dict[str, Any] = {
                "harness": self._harness,
                "task_id": task_id,
                "session_id": session_id,
                "active_model_id": decision.model_id,
                "models_used": models_used,
                "event_queue": event_queue,
                "user_prompt": req.prompt,
            }

            async def _execute_agent() -> str:
                ws_token = set_active_workspace(req.workspace_path)
                sess_tokens = set_active_session(session_id, repo)
                deleg_token: Token[dict[str, Any] | None] = _active_delegation_ctx.set(deleg_ctx)
                try:
                    try:
                        return await self._harness.run_agent_prompt(
                            model_id=decision.model_id,
                            prompt=prompt_text,
                            tools=wrapped_tools,
                            system_prompt=system_prompt,
                            thinking=req.thinking,
                            max_steps=req.max_steps,
                        )
                    except ValueError:
                        raise
                    except Exception as exc:
                        is_limit_err = (
                            _UsageLimitExceeded is not None
                            and isinstance(exc, _UsageLimitExceeded)
                        ) or "request_limit" in str(exc)
                        if is_limit_err:
                            _logger.warning(
                                f"Agent task {task_id} hit step limit after "
                                f"{len(tracker.records)} tool calls; synthesizing final response"
                            )
                            return await _synthesize_from_progress(decision.model_id)
                        if decision.model_id == "qwen3.5:4b":
                            raise
                        prev_model = str(deleg_ctx["active_model_id"])
                        _logger.warning(
                            f"Agent model {prev_model} failed ({exc}); "
                            "falling back to qwen3.5:4b with preserved progress"
                        )
                        _record_model_used(models_used, "qwen3.5:4b")
                        deleg_ctx["active_model_id"] = "qwen3.5:4b"
                        tracker.active_model_id = "qwen3.5:4b"
                        await event_queue.put(
                            StepEvent(
                                event="model_switched",
                                data={
                                    "task_id": task_id,
                                    "session_id": session_id,
                                    "from_model": prev_model,
                                    "to_model": "qwen3.5:4b",
                                    "role": "router_planner",
                                    "reason": f"Fallback after {prev_model} error: {exc}",
                                },
                            )
                        )
                        fallback_prompt = prompt_text
                        if tracker.records:
                            progress = "\n".join(
                                f"- {tc.tool_name} ({tc.status}): {tc.output_summary}"
                                for tc in tracker.records
                            )
                            fallback_prompt = (
                                f"{prompt_text}\n\n"
                                "Completed steps before model switch "
                                "(do not redo completed work):\n"
                                f"{progress}"
                            )
                        fallback_system_prompt = build_system_prompt(
                            model_id="qwen3.5:4b",
                            profile=profile,
                            tool_names=equipped_names,
                            workspace_path=req.workspace_path,
                            file_path=req.file_path,
                            task_type=decision.task_type,
                            prompt_template="qwen_fast",
                            role="router_planner",
                            max_steps=req.max_steps,
                        )
                        try:
                            return await self._harness.run_agent_prompt(
                                model_id="qwen3.5:4b",
                                prompt=fallback_prompt,
                                tools=wrapped_tools,
                                system_prompt=fallback_system_prompt,
                                thinking=req.thinking,
                                max_steps=req.max_steps,
                            )
                        except Exception as fb_exc:
                            is_fb_limit = (
                                _UsageLimitExceeded is not None
                                and isinstance(fb_exc, _UsageLimitExceeded)
                            ) or "request_limit" in str(fb_exc)
                            if is_fb_limit:
                                return await _synthesize_from_progress("qwen3.5:4b")
                            raise
                finally:
                    _active_delegation_ctx.reset(deleg_token)
                    reset_active_session(sess_tokens)
                    reset_active_workspace(ws_token)
                    await event_queue.put(None)

            agent_task = asyncio.create_task(_execute_agent())
            try:
                while True:
                    queued_event = await event_queue.get()
                    if queued_event is None:
                        break
                    yield queued_event
            finally:
                if not agent_task.done():
                    agent_task.cancel()
                    try:
                        await agent_task
                    except (asyncio.CancelledError, Exception):
                        pass

            try:
                final_output = await agent_task
            except ValueError:
                raise
            except Exception as exc:
                status = "failed"
                final_output = f"Agent execution error: {exc}"
                _logger.warning(f"Agent task {task_id} failed: {exc}")

            tool_calls = tracker.records
            active_model = str(deleg_ctx["active_model_id"])

        if status == "completed" and not (final_output or "").strip():
            status = "failed"
            final_output = (
                f"Model '{active_model}' returned an empty response. Please try again."
            )
            _logger.warning(f"Task {task_id} completed with empty output from {active_model}")

        repo.append_message(
            session_id=session_id,
            role="assistant",
            content=final_output,
            model_id=active_model,
            intent=intent,
            tool_calls=tool_calls,
            mode=req.mode,
            models_used=models_used,
            status=status,
        )

        get_audit_service().record_event(
            action="task_completed",
            module="planner",
            actor="workbench_harness",
            status="success" if status == "completed" else "error",
            details={
                "task_id": task_id,
                "session_id": session_id,
                "intent": intent,
                "model_id": active_model,
                "models_used": models_used,
                "tool_call_count": len(tool_calls),
            },
        )

        egress_stats = get_egress_monitor().get_stats()
        result = TaskResult(
            task_id=task_id,
            session_id=session_id,
            status=status,
            mode=req.mode,
            intent=intent,
            final_output=final_output,
            tool_calls=tool_calls,
            models_used=models_used,
            external_calls=int(egress_stats["external_calls"]),
        )
        yield StepEvent(event="task_completed", data=result.model_dump())


class WorkbenchHarness:
    """Multi-agent orchestration harness using PydanticAI and :class:`SessionLoop`."""

    def __init__(self, session_repo: SessionRepository | None = None) -> None:
        """Initialize agent cache, session repository, and SessionLoop."""
        self._agents: dict[str, Any] = {}
        self.session_repo = session_repo or get_session_repository()
        self._session_loop = SessionLoop(self)

    def build_agent(
        self,
        model_id: str,
        tools: list[Any] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
    ) -> Any:
        """Build or return a PydanticAI Agent bound to local Ollama."""
        use_cache = tools is None and system_prompt is None and not thinking
        if use_cache and model_id in self._agents:
            return self._agents[model_id]

        if Agent is None:
            raise RuntimeError("pydantic-ai is not installed")

        settings = get_settings()
        get_egress_monitor().assert_local_url(settings.ollama_base_url)

        model_info = get_router_service().get_model_info(model_id)
        model = _build_openai_model(
            model_id=model_id,
            base_url=settings.ollama_base_url,
            thinking=thinking,
            temperature=model_info.temperature if model_info is not None else None,
        )
        equipped_tools = _ALL_TOOLS if tools is None else tools
        effective_prompt = (
            system_prompt
            if system_prompt is not None
            else build_system_prompt(
                model_id=model_id,
                profile="build",
                tool_names=[fn.__name__ for fn in equipped_tools],
                prompt_template=model_info.prompt_template if model_info is not None else None,
                role=model_info.role if model_info is not None else None,
            )
        )
        capabilities = (
            [_ProcessHistory(_compact_in_turn_history)] if _ProcessHistory is not None else None
        )
        agent: Any = Agent(
            model=model,
            system_prompt=effective_prompt,
            capabilities=capabilities,
        )

        if hasattr(agent, "tool_plain"):
            for tool_fn in equipped_tools:
                agent.tool_plain(tool_fn)

        if use_cache:
            self._agents[model_id] = agent
        return agent

    async def run_agent_prompt(
        self,
        model_id: str,
        prompt: str,
        tools: list[Any] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        """Execute a prompt against the local PydanticAI agent."""
        settings = get_settings()
        egress_monitor = get_egress_monitor()
        egress_monitor.assert_local_url(settings.ollama_base_url)
        egress_monitor.record_local_call(settings.ollama_base_url)

        agent = self.build_agent(
            model_id,
            tools=tools,
            system_prompt=system_prompt,
            thinking=thinking,
        )
        run_kwargs: dict[str, Any] = {}
        if _UsageLimits is not None and tools:
            run_kwargs["usage_limits"] = _UsageLimits(request_limit=max(max_steps * 8, 64))
        result = await agent.run(prompt, **run_kwargs)
        output = getattr(result, "output", None)
        if output is None:
            output = getattr(result, "data", "")
        return str(output)

    async def stream_task(self, req: TaskRequest) -> AsyncIterator[StepEvent]:
        """Stream :class:`StepEvent` updates as the SessionLoop executes *req*."""
        async for event in self._session_loop.run(req):
            yield event

    async def run_task(self, req: TaskRequest) -> TaskResult:
        """Run *req* to completion through the SessionLoop and return :class:`TaskResult`."""
        final_payload: dict[str, Any] | None = None
        async for event in self.stream_task(req):
            if event.event == "task_completed":
                final_payload = event.data

        if final_payload is None:  # pragma: no cover - defensive guard
            raise RuntimeError("SessionLoop exited without emitting task_completed")
        return TaskResult.model_validate(final_payload)


@lru_cache(maxsize=1)
def get_workbench_harness() -> WorkbenchHarness:
    """Return the singleton :class:`WorkbenchHarness` instance."""
    return WorkbenchHarness()
