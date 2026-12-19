"""Regression tests for the OpenCode-inspired multi-model harness upgrades."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.core.egress_monitor import get_egress_monitor
from app.modules.audit.service.audit_service import get_audit_service
from app.modules.documents.service.document_service import get_document_service
from app.modules.planner.repository.session_repository import SessionRepository
from app.modules.planner.schemas.planner_schema import TaskRequest
from app.modules.planner.service.classifier import classify_task, is_image_path
from app.modules.planner.service.harness_service import (
    WorkbenchHarness,
    delegate_coder_tool,
)
from app.modules.planner.service.prompt_builder import (
    build_coder_system_prompt,
    build_compaction_prompt,
    build_system_prompt,
    build_vision_system_prompt,
    resolve_agent_profile,
)
from app.modules.router.schemas.router_schema import RouteRequest
from app.modules.router.service.router_service import (
    get_router_service,
    matches_keyword,
)
from app.modules.sandbox.schemas.sandbox_schema import SandboxExecResult
from app.modules.vision_ocr.service.embed_service import _apply_input_prefix
from fastapi.testclient import TestClient


def test_word_boundary_matching_prevents_false_positives() -> None:
    """Short keywords must not match inside unrelated words."""
    assert not matches_keyword("write a paragraph about history", "rag")
    assert not matches_keyword("add a prefix to the string", "fix")
    assert not matches_keyword("explain photosynthesis", "plan")
    assert not matches_keyword("decode this barcode", "code")
    assert not matches_keyword("a sophisticated approach", "sop")

    assert matches_keyword("search rag knowledge base", "rag")
    assert matches_keyword("fix the auth bug", "fix")
    assert matches_keyword("export report.docx now", ".docx")
    assert matches_keyword("inspect the p&id diagram", "p&id")


def test_research_first_auto_routing_no_shallow_chat() -> None:
    """Short research/audit/review/build tasks route to agent rather than shallow chat."""
    for prompt in (
        "Research our deployment security",
        "Audit the auth flow",
        "Review API error handling",
        "Investigate slow queries",
        "Build a config validator",
        "Compare FAISS vs BM25",
    ):
        intent, task_type = classify_task(prompt, mode="auto")
        assert intent == "agent", f"Expected agent intent for {prompt!r}, got {intent}"
        assert task_type in ("planning", "coding", "routing", "summarization", "vision", "ocr")


def test_non_image_file_does_not_route_to_vision() -> None:
    """Attaching .py/.md/.json files must not trigger has_image/vision classification."""
    assert is_image_path("diagram.png") is True
    assert is_image_path("photo.JPEG") is True
    assert is_image_path("service.py") is False
    assert is_image_path("notes.md") is False

    intent_py, task_py = classify_task(
        "Review this module for bugs", mode="auto", has_file=True, file_path="service.py"
    )
    assert intent_py == "agent"
    assert task_py != "vision"

    intent_img, task_img = classify_task(
        "Inspect this schematic", mode="auto", has_file=True, file_path="pid.png"
    )
    assert intent_img == "agent"
    assert task_img == "vision"


def test_router_registry_exposes_template_metadata_and_constraints() -> None:
    """All 5 local models expose prompt template, tool capability, and ctx config."""
    router = get_router_service()
    models = {m.id: m for m in router.list_models()}

    assert models["qwen3.5:4b"].supports_tools is True
    assert models["qwen3.5:4b"].prompt_template == "qwen_fast"
    assert models["qwen3.5:9b"].supports_tools is True
    assert models["qwen3.5:9b"].prompt_template == "qwen_orchestrator"
    assert models["qwen3.5:9b"].num_ctx == 12288
    assert models["qwen2.5-coder:7b"].supports_tools is False
    assert models["qwen2.5-coder:7b"].prompt_template == "qwen_coder"
    assert models["nomic-embed-text"].supports_tools is False
    assert models["paddleocr"].supports_tools is False

    decision = router.select_model(RouteRequest(prompt="Research local RAG security"))
    assert decision.task_type == "planning"
    assert decision.model_id == "qwen3.5:9b"
    assert decision.prompt_template == "qwen_orchestrator"


def test_opencode_prompt_builder_profiles_and_tool_scoping(tmp_path: Path) -> None:
    """Prompt builder adapts per profile, scopes equipped tools, and injects AGENTS.md."""
    (tmp_path / "AGENTS.md").write_text("Always run pytest before finishing.", encoding="utf-8")

    assert resolve_agent_profile("plan", "planning", "Inspect auth") == "plan"
    assert resolve_agent_profile("chat", "routing", "hello") == "chat"
    assert resolve_agent_profile("auto", "planning", "Research auth flow") == "explore"
    assert resolve_agent_profile("auto", "coding", "Fix bug in auth.py") == "build"

    plan_prompt = build_system_prompt(
        model_id="qwen3.5:9b",
        profile="plan",
        tool_names=("rag_search_tool", "read_file_tool"),
        workspace_path=str(tmp_path),
        task_type="planning",
    )
    assert "CRITICAL: Plan mode ACTIVE" in plan_prompt
    assert "## Research Findings & Evidence" in plan_prompt
    assert "rag_search_tool" in plan_prompt
    assert "write_file_tool" not in plan_prompt
    assert "Always run pytest before finishing." in plan_prompt

    build_prompt = build_system_prompt(
        model_id="qwen3.5:9b",
        profile="build",
        tool_names=("read_file_tool", "delegate_coder_tool", "edit_file_tool"),
        task_type="coding",
    )
    assert "delegate_coder_tool" in build_prompt
    assert "coding specialist" in build_coder_system_prompt("python").lower()
    assert "Overview" in build_vision_system_prompt()
    assert "## Discoveries" in build_compaction_prompt("Audit auth", "Read routes.py")


@pytest.mark.asyncio
async def test_delegate_coder_tool_invokes_coder_tool_free_and_emits_switch(
    tmp_path: Path,
) -> None:
    """Build-mode coding tasks invoke qwen2.5-coder:7b tool-free and record model_switched."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    seen_calls: list[tuple[str, int, str]] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        seen_calls.append((model_id, len(tools or []), system_prompt or ""))
        if model_id == "qwen3.5:9b" and tools:
            coder_tool = next(t for t in tools if t.__name__ == "delegate_coder_tool")
            draft = await coder_tool(
                task="Write a pure function add(a: int, b: int) -> int",
                context="Return a + b.",
                language="python",
            )
            assert "def add" in draft
            return "Implemented and verified add()."
        if model_id == "qwen2.5-coder:7b":
            return "def add(a: int, b: int) -> int:\n    return a + b"
        return "unexpected"

    events = []
    with patch.object(harness, "run_agent_prompt", side_effect=_fake_run):
        async for ev in harness.stream_task(
            TaskRequest(
                prompt="Implement a Python add helper in the workspace",
                mode="build",
                workspace_path=str(tmp_path),
            )
        ):
            events.append(ev)

    # Coder specialist must receive ZERO tool schemas.
    coder_calls = [c for c in seen_calls if c[0] == "qwen2.5-coder:7b"]
    assert len(coder_calls) == 1
    assert coder_calls[0][1] == 0

    event_names = [ev.event for ev in events]
    assert "session_started" in event_names
    assert "model_switched" in event_names
    assert "task_completed" in event_names

    started = next(ev for ev in events if ev.event == "session_started")
    assert started.data["profile"] == "build"
    assert started.data["rationale"]
    assert started.data["num_ctx"] == 12288

    switched = next(ev for ev in events if ev.event == "model_switched")
    assert switched.data["from_model"] == "qwen3.5:9b"
    assert switched.data["to_model"] == "qwen2.5-coder:7b"

    completed = next(ev for ev in events if ev.event == "task_completed")
    assert completed.data["models_used"] == ["qwen3.5:9b", "qwen2.5-coder:7b"]
    tool_rec = completed.data["tool_calls"][0]
    assert tool_rec["tool_name"] == "delegate_coder_tool"
    assert tool_rec["model_id"] == "qwen2.5-coder:7b"
    assert tool_rec["phase"] == "specialist"
    assert tool_rec["duration_ms"] >= 0

    session = repo.get_session(completed.data["session_id"])
    assert session is not None
    assistant_msg = session.messages[-1]
    assert assistant_msg.model_id == "qwen3.5:9b"
    assert assistant_msg.models_used == ["qwen3.5:9b", "qwen2.5-coder:7b"]
    assert assistant_msg.mode == "build"
    assert assistant_msg.status == "completed"


@pytest.mark.asyncio
async def test_plan_mode_does_not_equip_delegate_coder_tool(tmp_path: Path) -> None:
    """Read-only plan mode excludes delegate_coder_tool."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    fake_agent = MagicMock()
    fake_agent.run = AsyncMock(return_value=SimpleNamespace(output="Read-only plan."))

    with patch.object(harness, "build_agent", return_value=fake_agent) as mock_build:
        await harness.run_task(TaskRequest(prompt="Plan refactoring auth.py", mode="plan"))

    tool_names = [fn.__name__ for fn in mock_build.call_args.kwargs["tools"]]
    assert "delegate_coder_tool" not in tool_names
    assert delegate_coder_tool.__name__ == "delegate_coder_tool"


def test_unified_singletons_and_schema_fixes() -> None:
    """Audit/egress/documents singletons share one instance and SandboxExecResult defaults."""
    import app.modules.audit.api.routes as audit_routes
    import app.modules.audit.service.audit_service as audit_service_mod
    import app.modules.documents.api.routes as doc_routes

    assert audit_routes.get_audit_service() is get_audit_service()
    assert doc_routes.get_document_service() is get_document_service()
    assert audit_service_mod.get_egress_monitor() is get_egress_monitor()

    res = SandboxExecResult(
        status="completed",
        language="python",
        exit_code=0,
        stdout="ok",
        stderr="",
    )
    assert res.duration_ms == 0


def test_nomic_embed_prefixes() -> None:
    """nomic-embed-text applies search_document:/search_query: prefixes by input_type."""
    assert _apply_input_prefix(["hello"], "nomic-embed-text", "document") == [
        "search_document: hello"
    ]
    assert _apply_input_prefix(["hello"], "nomic-embed-text", "query") == [
        "search_query: hello"
    ]
    assert _apply_input_prefix(["hello"], "nomic-embed-text", None) == ["hello"]


def test_rag_ingest_file_preserves_original_filename(client: TestClient) -> None:
    """POST /api/v1/rag/ingest-file stores uploaded filename instead of temp path."""
    from app.main import app
    from app.modules.rag.schemas.rag_schema import IngestResponse
    from app.modules.rag.service.rag_service import get_rag_service

    fake_response = IngestResponse(
        doc_id="doc1",
        title="safety_sop.md",
        source="safety_sop.md",
        chunks_indexed=1,
    )
    mock_rag = MagicMock()
    mock_rag.ingest_file = AsyncMock(return_value=fake_response)

    app.dependency_overrides[get_rag_service] = lambda: mock_rag
    try:
        response = client.post(
            "/api/v1/rag/ingest-file",
            files={"file": ("safety_sop.md", b"# Safety SOP\nWear PPE.", "text/markdown")},
        )
    finally:
        app.dependency_overrides.pop(get_rag_service, None)

    assert response.status_code == 200
    assert response.json()["title"] == "safety_sop.md"
    _, kwargs = mock_rag.ingest_file.call_args
    assert kwargs["title"] == "safety_sop.md"
    assert kwargs["source"] == "safety_sop.md"


def test_session_repository_persists_metadata_and_migrates_legacy_db(tmp_path: Path) -> None:
    """SessionRepository migrates legacy messages tables and roundtrips mode/models/status."""
    import sqlite3

    db_path = tmp_path / "legacy.db"
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE sessions (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                mode TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE messages (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                model_id TEXT,
                intent TEXT,
                tool_calls_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO sessions VALUES (?, ?, ?, ?, ?)",
            ("s1", "Legacy", "auto", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"),
        )
        conn.execute(
            "INSERT INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "m1",
                "s1",
                "assistant",
                "old message",
                "qwen3.5:4b",
                "chat",
                "[]",
                "2026-01-01T00:00:00+00:00",
            ),
        )

    repo = SessionRepository(db_path=db_path)
    appended = repo.append_message(
        session_id="s1",
        role="assistant",
        content="delegated run failed after retry",
        model_id="qwen3.5:9b",
        intent="agent",
        mode="build",
        models_used=["qwen3.5:9b", "qwen2.5-coder:7b"],
        status="failed",
    )
    assert appended.mode == "build"
    assert appended.models_used == ["qwen3.5:9b", "qwen2.5-coder:7b"]
    assert appended.status == "failed"

    detail = repo.get_session("s1")
    assert detail is not None
    assert len(detail.messages) == 2

    legacy_msg = detail.messages[0]
    assert legacy_msg.mode is None
    assert legacy_msg.models_used == []
    assert legacy_msg.status is None

    reloaded = detail.messages[1]
    assert reloaded.mode == "build"
    assert reloaded.models_used == ["qwen3.5:9b", "qwen2.5-coder:7b"]
    assert reloaded.status == "failed"

    hits = repo.search_messages("s1", "delegated run")
    assert len(hits) == 1
    assert hits[0].mode == "build"
    assert hits[0].models_used == ["qwen3.5:9b", "qwen2.5-coder:7b"]
    assert hits[0].status == "failed"


@pytest.mark.asyncio
async def test_delegate_coder_tool_failure_records_failed_status_and_error_audit(
    tmp_path: Path,
) -> None:
    """When qwen2.5-coder:7b fails, tool status is 'failed' and audit status is 'error'."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    captured_tool_return: list[str] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        if model_id == "qwen3.5:9b" and tools:
            coder_tool = next(t for t in tools if t.__name__ == "delegate_coder_tool")
            res = await coder_tool(
                task="Write a validator function",
                context="Validate port range.",
                language="python",
            )
            captured_tool_return.append(res)
            return "Handled specialist failure directly."
        if model_id == "qwen2.5-coder:7b":
            raise RuntimeError("coder model unavailable")
        return "unexpected"

    audit_service = get_audit_service()
    with (
        patch.object(harness, "run_agent_prompt", side_effect=_fake_run),
        patch.object(audit_service, "record_event", wraps=audit_service.record_event) as mock_audit,
    ):
        result = await harness.run_task(
            TaskRequest(
                prompt="Implement a Python validator in the workspace",
                mode="build",
                workspace_path=str(tmp_path),
            )
        )

    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].tool_name == "delegate_coder_tool"
    assert result.tool_calls[0].status == "failed"
    assert captured_tool_return and "Proceed directly" in captured_tool_return[0]

    delegation_audits = [
        call.kwargs
        for call in mock_audit.call_args_list
        if call.kwargs.get("action") == "specialist_delegated"
    ]
    assert len(delegation_audits) == 1
    assert delegation_audits[0]["status"] == "error"
    assert "coder model unavailable" in delegation_audits[0]["details"]["error"]

    session = repo.get_session(result.session_id)
    assert session is not None
    assistant_msg = session.messages[-1]
    assert assistant_msg.model_id == "qwen3.5:9b"
    assert assistant_msg.models_used == ["qwen3.5:9b", "qwen2.5-coder:7b"]
    assert assistant_msg.mode == "build"
    assert assistant_msg.status == "completed"


def test_short_dev_prompts_route_to_agent_and_casual_to_chat() -> None:
    """Short developer action prompts route to agent while casual chat stays in chat."""
    for prompt in (
        "Run tests",
        "Write tests",
        "Edit README",
        "Read config",
        "Show files",
        "Run linter",
    ):
        intent, _ = classify_task(prompt, mode="auto")
        assert intent == "agent", f"Expected agent intent for {prompt!r}, got {intent}"

    intent_casual, task_casual = classify_task("tell me a joke", mode="auto")
    assert intent_casual == "chat"
    assert task_casual == "routing"


def test_non_image_pdf_with_diagram_remaps_to_planning() -> None:
    """PDF attachments mentioning 'diagram' remap away from vision to planning."""
    intent_pdf, task_pdf = classify_task(
        "Summarize the architecture diagram",
        mode="auto",
        has_file=True,
        file_path="system_overview.pdf",
    )
    assert intent_pdf == "agent"
    assert task_pdf == "planning"

    intent_png, task_png = classify_task(
        "Summarize the architecture diagram",
        mode="auto",
        has_file=True,
        file_path="system_overview.png",
    )
    assert intent_png == "agent"
    assert task_png == "vision"
