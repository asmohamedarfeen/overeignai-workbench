"""Fast intent and task-type classifier for the Workbench session harness."""

from __future__ import annotations

import re
from pathlib import Path

from app.modules.planner.schemas.planner_schema import AgentMode, IntentKind
from app.modules.router.schemas.router_schema import RouteRequest
from app.modules.router.service.router_service import get_router_service, matches_keyword

_IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
)

_IMAGE_SIGNAL_KEYWORDS: tuple[str, ...] = (
    "image",
    "ocr",
    "extract text",
    "read text",
    "scanned",
    "scan",
    "handwriting",
    "receipt",
    "invoice",
    "transcribe",
    "screenshot",
    "diagram",
    "photo",
    "picture",
    "chart",
    "visual",
    "schematic",
    "p&id",
    "blueprint",
    "inspection photo",
)

_CONVERSATIONAL_EXACT: frozenset[str] = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "yo",
        "good morning",
        "good afternoon",
        "good evening",
        "thanks",
        "thank you",
        "thx",
        "bye",
        "goodbye",
        "how are you",
        "who are you",
        "what are you",
        "what can you do",
        "help",
    }
)

_CONVERSATIONAL_PREFIXES: tuple[str, ...] = (
    "hi ",
    "hello ",
    "hey ",
    "good morning",
    "good afternoon",
    "good evening",
    "thanks ",
    "thank you ",
    "how are you",
    "who are you",
    "what can you do",
)

_AGENT_KEYWORDS: tuple[str, ...] = (
    # Coding / debugging / sandbox
    "code",
    "python",
    "typescript",
    "javascript",
    "fastapi",
    "react",
    "sql",
    "debug",
    "refactor",
    "function",
    "stack trace",
    "traceback",
    "unit test",
    "pytest",
    "dockerfile",
    "algorithm",
    "sandbox",
    "script",
    "bash",
    "execute",
    "compile",
    "implement",
    "bug",
    "fix",
    "patch",
    "endpoint",
    # RAG / Knowledge base / SOP / search
    "rag",
    "knowledge base",
    "sop",
    "search",
    "lookup",
    "policy",
    "manual",
    "procedure",
    "internal doc",
    "docs",
    "documentation",
    "find",
    "latest",
    # OCR
    "ocr",
    "extract text",
    "read text",
    "scanned",
    "handwriting",
    "receipt",
    "invoice",
    "transcribe",
    # Vision / diagram
    "image",
    "screenshot",
    "diagram",
    "photo",
    "picture",
    "chart",
    "visual",
    "schematic",
    "p&id",
    "blueprint",
    "inspection photo",
    # Document generation
    ".docx",
    ".pptx",
    ".xlsx",
    ".pdf",
    "docx",
    "pptx",
    "xlsx",
    "pdf",
    "report",
    "deliverable",
    "presentation",
    "spreadsheet",
    "slide deck",
    "generate document",
    "create document",
    # Planning / research / audit / review / build / verify
    "plan",
    "roadmap",
    "architecture",
    "strategy",
    "step-by-step",
    "workflow",
    "milestone",
    "analyze",
    "analysis",
    "research",
    "investigate",
    "deep dive",
    "audit",
    "review",
    "verify",
    "test",
    "check",
    "compare",
    "design",
    "build",
    "create",
    "calculate",
    "compute",
    "optimize",
    "benchmark",
    "evaluate",
    "summarize",
    "summary",
    "tl;dr",
    "tldr",
    "embed",
    "embedding",
    "vector",
    # Technical / explanation / quality signals
    "security",
    "performance",
    "error",
    "issue",
    "explain",
    "why does",
    "how does",
    # Workspace / folder / file / repo operations
    "folder",
    "directory",
    "workspace",
    "codebase",
    "repository",
    "repo",
    "project",
    "list files",
    "read file",
    "edit file",
    "write file",
    "create file",
    "tests",
    "run",
    "edit",
    "read",
    "show",
    "linter",
    "lint",
    "readme",
    "config",
    "git",
    "diff",
    "logs",
    # Session memory / recall
    "earlier conversation",
    "session history",
    "previous turn",
    "remember",
    "what did i",
)

_FILE_PATH_PATTERN = re.compile(
    r"(?:^|\s)(?:[A-Za-z]:[/\\][\w./\\-]+|/[\w./-]+|[\w.-]+\."
    r"(?:py|ts|tsx|js|pdf|png|jpg|jpeg|docx|pptx|xlsx|csv|json|yaml|yml|md))(?:\s|$)"
)


def is_image_path(file_path: str | None) -> bool:
    """Return True if *file_path* ends with a supported image extension."""
    if not file_path or not file_path.strip():
        return False
    return Path(file_path.strip()).suffix.lower() in _IMAGE_EXTENSIONS


def _has_agent_signal(prompt: str) -> bool:
    """Return True if *prompt* contains tool, file, coding, RAG, or document signals."""
    if _FILE_PATH_PATTERN.search(prompt):
        return True
    return any(matches_keyword(prompt, keyword) for keyword in _AGENT_KEYWORDS)


def _is_fast_conversational(prompt: str) -> bool:
    """Return True for greetings or very short non-task pleasantries."""
    stripped = " ".join(prompt.strip().lower().split()).rstrip("?!.,;:")
    if not stripped:
        return True
    if stripped in _CONVERSATIONAL_EXACT:
        return True
    if _has_agent_signal(prompt):
        return False
    if any(stripped.startswith(prefix) for prefix in _CONVERSATIONAL_PREFIXES):
        return True
    return len(stripped.split()) <= 3


def classify_task(
    prompt: str,
    mode: AgentMode,
    has_file: bool = False,
    has_workspace: bool = False,
    file_path: str | None = None,
) -> tuple[IntentKind, str]:
    """Classify a prompt into ``(intent, task_type)`` for the session harness.

    Args:
        prompt: User prompt text.
        mode: Requested execution mode (``auto``, ``chat``, ``build``, ``plan``).
        has_file: Whether an attached local file path is present.
        has_workspace: Whether a workspace folder path is attached.
        file_path: Optional path to the attached local file for image detection.

    Returns:
        Tuple of ``(intent, task_type)`` where ``intent`` is ``"chat"`` or ``"agent"``.
    """
    if mode == "chat":
        return ("chat", "routing")

    router = get_router_service()

    if file_path is not None and file_path.strip():
        has_image = is_image_path(file_path)
    elif has_file:
        has_image = any(matches_keyword(prompt, kw) for kw in _IMAGE_SIGNAL_KEYWORDS)
    else:
        has_image = False

    effective_has_file = has_file or bool(file_path and file_path.strip())

    if mode in ("build", "plan") or effective_has_file or has_workspace:
        task_type, _ = router.classify_task(RouteRequest(prompt=prompt, has_image=has_image))
        if file_path is not None and file_path.strip() and not has_image and task_type == "vision":
            task_type = "planning"
        if mode == "plan" and task_type == "routing":
            task_type = "planning"
        return ("agent", task_type)

    # mode == "auto"
    if _is_fast_conversational(prompt):
        return ("chat", "routing")

    if _has_agent_signal(prompt):
        task_type, _ = router.classify_task(RouteRequest(prompt=prompt, has_image=False))
        if task_type == "routing":
            doc_or_analysis_kws = (
                "report",
                "deliverable",
                "docx",
                "pptx",
                "xlsx",
                "pdf",
                "analyze",
                "analysis",
            )
            if any(matches_keyword(prompt, kw) for kw in doc_or_analysis_kws):
                task_type = "planning"
        return ("agent", task_type)

    return ("chat", "routing")
