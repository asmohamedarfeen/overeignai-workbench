"""Regression tests for attached-image vision routing, OCR fallback, and prompt contracts."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.modules.audit.service.audit_service import get_audit_service
from app.modules.planner.repository.session_repository import SessionRepository
from app.modules.planner.schemas.planner_schema import TaskRequest
from app.modules.planner.service.classifier import classify_task
from app.modules.planner.service.harness_service import (
    WorkbenchHarness,
    ocr_extract_tool,
    vision_analyze_tool,
)
from app.modules.planner.service.prompt_builder import (
    build_system_prompt,
    load_template,
)
from app.modules.router.schemas.router_schema import RouteRequest
from app.modules.router.service.router_service import ModelRouterService
from app.modules.vision_ocr.schemas.ocr_schema import (
    OCRResponse,
    OCRTextBlock,
    VisionAnalyzeResponse,
)
from app.modules.vision_ocr.service.ocr_service import is_low_signal_ocr_text
from app.modules.vision_ocr.service.vision_service import VisionService


def _make_synthetic_jpeg(color: str = "steelblue") -> bytes:
    """Create a small synthetic JPEG image in memory."""
    image = Image.new("RGB", (64, 64), color=color)
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    return buf.getvalue()


def test_classifier_routes_terse_image_query_to_vision() -> None:
    """Screenshot bug: 'what is it tell' with JPEG routes to ('agent', 'vision')."""
    intent, task_type = classify_task(
        "what is it tell",
        mode="auto",
        has_file=True,
        file_path="587799656_example.jpg",
    )
    assert intent == "agent"
    assert task_type == "vision"


@pytest.mark.parametrize(
    "prompt",
    [
        "what is it tell",
        "what is this",
        "describe",
        "explain",
        "",
        "   ",
    ],
)
def test_classifier_routes_untyped_terse_attachment_queries_to_vision(prompt: str) -> None:
    """Terse or empty prompts with has_file=True and no file_path assume visual inspection."""
    intent, task_type = classify_task(prompt, mode="auto", has_file=True)
    assert intent == "agent"
    assert task_type == "vision"


def test_classifier_keeps_non_image_untyped_attachment_out_of_vision() -> None:
    """Code/document hints with has_file=True and no file_path must not route to vision."""
    intent, task_type = classify_task(
        "Review this module for bugs",
        mode="auto",
        has_file=True,
    )
    assert intent == "agent"
    assert task_type != "vision"


def test_classifier_and_router_handle_embedded_attachment_context_headers() -> None:
    """Embedded OCR/Vision context headers route properly without hijacking to paddleocr."""
    empty_ocr_prompt = (
        "what is it tell\n\n[Attached OCR Context: 587799656_example.jpg]\n(No text detected)"
    )
    intent, task_type = classify_task(empty_ocr_prompt, mode="auto")
    assert intent == "agent"
    assert task_type == "vision"

    vision_ctx_prompt = (
        "what is it tell\n\n"
        "[Attached Vision Context (qwen3.5:9b): 587799656_example.jpg]\n"
        "A blue ceramic mug on a wooden desk."
    )
    intent_v, task_v = classify_task(vision_ctx_prompt, mode="auto")
    assert intent_v == "agent"
    assert task_v == "vision"

    router = ModelRouterService()
    ocr_header_decision = router.select_model(
        RouteRequest(prompt=empty_ocr_prompt, has_image=True)
    )
    assert ocr_header_decision.model_id == "qwen3.5:9b"
    assert ocr_header_decision.task_type == "vision"

    # Explicit OCR instruction still selects paddleocr.
    explicit_ocr = router.select_model(
        RouteRequest(prompt="Extract text from this scanned invoice.", has_image=True)
    )
    assert explicit_ocr.model_id == "paddleocr"
    assert explicit_ocr.task_type == "ocr"


def test_session_loop_selects_qwen9b_for_terse_image_query() -> None:
    """SessionLoop sends terse image query ('what is it tell') directly to qwen3.5:9b."""
    harness = WorkbenchHarness()
    decision = harness._session_loop._select_model(
        "what is it tell",
        "agent",
        "vision",
        has_file=True,
    )
    assert decision.model_id == "qwen3.5:9b"
    assert decision.task_type == "vision"


def test_is_low_signal_ocr_text_cases() -> None:
    """is_low_signal_ocr_text detects empty, placeholder, tiny, and low-confidence OCR output."""
    assert is_low_signal_ocr_text("") is True
    assert is_low_signal_ocr_text("   \n\t  ") is True
    assert is_low_signal_ocr_text(None) is True
    assert is_low_signal_ocr_text("(No text detected)") is True
    assert is_low_signal_ocr_text("no text detected") is True
    assert is_low_signal_ocr_text("(no text detected in document by paddleocr)") is True
    assert is_low_signal_ocr_text(".") is True
    assert is_low_signal_ocr_text("ab") is True
    assert is_low_signal_ocr_text(
        "x1a2",
        blocks=[OCRTextBlock(text="x1a2", confidence=0.2)],
    ) is True

    # Legitimate readable text must not trigger fallback.
    assert is_low_signal_ocr_text("VALVE PV-104B") is False
    assert is_low_signal_ocr_text(
        "PV104B",
        blocks=[OCRTextBlock(text="PV104B", confidence=0.92)],
    ) is False
    assert is_low_signal_ocr_text(
        "Pressure relief valve maintenance record",
        blocks=[OCRTextBlock(text="Pressure relief valve maintenance record", confidence=0.3)],
    ) is False


def test_prompt_templates_forbid_unsolicited_bios_and_mode_pitches() -> None:
    """qwen_fast, qwen_orchestrator, and qwen_vision enforce direct image answers."""
    qwen_fast = load_template("models", "qwen_fast")
    qwen_fast_lower = qwen_fast.lower()
    assert "never volunteer a self-introduction" in qwen_fast_lower
    assert "what i can do / cannot do" in qwen_fast_lower
    assert "plan vs. build mode" in qwen_fast_lower
    assert "vision_analyze_tool" in qwen_fast

    qwen_orch = load_template("models", "qwen_orchestrator")
    qwen_orch_lower = qwen_orch.lower()
    assert "never volunteer a self-introduction" in qwen_orch_lower
    assert "plan vs. build mode" in qwen_orch_lower
    assert "vision_analyze_tool" in qwen_orch

    qwen_vision = load_template("models", "qwen_vision")
    qwen_vision_lower = qwen_vision.lower()
    assert "overview" in qwen_vision_lower
    assert "never volunteer assistant self-introductions" in qwen_vision_lower
    assert "whether the user wants visual analysis" in qwen_vision_lower
    assert "none visible" in qwen_vision_lower
    assert "none observed" in qwen_vision_lower


def test_prompt_builder_injects_vision_guidance_conditionally() -> None:
    """build_system_prompt injects vision_analyze_tool guidance only when appropriate."""
    ocr_prompt = build_system_prompt(
        model_id="qwen3.5:9b",
        profile="build",
        tool_names=("ocr_extract_tool", "vision_analyze_tool"),
        task_type="ocr",
    )
    assert "vision_analyze_tool" in ocr_prompt
    assert "call `vision_analyze_tool` immediately" in ocr_prompt

    routing_with_image = build_system_prompt(
        model_id="qwen3.5:9b",
        profile="build",
        tool_names=("ocr_extract_tool", "vision_analyze_tool"),
        file_path="photo.jpg",
        task_type="routing",
    )
    assert "Task focus (vision):" in routing_with_image

    chat_with_image = build_system_prompt(
        model_id="qwen3.5:4b",
        profile="chat",
        tool_names=("vision_analyze_tool",),
        file_path="photo.jpg",
        task_type="routing",
    )
    assert "Task focus (vision):" not in chat_with_image

    no_vision_tool = build_system_prompt(
        model_id="qwen3.5:9b",
        profile="build",
        tool_names=("ocr_extract_tool",),
        file_path="photo.jpg",
        task_type="routing",
    )
    assert "Task focus (vision):" not in no_vision_tool


@pytest.mark.asyncio
async def test_ocr_extract_tool_falls_back_to_vision_on_empty_image_ocr(tmp_path: Path) -> None:
    """Empty OCR on an image falls back to qwen3.5:9b and records models_used + model_switched."""
    img_path = tmp_path / "587799656_photo.jpg"
    img_path.write_bytes(_make_synthetic_jpeg())

    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    mock_ocr = MagicMock()
    mock_ocr.extract_from_path.return_value = OCRResponse(text="", blocks=[], engine="paddleocr")

    mock_vision = MagicMock()
    mock_vision.analyze_image = AsyncMock(
        return_value=VisionAnalyzeResponse(
            model="qwen3.5:9b",
            analysis="A solid steel-blue square image with no visible text.",
            image_filename=img_path.name,
        )
    )

    events = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        ocr_tool = next(t for t in (tools or []) if t.__name__ == "ocr_extract_tool")
        tool_output = await ocr_tool(file_path=str(img_path))
        assert "A solid steel-blue square image" in tool_output
        assert "let me know" not in tool_output.lower()
        return tool_output

    audit_service = get_audit_service()
    with (
        patch("app.modules.planner.service.harness_service.get_ocr_service", return_value=mock_ocr),
        patch(
            "app.modules.planner.service.harness_service.get_vision_service",
            return_value=mock_vision,
        ),
        patch.object(harness, "run_agent_prompt", side_effect=_fake_run),
        patch.object(audit_service, "record_event", wraps=audit_service.record_event) as mock_audit,
    ):
        async for ev in harness.stream_task(
            TaskRequest(
                prompt="what is it tell",
                mode="build",
                file_path=str(img_path),
                workspace_path=str(tmp_path),
            )
        ):
            events.append(ev)

    mock_vision.analyze_image.assert_awaited_once()
    call_kwargs = mock_vision.analyze_image.call_args.kwargs
    assert call_kwargs["prompt"] == "what is it tell"
    assert call_kwargs["filename"] == img_path.name

    switched = [ev for ev in events if ev.event == "model_switched"]
    assert any(
        ev.data["from_model"] == "paddleocr" and ev.data["to_model"] == "qwen3.5:9b"
        for ev in switched
    )

    completed = next(ev for ev in events if ev.event == "task_completed")
    assert "paddleocr" in completed.data["models_used"]
    assert "qwen3.5:9b" in completed.data["models_used"]
    assert "A solid steel-blue square image" in completed.data["final_output"]

    fallback_audits = [
        call.kwargs
        for call in mock_audit.call_args_list
        if call.kwargs.get("action") == "vision_fallback_after_ocr"
    ]
    assert len(fallback_audits) == 1
    assert fallback_audits[0]["status"] == "success"
    assert fallback_audits[0]["details"]["vision_model"] == "qwen3.5:9b"


@pytest.mark.asyncio
async def test_ocr_extract_tool_handles_vision_fallback_error_honestly(tmp_path: Path) -> None:
    """When vision fallback fails, return an honest error without canned bio/permission copy."""
    img_path = tmp_path / "noisy.png"
    img_path.write_bytes(_make_synthetic_jpeg())

    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    mock_ocr = MagicMock()
    mock_ocr.extract_from_path.return_value = OCRResponse(
        text="..",
        blocks=[OCRTextBlock(text="..", confidence=0.15)],
        engine="paddleocr",
    )

    mock_vision = MagicMock()
    mock_vision.analyze_image = AsyncMock(side_effect=RuntimeError("Ollama vision timed out"))

    captured_outputs: list[str] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        ocr_tool = next(t for t in (tools or []) if t.__name__ == "ocr_extract_tool")
        out = await ocr_tool(file_path=str(img_path))
        captured_outputs.append(out)
        return out

    audit_service = get_audit_service()
    with (
        patch("app.modules.planner.service.harness_service.get_ocr_service", return_value=mock_ocr),
        patch(
            "app.modules.planner.service.harness_service.get_vision_service",
            return_value=mock_vision,
        ),
        patch.object(harness, "run_agent_prompt", side_effect=_fake_run),
        patch.object(audit_service, "record_event", wraps=audit_service.record_event) as mock_audit,
    ):
        result = await harness.run_task(
            TaskRequest(
                prompt="what is it tell",
                mode="build",
                file_path=str(img_path),
                workspace_path=str(tmp_path),
            )
        )

    assert len(captured_outputs) == 1
    msg = captured_outputs[0]
    assert "PaddleOCR detected no readable text" in msg
    assert "Ollama vision timed out" in msg
    assert "analyze it visually" not in msg.lower()
    assert "let me know" not in msg.lower()
    assert result.status == "completed"

    fallback_audits = [
        call.kwargs
        for call in mock_audit.call_args_list
        if call.kwargs.get("action") == "vision_fallback_after_ocr"
    ]
    assert len(fallback_audits) == 1
    assert fallback_audits[0]["status"] == "error"
    assert "Ollama vision timed out" in fallback_audits[0]["details"]["error"]


@pytest.mark.asyncio
async def test_ocr_extract_tool_does_not_call_vision_for_pdf_or_readable_image(
    tmp_path: Path,
) -> None:
    """Empty PDF OCR skips vision fallback; readable image OCR returns text directly."""
    pdf_path = tmp_path / "blank.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n%%EOF")

    img_path = tmp_path / "invoice.jpg"
    img_path.write_bytes(_make_synthetic_jpeg())

    mock_vision = MagicMock()
    mock_vision.analyze_image = AsyncMock()

    mock_ocr = MagicMock()
    mock_ocr.extract_from_path.side_effect = [
        OCRResponse(text="", blocks=[], engine="paddleocr"),
        OCRResponse(
            text="INVOICE #12345 TOTAL $99.00",
            blocks=[OCRTextBlock(text="INVOICE #12345 TOTAL $99.00", confidence=0.98)],
            engine="paddleocr",
        ),
    ]

    with (
        patch("app.modules.planner.service.harness_service.get_ocr_service", return_value=mock_ocr),
        patch(
            "app.modules.planner.service.harness_service.get_vision_service",
            return_value=mock_vision,
        ),
    ):
        pdf_out = await ocr_extract_tool(str(pdf_path))
        img_out = await ocr_extract_tool(str(img_path))

    assert "no text detected in document" in pdf_out.lower()
    assert img_out == "INVOICE #12345 TOTAL $99.00"
    mock_vision.analyze_image.assert_not_awaited()


@pytest.mark.asyncio
async def test_vision_analyze_tool_records_model_and_emits_switch(tmp_path: Path) -> None:
    """vision_analyze_tool records qwen3.5:9b and emits model_switched when active model differs."""
    img_path = tmp_path / "diagram.jpg"
    img_path.write_bytes(_make_synthetic_jpeg())

    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    mock_vision = MagicMock()
    mock_vision.analyze_image = AsyncMock(
        return_value=VisionAnalyzeResponse(
            model="qwen3.5:9b",
            analysis="Diagram shows valve PV-104B connected to pump P-101.",
            image_filename=img_path.name,
        )
    )

    events = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        # Force a different active_model_id via the delegation context to test switch emission.
        from app.modules.planner.service.harness_service import _active_delegation_ctx

        ctx = _active_delegation_ctx.get()
        assert ctx is not None
        ctx["active_model_id"] = "qwen3.5:4b"
        out = await vision_analyze_tool(str(img_path), prompt="what is it tell")
        assert "PV-104B" in out
        return out

    with (
        patch(
            "app.modules.planner.service.harness_service.get_vision_service",
            return_value=mock_vision,
        ),
        patch.object(harness, "run_agent_prompt", side_effect=_fake_run),
    ):
        async for ev in harness.stream_task(
            TaskRequest(
                prompt="what is it tell",
                mode="build",
                file_path=str(img_path),
                workspace_path=str(tmp_path),
            )
        ):
            events.append(ev)

    switched = [ev for ev in events if ev.event == "model_switched"]
    assert any(
        ev.data["from_model"] == "qwen3.5:4b" and ev.data["to_model"] == "qwen3.5:9b"
        for ev in switched
    )
    completed = next(ev for ev in events if ev.event == "task_completed")
    assert "qwen3.5:9b" in completed.data["models_used"]


def test_vision_service_rejects_empty_analysis_and_supports_tiff() -> None:
    """VisionService._extract_analysis raises ValueError on blank output; TIFF MIME resolves."""
    with pytest.raises(ValueError, match="empty"):
        VisionService._extract_analysis(
            {"choices": [{"message": {"content": "   "}}]}
        )

    assert VisionService._resolve_mime_type("scan.tif", None) == "image/tiff"
    assert VisionService._resolve_mime_type("scan.TIFF", None) == "image/tiff"


def test_qwen25vl_registered_in_router_models_endpoint(client: TestClient) -> None:
    """GET /api/v1/router/models exposes qwen2.5vl:3b with vision_fast metadata."""
    response = client.get("/api/v1/router/models")
    assert response.status_code == 200

    models = {item["id"]: item for item in response.json()}
    assert "qwen2.5vl:3b" in models
    fast_vl = models["qwen2.5vl:3b"]
    assert fast_vl["role"] == "vision_fast"
    assert fast_vl["ram_gb"] == pytest.approx(3.2)
    assert fast_vl["num_ctx"] == 8192
    assert fast_vl["supports_tools"] is False
    assert fast_vl["prompt_template"] == "qwen_vision"
    assert fast_vl["temperature"] == pytest.approx(0.2)
    assert {"vision", "inspection_photo", "image_ocr"} <= set(fast_vl["capabilities"])


def test_router_get_fast_vision_model_id_keeps_default_vision_on_9b() -> None:
    """get_fast_vision_model_id returns qwen2.5vl:3b while default vision stays qwen3.5:9b."""
    router = ModelRouterService()
    assert router.get_fast_vision_model_id() == "qwen2.5vl:3b"

    decision = router.select_model(
        RouteRequest(prompt="Inspect this P&ID diagram for valve labels.", has_image=True)
    )
    assert decision.model_id == "qwen3.5:9b"
    assert decision.task_type == "vision"


@pytest.mark.asyncio
async def test_vision_service_uses_qwen25vl_registry_config_and_omits_reasoning_effort() -> None:
    """Explicit model='qwen2.5vl:3b' sends num_ctx=8192, temp=0.2, and no reasoning_effort."""
    jpeg_bytes = _make_synthetic_jpeg("navy")
    captured_payload: dict[str, object] = {}

    mock_response = MagicMock()
    mock_response.raise_for_status.return_value = None
    mock_response.json.return_value = {
        "model": "qwen2.5vl:3b",
        "choices": [{"message": {"content": "Solid navy square."}}],
    }

    async def _fake_post(url: str, json: dict[str, object]) -> MagicMock:
        captured_payload.update(json)
        return mock_response

    mock_client = AsyncMock()
    mock_client.post.side_effect = _fake_post
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None

    service = VisionService()
    with patch(
        "app.modules.vision_ocr.service.vision_service.httpx.AsyncClient",
        return_value=mock_client,
    ):
        result = await service.analyze_image(
            image_bytes=jpeg_bytes,
            prompt="What color is this image?",
            filename="navy.jpg",
            model="qwen2.5vl:3b",
        )

    assert result.model == "qwen2.5vl:3b"
    assert result.analysis == "Solid navy square."
    assert captured_payload["model"] == "qwen2.5vl:3b"
    assert captured_payload["options"] == {"num_ctx": 8192}
    assert captured_payload["temperature"] == pytest.approx(0.2)
    assert "reasoning_effort" not in captured_payload


@pytest.mark.asyncio
async def test_vision_analyze_tool_use_fast_model_switches_to_qwen25vl(tmp_path: Path) -> None:
    """vision_analyze_tool(use_fast_model=True) invokes qwen2.5vl:3b with role='vision_fast'."""
    img_path = tmp_path / "snap.jpg"
    img_path.write_bytes(_make_synthetic_jpeg("teal"))

    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    mock_vision = MagicMock()
    mock_vision.analyze_image = AsyncMock(
        return_value=VisionAnalyzeResponse(
            model="qwen2.5vl:3b",
            analysis="A solid teal square.",
            image_filename=img_path.name,
        )
    )

    events = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        out = await vision_analyze_tool(
            str(img_path),
            prompt="what is it tell",
            use_fast_model=True,
        )
        assert "teal square" in out
        return out

    with (
        patch(
            "app.modules.planner.service.harness_service.get_vision_service",
            return_value=mock_vision,
        ),
        patch.object(harness, "run_agent_prompt", side_effect=_fake_run),
    ):
        async for ev in harness.stream_task(
            TaskRequest(
                prompt="what is it tell",
                mode="build",
                file_path=str(img_path),
                workspace_path=str(tmp_path),
            )
        ):
            events.append(ev)

    assert mock_vision.analyze_image.await_args.kwargs["model"] == "qwen2.5vl:3b"
    switched = [ev for ev in events if ev.event == "model_switched"]
    assert any(
        ev.data["from_model"] == "qwen3.5:9b"
        and ev.data["to_model"] == "qwen2.5vl:3b"
        and ev.data["role"] == "vision_fast"
        for ev in switched
    )
    completed = next(ev for ev in events if ev.event == "task_completed")
    assert "qwen2.5vl:3b" in completed.data["models_used"]


@pytest.mark.asyncio
async def test_precomputed_vision_context_uses_synthesis_without_tools(tmp_path: Path) -> None:
    """Precomputed vision context with auto-filled prompt skips 14-tool EXPLORE loops."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    seen_calls: list[tuple[str, int]] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        seen_calls.append((model_id, len(tools or [])))
        return "This photo shows a blue ceramic mug on a wooden desk."

    vision_prompt = (
        "Analyze attached file (587799656_test.jpg)\n\n"
        "[Attached Vision Context (qwen3.5:9b): 587799656_test.jpg]\n"
        "A blue ceramic mug on a wooden desk."
    )
    events = []
    with patch.object(harness, "run_agent_prompt", side_effect=_fake_run):
        async for ev in harness.stream_task(TaskRequest(prompt=vision_prompt, mode="auto")):
            events.append(ev)

    started = next(ev for ev in events if ev.event == "session_started")
    assert started.data["profile"] == "synthesis"
    assert started.data["model_id"] == "qwen3.5:9b"
    assert seen_calls == [("qwen3.5:9b", 0)]

    completed = next(ev for ev in events if ev.event == "task_completed")
    assert completed.data["status"] == "completed"
    assert "blue ceramic mug" in completed.data["final_output"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user_prefix", "mode", "use_workspace"),
    [
        ("Create a report.docx from this", "auto", False),
        ("Analyze this image", "build", False),
        ("Analyze this image", "auto", True),
    ],
)
async def test_precomputed_vision_context_keeps_tools_when_followup_needs_tools(
    tmp_path: Path,
    user_prefix: str,
    mode: str,
    use_workspace: bool,
) -> None:
    """Explicit tool followups, build mode, or workspace_path keep tools equipped."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)
    seen_tool_counts: list[int] = []

    async def _fake_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        seen_tool_counts.append(len(tools or []))
        return "Done with tools."

    prompt = (
        f"{user_prefix}\n\n"
        "[Attached Vision Context (qwen3.5:9b): 587799656_test.jpg]\n"
        "Equipment tag PV-104B."
    )
    with patch.object(harness, "run_agent_prompt", side_effect=_fake_run):
        result = await harness.run_task(
            TaskRequest(
                prompt=prompt,
                mode=mode,  # type: ignore[arg-type]
                workspace_path=str(tmp_path) if use_workspace else None,
            )
        )

    assert result.status == "completed"
    assert seen_tool_counts and seen_tool_counts[0] > 0


@pytest.mark.asyncio
async def test_empty_final_output_marks_task_failed_with_honest_message(tmp_path: Path) -> None:
    """Blank model output marks status='failed' instead of persisting empty completed text."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    harness = WorkbenchHarness(session_repo=repo)

    async def _fake_empty_run(
        model_id: str,
        prompt: str,
        tools: list[object] | None = None,
        system_prompt: str | None = None,
        thinking: bool = False,
        max_steps: int = 6,
    ) -> str:
        return "   \n  "

    vision_prompt = (
        "Analyze attached file (587799656_test.jpg)\n\n"
        "[Attached Vision Context (qwen3.5:9b): 587799656_test.jpg]\n"
        "A street scene at dusk."
    )
    with patch.object(harness, "run_agent_prompt", side_effect=_fake_empty_run):
        result = await harness.run_task(TaskRequest(prompt=vision_prompt, mode="auto"))

    assert result.status == "failed"
    assert "returned an empty response" in result.final_output.lower()
    assert "qwen3.5:9b" in result.final_output

    session = repo.get_session(result.session_id)
    assert session is not None
    assert session.messages[-1].status == "failed"
    assert "returned an empty response" in session.messages[-1].content.lower()


def test_tasks_stream_emits_task_error_on_unhandled_exception(client: TestClient) -> None:
    """POST /api/v1/tasks/stream emits event: task_error instead of dropping SSE silently."""
    from app.modules.planner.service.harness_service import get_workbench_harness

    async def _exploding_stream(_request: TaskRequest):
        if False:  # pragma: no cover
            yield None
        raise RuntimeError("Simulated stream crash")

    harness = get_workbench_harness()
    with patch.object(harness, "stream_task", side_effect=_exploding_stream):
        response = client.post(
            "/api/v1/tasks/stream",
            json={"prompt": "hello", "mode": "auto"},
        )

    assert response.status_code == 200
    assert "event: task_error" in response.text
    assert "Simulated stream crash" in response.text
