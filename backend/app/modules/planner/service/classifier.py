"""Fast intent and task-type classifier for the Workbench session harness."""

from __future__ import annotations

import re

from app.modules.planner.schemas.planner_schema import AgentMode, IntentKind
from app.modules.router.schemas.router_schema import RouteRequest
from app.modules.router.service.router_service import get_router_service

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
    # Planning / analysis / summarization / embeddings
    "plan",
    "roadmap",
    "architecture",
    "strategy",
    "step-by-step",
    "workflow",
    "milestone",
    "analyze",
    "analysis",
    "summarize",
    "summary",
    "tl;dr",
    "tldr",
    "embed",
    "embedding",
    "vector",
    # Workspace / folder / file operations
    "folder",
    "directory",
    "workspace",
    "list files",
    "read file",
    "edit file",
    "write file",
    "create file",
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


def _has_agent_signal(prompt: str) -> bool:
    """Return True if *prompt* contains tool, file, coding, RAG, or document signals."""
    normalized = prompt.lower()
    if _FILE_PATH_PATTERN.search(prompt):
        return True
    return any(keyword in normalized for keyword in _AGENT_KEYWORDS)


def _is_fast_conversational(prompt: str) -> bool:
    """Return True for greetings or short non-tool conversational prompts."""
    stripped = " ".join(prompt.strip().lower().split()).rstrip("?!.,;:")
    if not stripped:
        return True
    if stripped in _CONVERSATIONAL_EXACT:
        return True
    if _has_agent_signal(prompt):
        return False
    if any(stripped.startswith(prefix) for prefix in _CONVERSATIONAL_PREFIXES):
        return True
    # Very short non-tool questions (<= 8 words) route directly to fast chat.
    return len(stripped.split()) <= 8


def classify_task(
    prompt: str,
    mode: AgentMode,
    has_file: bool = False,
    has_workspace: bool = False,
) -> tuple[IntentKind, str]:
    """Classify a prompt into ``(intent, task_type)`` for the session harness.

    Args:
        prompt: User prompt text.
        mode: Requested execution mode (``auto``, ``chat``, ``build``, ``plan``).
        has_file: Whether an attached local file path is present.

    Returns:
        Tuple of ``(intent, task_type)`` where ``intent`` is ``"chat"`` or ``"agent"``.
    """
    if mode == "chat":
        return ("chat", "routing")

    router = get_router_service()

    if mode in ("build", "plan") or has_file or has_workspace:
        task_type, _ = router.classify_task(RouteRequest(prompt=prompt, has_image=has_file))
        if mode == "plan" and task_type == "routing":
            task_type = "planning"
        return ("agent", task_type)

    # mode == "auto"
    if _is_fast_conversational(prompt):
        return ("chat", "routing")

    if _has_agent_signal(prompt):
        task_type, _ = router.classify_task(RouteRequest(prompt=prompt, has_image=False))
        if task_type == "routing":
            normalized = prompt.lower()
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
            if any(kw in normalized for kw in doc_or_analysis_kws):
                task_type = "planning"
        return ("agent", task_type)

    return ("chat", "routing")
