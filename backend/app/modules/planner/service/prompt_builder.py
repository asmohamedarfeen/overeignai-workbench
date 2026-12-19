"""OpenCode-inspired modular prompt builder for the Workbench agent harness."""

from __future__ import annotations

import platform
import re
from collections.abc import Sequence
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

PROMPTS_DIR: Path = Path(__file__).resolve().parent.parent / "prompts"

AgentProfile = Literal["chat", "build", "plan", "explore", "synthesis"]
TemplateCategory = Literal["models", "agents"]

TOOL_DESCRIPTIONS: dict[str, str] = {
    "rag_search_tool": "Search local hybrid RAG knowledge base (FAISS + BM25), SOPs, and manuals.",
    "sandbox_exec_tool": "Run Python or bash code in an isolated Docker --network=none sandbox.",
    "ocr_extract_tool": "Extract text from local images, scans, or PDFs using PaddleOCR.",
    "vision_analyze_tool": "Analyze local diagrams, P&IDs, schematics, or photos with qwen3.5:9b.",
    "generate_document_tool": (
        "Create downloadable .docx, .pptx, .xlsx, .md, or .json deliverables."
    ),
    "embed_text_tool": "Generate local vector embeddings via Ollama (nomic-embed-text).",
    "list_directory_tool": "List files and subdirectories in a local folder.",
    "read_file_tool": "Read a local text or code file with 1-based line numbers.",
    "search_files_tool": "Search for a text substring across files in a local folder.",
    "write_file_tool": "Create or overwrite a file inside the active workspace.",
    "edit_file_tool": "Replace exact text (no line-number prefixes) or a line range in a file.",
    "run_workspace_command_tool": (
        "Run local build, lint, or test commands in the active workspace."
    ),
    "search_session_history_tool": "Recall earlier messages and tool results from this session.",
    "delegate_coder_tool": (
        "Delegate code generation, refactoring, or patch drafting to qwen2.5-coder:7b (tool-free)."
    ),
}

_TASK_ADDENDA: dict[str, str] = {
    "coding": (
        "Task focus (coding): Gather exact target context first, prefer `delegate_coder_tool` "
        "when equipped for non-trivial code drafts, apply minimal edits, and verify with checks."
    ),
    "rag": (
        "Task focus (rag): Ground claims in `rag_search_tool` hits, cite exact document titles, "
        "and separate retrieved facts from inference."
    ),
    "sop": (
        "Task focus (sop): Cite exact SOP titles and section details from `rag_search_tool`; "
        "do not invent procedural steps."
    ),
    "ocr": (
        "Task focus (ocr): Run `ocr_extract_tool` on the exact attached file path before "
        "summarizing; mark illegible text explicitly. If the attachment is an image and OCR "
        "returns empty or minimal text while `vision_analyze_tool` is equipped, call "
        "`vision_analyze_tool` immediately instead of stopping or asking the user."
    ),
    "vision": (
        "Task focus (vision): Run `vision_analyze_tool` on the exact attached image path and "
        "answer the user's question directly from what is visible; never invent unreadable "
        "labels or values, volunteer a self-intro bio, or ask whether to analyze it visually."
    ),
    "documents": (
        "Task focus (documents): Verify required schema, sections, and source facts before "
        "calling `generate_document_tool`."
    ),
    "embeddings": (
        "Task focus (embeddings): Use `embed_text_tool` only when vector output is requested; "
        "report model name, dimensions, and count."
    ),
    "planning": (
        "Task focus (planning): Tie every proposed step to observed workspace files, contracts, "
        "and concrete verification checks."
    ),
    "summarization": (
        "Task focus (summarization): Preserve key figures, file paths, decisions, and open risks "
        "without fabricating omitted details."
    ),
}

_EXPLORE_SIGNALS_RE = re.compile(
    r"\b("
    r"research|investigate|deep\s+dive|audit|review|analyze|analyse|"
    r"compare|evaluate|benchmark|explain|explore|inspect|walk\s*through|"
    r"root\s+cause|how\s+does|why\s+does|architecture\s+review|code\s+review"
    r")\b",
    re.IGNORECASE,
)

_BUILD_ACTION_RE = re.compile(
    r"\b("
    r"write|edit|modify|update|refactor|implement|create|add|fix|patch|"
    r"delete|remove|generate|scaffold|rewrite|rename|replace|migrate|"
    r"convert|install|deploy|run|execute|build\s+(?:a|an|the|this|my)\b"
    r")\b",
    re.IGNORECASE,
)

_INSTRUCTION_CANDIDATES: tuple[str, ...] = ("AGENTS.md", "CONTEXT.md")
_IMAGE_EXTENSIONS: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")
_TRUNCATION_SUFFIX = "\n... [truncated]"


def _normalize_template_name(name: str) -> str:
    """Validate and normalize a template name without its optional .txt suffix."""
    cleaned = name.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned:
        raise FileNotFoundError(f"Invalid prompt template name: {name!r}")
    return cleaned[:-4] if cleaned.endswith(".txt") else cleaned


@lru_cache(maxsize=32)
def load_template(category: TemplateCategory, name: str) -> str:
    """Load and cache a prompt template from ``prompts/<category>/<name>.txt``."""
    stem = _normalize_template_name(name)
    path = PROMPTS_DIR / category / f"{stem}.txt"
    if not path.is_file():
        raise FileNotFoundError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8").strip()


def load_workspace_instructions(workspace_path: str | None, max_chars: int = 2000) -> str:
    """Load bounded ``AGENTS.md`` (or ``CONTEXT.md``) instructions from the workspace root."""
    if not workspace_path or not workspace_path.strip() or max_chars <= 0:
        return ""
    try:
        root = Path(workspace_path.strip()).expanduser().resolve()
        if not root.is_dir():
            return ""
        for filename in _INSTRUCTION_CANDIDATES:
            candidate = root / filename
            if candidate.is_file():
                text = candidate.read_text(encoding="utf-8", errors="replace").strip()
                if not text:
                    continue
                if len(text) <= max_chars:
                    return text
                if max_chars <= len(_TRUNCATION_SUFFIX):
                    return text[:max_chars]
                cut = max_chars - len(_TRUNCATION_SUFFIX)
                return text[:cut].rstrip() + _TRUNCATION_SUFFIX
    except OSError:
        return ""
    return ""


def resolve_model_template_name(
    model_id: str,
    registry_template: str | None = None,
) -> str:
    """Resolve the best model prompt template name for ``model_id``."""
    if registry_template:
        try:
            stem = _normalize_template_name(registry_template)
        except FileNotFoundError:
            stem = ""
        if stem and (PROMPTS_DIR / "models" / f"{stem}.txt").is_file():
            return stem

    lowered = (model_id or "").lower()
    if "coder" in lowered:
        return "qwen_coder"
    if "4b" in lowered:
        return "qwen_fast"
    return "qwen_orchestrator"


def resolve_agent_profile(mode: str, task_type: str, prompt: str) -> AgentProfile:
    """Select the agent behavior profile from mode, task type, and prompt intent."""
    mode_norm = (mode or "").strip().lower()
    if mode_norm == "chat":
        return "chat"
    if mode_norm == "plan":
        return "plan"

    prompt_text = (prompt or "").strip()
    task_norm = (task_type or "").strip().lower()

    has_explore_signal = bool(_EXPLORE_SIGNALS_RE.search(prompt_text)) or task_norm in {
        "summarization",
        "rag",
        "sop",
    }
    has_build_action = bool(_BUILD_ACTION_RE.search(prompt_text))

    if has_explore_signal and not has_build_action:
        return "explore"
    return "build"


def _format_environment_block(
    *,
    model_id: str,
    profile: AgentProfile,
    tool_names: Sequence[str],
    workspace_path: str | None = None,
    file_path: str | None = None,
    task_type: str | None = None,
    role: str | None = None,
    max_steps: int | None = None,
) -> str:
    """Build a compact OpenCode-style ``<environment>`` block listing only equipped tools."""
    lines = [
        "<environment>",
        f"- Model: {model_id}",
    ]
    if role:
        lines.append(f"- Role: {role}")
    lines.append(f"- Profile: {profile}")
    if task_type:
        lines.append(f"- Task type: {task_type}")
    lines.append(f"- OS: {platform.system()}")
    lines.append(f"- Date: {date.today().isoformat()}")
    if workspace_path:
        lines.append(f"- Workspace: {workspace_path}")
    if file_path:
        lines.append(f"- Attached file: {file_path}")
    if max_steps is not None:
        lines.append(f"- Max steps: {max_steps}")

    seen: set[str] = set()
    unique_tools: list[str] = []
    for name in tool_names:
        cleaned = name.strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            unique_tools.append(cleaned)

    if unique_tools:
        lines.append(f"- Equipped tools: {', '.join(unique_tools)}")
    else:
        lines.append("- Equipped tools: none (direct response only)")

    lines.append("</environment>")
    return "\n".join(lines)


def build_system_prompt(
    model_id: str,
    profile: AgentProfile,
    tool_names: Sequence[str],
    *,
    workspace_path: str | None = None,
    file_path: str | None = None,
    task_type: str | None = None,
    prompt_template: str | None = None,
    role: str | None = None,
    max_steps: int | None = None,
) -> str:
    """Assemble the layered system prompt for a Workbench agent turn."""
    sections: list[str] = []

    model_tpl = resolve_model_template_name(model_id, registry_template=prompt_template)
    sections.append(load_template("models", model_tpl))

    if profile != "chat":
        sections.append(load_template("agents", profile))

    if profile != "chat":
        task_norm = (task_type or "").strip().lower()
        addendum = _TASK_ADDENDA.get(task_norm) if task_norm else None
        if addendum:
            sections.append(addendum)
        if (
            file_path
            and task_norm not in ("ocr", "vision")
            and Path(file_path.strip()).suffix.lower() in _IMAGE_EXTENSIONS
            and "vision_analyze_tool" in tool_names
        ):
            sections.append(_TASK_ADDENDA["vision"])

    sections.append(
        _format_environment_block(
            model_id=model_id,
            profile=profile,
            tool_names=tool_names,
            workspace_path=workspace_path,
            file_path=file_path,
            task_type=task_type,
            role=role,
            max_steps=max_steps,
        )
    )

    if profile != "chat":
        workspace_notes = load_workspace_instructions(workspace_path)
        if workspace_notes:
            sections.append(f"<workspace_instructions>\n{workspace_notes}\n</workspace_instructions>")

    return "\n\n".join(sections)


def build_coder_system_prompt(language: str | None = None) -> str:
    """Build the system prompt for the tool-free local coding specialist."""
    base = load_template("models", "qwen_coder")
    cleaned = (language or "").strip()
    if cleaned:
        return f"{base}\n\nTarget language / stack: {cleaned}."
    return base


def build_vision_system_prompt() -> str:
    """Build the system prompt for local multimodal vision/diagram analysis."""
    return load_template("models", "qwen_vision")


def build_compaction_prompt(original_request: str, progress_text: str) -> str:
    """Build a structured compaction prompt preserving exact paths, symbols, and status."""
    template = load_template("agents", "compaction")
    request_block = (original_request or "").strip() or "(not provided)"
    progress_block = (progress_text or "").strip() or "(no prior progress recorded)"
    return (
        f"{template}\n\n"
        f"Original request:\n{request_block}\n\n"
        f"Progress to compact:\n{progress_block}"
    )
