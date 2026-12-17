"""Tests for OpenCode-style SessionLoop, classifier, sessions API, and /health."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.modules.planner.repository.session_repository import SessionRepository
from app.modules.planner.schemas.planner_schema import TaskRequest
from app.modules.planner.service.classifier import classify_task
from app.modules.planner.service.harness_service import (
    WorkbenchHarness,
    get_workbench_harness,
)


def test_health_endpoint(client: TestClient) -> None:
    """GET /health returns ok status and zero external calls."""
    response = client.get("/health")
    assert response.status_code == 200

    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["sovereignty"]["air_gapped"] is True
    assert payload["sovereignty"]["external_calls"] == 0


def test_classifier_fast_path_for_greetings() -> None:
    """Simple greetings and short chat prompts classify as fast-path 'chat'."""
    for prompt in ("hello", "Hi there!", "thanks", "who are you?", "good morning"):
        intent, task_type = classify_task(prompt, mode="auto", has_file=False)
        assert intent == "chat", f"Expected chat for {prompt!r}"
        assert task_type == "routing"


def test_classifier_routes_tool_and_build_tasks_to_agent() -> None:
    """Code, RAG, sandbox, and explicit build/plan modes classify as 'agent'."""
    intent_rag, _ = classify_task("Search the knowledge base for SOP", mode="auto")
    assert intent_rag == "agent"

    intent_code, task_code = classify_task("Write a Python FastAPI endpoint", mode="auto")
    assert intent_code == "agent"
    assert task_code == "coding"

    intent_forced_chat, _ = classify_task("Write a Python script", mode="chat")
    assert intent_forced_chat == "chat"

    intent_forced_plan, _ = classify_task("hello", mode="plan")
    assert intent_forced_plan == "agent"


@pytest.mark.asyncio
async def test_workbench_harness_chat_fast_path(tmp_path: Path) -> None:
    """Simple greeting skips planning/tools and uses qwen3.5:4b directly."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    fake_agent = MagicMock()
    fake_agent.run = AsyncMock(
        return_value=SimpleNamespace(output="Hello! How can I help you today?")
    )

    with patch.object(harness, "build_agent", return_value=fake_agent) as mock_build:
        result = await harness.run_task(TaskRequest(prompt="hello", mode="auto"))

    assert result.status == "completed"
    assert result.intent == "chat"
    assert result.tool_calls == []
    assert result.models_used == ["qwen3.5:4b"]
    assert result.final_output == "Hello! How can I help you today?"
    assert result.external_calls == 0

    # Verify build_agent was called with no tools for fast-path chat
    _, kwargs = mock_build.call_args
    assert kwargs["tools"] == []

    # Verify session persisted both user & assistant messages
    session = repo.get_session(result.session_id)
    assert session is not None
    assert len(session.messages) == 2
    assert session.messages[0].content == "hello"
    assert session.messages[1].intent == "chat"


@pytest.mark.asyncio
async def test_workbench_harness_plan_mode_equips_readonly_tools(tmp_path: Path) -> None:
    """Plan mode equips only read-only tools (no sandbox_exec or generate_document)."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    fake_agent = MagicMock()
    fake_agent.run = AsyncMock(
        return_value=SimpleNamespace(output="Read-only architectural plan.")
    )

    with patch.object(harness, "build_agent", return_value=fake_agent) as mock_build:
        result = await harness.run_task(
            TaskRequest(prompt="Analyze the SOP architecture", mode="plan")
        )

    assert result.status == "completed"
    assert result.intent == "agent"
    assert result.mode == "plan"
    _, kwargs = mock_build.call_args
    tool_names = [fn.__name__ for fn in kwargs["tools"]]
    assert "rag_search_tool" in tool_names
    assert "sandbox_exec_tool" not in tool_names
    assert "generate_document_tool" not in tool_names


def test_tasks_stream_hello_emits_no_tool_calls(client: TestClient, tmp_path: Path) -> None:
    """POST /api/v1/tasks/stream for 'hello' emits session_started and task_completed only."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = get_workbench_harness()
    fake_agent = MagicMock()
    fake_agent.run = AsyncMock(return_value=SimpleNamespace(output="Hi there!"))

    with (
        patch(
            "app.modules.planner.service.harness_service.get_session_repository",
            return_value=repo,
        ),
        patch.object(harness, "build_agent", return_value=fake_agent),
    ):
        response = client.post(
            "/api/v1/tasks/stream",
            json={"prompt": "hello", "mode": "auto"},
        )

    assert response.status_code == 200
    body = response.text
    assert "event: session_started" in body
    assert "event: task_completed" in body
    assert "event: tool_call" not in body
    assert "event: step_planned" not in body


def test_sessions_crud_endpoints(client: TestClient, tmp_path: Path) -> None:
    """GET/POST/DELETE /api/v1/sessions manage lightweight SQLite sessions."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")

    with (
        patch(
            "app.modules.planner.api.routes.get_session_repository",
            return_value=repo,
        ),
    ):
        created = client.post(
            "/api/v1/sessions",
            json={"title": "Test Session", "mode": "build"},
        )
        assert created.status_code == 201
        session_id = created.json()["id"]

        listed = client.get("/api/v1/sessions")
        assert listed.status_code == 200
        assert len(listed.json()) == 1

        detail = client.get(f"/api/v1/sessions/{session_id}")
        assert detail.status_code == 200
        assert detail.json()["title"] == "Test Session"

        deleted = client.delete(f"/api/v1/sessions/{session_id}")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True


def test_thinking_toggle_controls_qwen3_reasoning_settings() -> None:
    """Disables reasoning_effort when thinking=False and leaves default when thinking=True."""
    from app.modules.planner.service.harness_service import _build_openai_model

    req_off = TaskRequest(prompt="Quick answer")
    req_on = TaskRequest(prompt="Deep reasoning", thinking=True)
    assert req_off.thinking is False
    assert req_on.thinking is True

    model_off = _build_openai_model("qwen3.5:4b", "http://127.0.0.1:11434/v1", thinking=False)
    model_on = _build_openai_model("qwen3.5:4b", "http://127.0.0.1:11434/v1", thinking=True)

    settings_off = getattr(model_off, "settings", None) or {}
    settings_on = getattr(model_on, "settings", None) or {}
    assert settings_off.get("openai_reasoning_effort") == "none"
    assert settings_off.get("max_tokens") == 4096
    assert "openai_reasoning_effort" not in settings_on
    assert settings_on.get("max_tokens") == 4096


@pytest.mark.asyncio
async def test_auto_mode_fallback_preserves_progress(tmp_path: Path) -> None:
    """When qwen3.5:9b fails mid-turn, Auto mode falls back to qwen3.5:4b with progress."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    seen_prompts: list[tuple[str, str]] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        seen_prompts.append((model_id, prompt))
        if model_id == "qwen3.5:9b":
            if tools:
                list_tool = next(t for t in tools if t.__name__ == "list_directory_tool")
                await list_tool(folder_path=".")  # simulate partial completed tool work
            raise RuntimeError("Simulated 9b timeout")
        return "Completed after fallback."

    with patch.object(harness, "run_agent_prompt", side_effect=_fake_run):
        result = await harness.run_task(
            TaskRequest(
                prompt="Create an architecture roadmap for the workspace",
                mode="auto",
                workspace_path=str(tmp_path),
            )
        )

    assert result.status == "completed"
    assert result.models_used == ["qwen3.5:9b", "qwen3.5:4b"]
    assert len(result.tool_calls) == 1
    assert "Completed steps before model switch" in seen_prompts[1][1]
    assert result.final_output == "Completed after fallback."


@pytest.mark.asyncio
async def test_rolling_session_memory_compacts_older_turns(tmp_path: Path) -> None:
    """Sessions with >6 messages persist a rolling context_summary and keep prompts lean."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    session = repo.create_session(title="Long Chat", mode="auto")
    for idx in range(4):
        repo.append_message(session.id, "user", f"Turn {idx} requirement: code ALPHA-{idx}")
        repo.append_message(session.id, "assistant", f"Turn {idx} completed.")

    harness = WorkbenchHarness(session_repo=repo)
    captured_prompts: list[str] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        captured_prompts.append(prompt)
        return "Summary confirmed."

    with patch.object(harness, "run_agent_prompt", side_effect=_fake_run):
        result = await harness.run_task(
            TaskRequest(
                prompt="What was the earliest requirement?",
                session_id=session.id,
                mode="chat",
            )
        )

    assert result.status == "completed"
    stored_summary = repo.get_context_summary(session.id)
    assert "ALPHA-0" in stored_summary
    assert "Earlier session memory:" in captured_prompts[0]
    assert "ALPHA-0" in captured_prompts[0]


def test_compact_in_turn_history_bounds_context() -> None:
    """In-turn history compaction keeps older tool loops safely under 8192 tokens."""
    from pydantic_ai.messages import (
        ModelRequest,
        ModelResponse,
        TextPart,
        ToolCallPart,
        ToolReturnPart,
        UserPromptPart,
    )

    from app.modules.planner.service.harness_service import (
        _compact_in_turn_history,
        _estimate_message_chars,
    )

    messages: list[object] = [ModelRequest(parts=[UserPromptPart(content="Inspect D:\\company")])]
    for idx in range(12):
        call_id = f"call_{idx}"
        messages.append(
            ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="read_file_tool",
                        args={"file_path": f"f{idx}.py"},
                        tool_call_id=call_id,
                    )
                ]
            )
        )
        messages.append(
            ModelRequest(
                parts=[
                    ToolReturnPart(
                        tool_name="read_file_tool",
                        content=("X" * 8000) + f"_END_{idx}",
                        tool_call_id=call_id,
                    )
                ]
            )
        )
    messages.append(ModelResponse(parts=[TextPart(content="Latest step")]))

    original_chars = sum(_estimate_message_chars(m) for m in messages)
    compacted = _compact_in_turn_history(messages)
    total_chars = sum(_estimate_message_chars(m) for m in compacted)
    assert total_chars <= 9_500
    assert total_chars < original_chars
    assert "Inspect" in str(compacted[0].parts[0].content)
    assert "[compacted]" in str(compacted[2].parts[0].content)


@pytest.mark.asyncio
async def test_request_limit_exceeded_synthesizes_cleanly(tmp_path: Path) -> None:
    """When UsageLimitExceeded hits mid-run, SessionLoop synthesizes from gathered progress."""
    from pydantic_ai.exceptions import UsageLimitExceeded

    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    seen_tools_len: list[int] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        seen_tools_len.append(len(tools or []))
        if tools:
            list_tool = next(t for t in tools if t.__name__ == "list_directory_tool")
            await list_tool(folder_path=".")
            raise UsageLimitExceeded("The next request would exceed the request_limit of 64.")
        assert "Tool findings gathered so far" in prompt
        return "Synthesized answer from gathered workspace files."

    with patch.object(harness, "run_agent_prompt", side_effect=_fake_run):
        result = await harness.run_task(
            TaskRequest(
                prompt="Inspect all files in workspace",
                mode="auto",
                workspace_path=str(tmp_path),
            )
        )

    assert result.status == "completed"
    assert seen_tools_len[0] > 0
    assert seen_tools_len[1] == 0
    assert len(result.tool_calls) == 1
    assert result.final_output == "Synthesized answer from gathered workspace files."


def test_classifier_routes_session_recall_to_agent() -> None:
    """Session recall prompts route to agent mode so search_session_history_tool is equipped."""
    intent, _ = classify_task("What did I tell you in our earlier conversation?", mode="auto")
    assert intent == "agent"


def test_session_loop_switches_models_by_task() -> None:
    """SessionLoop routes chat->4b, tool-free coding->coder:7b, and coding/research agent->9b."""
    harness = WorkbenchHarness()
    loop = harness._session_loop

    chat_decision = loop._select_model("hello there", "chat", "routing", has_file=False)
    assert chat_decision.model_id == "qwen3.5:4b"

    coder_chat_decision = loop._select_model(
        "Write a Python FastAPI endpoint", "chat", "routing", has_file=False
    )
    assert coder_chat_decision.model_id == "qwen2.5-coder:7b"

    coding_agent_decision = loop._select_model(
        "Refactor this Python file in workspace", "agent", "coding", has_file=False
    )
    assert coding_agent_decision.model_id == "qwen3.5:9b"

    research_agent_decision = loop._select_model(
        "Research and analyze the codebase architecture", "agent", "routing", has_file=False
    )
    assert research_agent_decision.model_id == "qwen3.5:9b"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_workbench_harness_live_ollama_qwen3() -> None:
    """Integration test running WorkbenchHarness SessionLoop against live Ollama qwen3.5:4b."""
    harness = WorkbenchHarness()
    result = await harness.run_task(
        TaskRequest(
            prompt="Reply with a short confirmation that local inference is active.",
            mode="chat",
            max_steps=2,
        )
    )

    assert result.status == "completed"
    assert result.final_output.strip()
    assert "qwen3.5:4b" in result.models_used
    assert result.external_calls == 0
