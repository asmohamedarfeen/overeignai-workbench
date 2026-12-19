"""Local workspace and folder tools for the Workbench agent harness."""

from __future__ import annotations

import asyncio
import contextvars
import os
import re
import subprocess
from pathlib import Path
from typing import Any

_ACTIVE_WORKSPACE: contextvars.ContextVar[Path | None] = contextvars.ContextVar(
    "active_workspace",
    default=None,
)
_ACTIVE_SESSION_ID: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "active_session_id",
    default=None,
)
_ACTIVE_SESSION_REPO: contextvars.ContextVar[Any | None] = contextvars.ContextVar(
    "active_session_repo",
    default=None,
)

_IGNORED_DIRS: frozenset[str] = frozenset(
    {".git", "node_modules", ".venv", "venv", "__pycache__", ".pytest_cache", "dist", "build"}
)


def set_active_workspace(workspace_path: str | None) -> contextvars.Token[Path | None]:
    """Bind the active workspace root for the current async task."""
    if not workspace_path or not workspace_path.strip():
        return _ACTIVE_WORKSPACE.set(None)
    resolved = Path(workspace_path.strip()).expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"Workspace folder does not exist or is not a directory: {workspace_path}")
    return _ACTIVE_WORKSPACE.set(resolved)


def reset_active_workspace(token: contextvars.Token[Path | None]) -> None:
    """Restore the previous active workspace context."""
    _ACTIVE_WORKSPACE.reset(token)


def set_active_session(
    session_id: str | None,
    session_repo: Any | None = None,
) -> tuple[contextvars.Token[str | None], contextvars.Token[Any | None]]:
    """Bind the active session ID and repository for the current async task."""
    return (
        _ACTIVE_SESSION_ID.set(session_id),
        _ACTIVE_SESSION_REPO.set(session_repo),
    )


def reset_active_session(
    tokens: tuple[contextvars.Token[str | None], contextvars.Token[Any | None]],
) -> None:
    """Restore the previous active session context."""
    sid_token, repo_token = tokens
    _ACTIVE_SESSION_ID.reset(sid_token)
    _ACTIVE_SESSION_REPO.reset(repo_token)


def _resolve_path(raw_path: str) -> Path:
    """Resolve relative paths inside active workspace while allowing explicit absolutes."""
    cleaned = (raw_path or ".").strip()
    workspace_root = _ACTIVE_WORKSPACE.get()
    candidate = Path(cleaned).expanduser()

    if not candidate.is_absolute():
        if workspace_root is None:
            raise ValueError(
                f"Relative path '{cleaned}' requires an active workspace folder "
                "or an absolute path."
            )
        resolved = (workspace_root / candidate).resolve()
        if not resolved.is_relative_to(workspace_root):
            raise ValueError(
                f"Access denied: '{resolved}' is outside the active workspace '{workspace_root}'."
            )
        return resolved

    return candidate.resolve()


async def list_directory_tool(
    folder_path: str = ".",
    recursive: bool = False,
    max_entries: int = 100,
) -> dict[str, Any]:
    """List files and subdirectories inside a local folder."""
    target = _resolve_path(folder_path)
    if not target.is_dir():
        raise ValueError(f"Not a directory: {target}")

    limit = max(1, min(max_entries, 300))
    entries: list[dict[str, Any]] = []
    truncated = False

    if not recursive:
        for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
            if item.name in _IGNORED_DIRS:
                continue
            entries.append(
                {
                    "name": item.name,
                    "type": "dir" if item.is_dir() else "file",
                    "size_bytes": item.stat().st_size if item.is_file() else None,
                }
            )
            if len(entries) >= limit:
                truncated = True
                break
    else:
        for root, dirs, files in os.walk(target):
            dirs[:] = sorted(d for d in dirs if d not in _IGNORED_DIRS)
            rel_root = Path(root).relative_to(target)
            for d in dirs:
                rel = (rel_root / d).as_posix() if str(rel_root) != "." else d
                entries.append({"name": rel, "type": "dir", "size_bytes": None})
                if len(entries) >= limit:
                    truncated = True
                    break
            if truncated:
                break
            for f in sorted(files):
                full = Path(root) / f
                rel = (rel_root / f).as_posix() if str(rel_root) != "." else f
                entries.append({"name": rel, "type": "file", "size_bytes": full.stat().st_size})
                if len(entries) >= limit:
                    truncated = True
                    break
            if truncated:
                break

    return {
        "folder": str(target),
        "count": len(entries),
        "truncated": truncated,
        "entries": entries,
    }


async def read_file_tool(
    file_path: str,
    start_line: int = 1,
    end_line: int = 80,
) -> dict[str, Any]:
    """Read a local text or code file with 1-based line numbers."""
    target = _resolve_path(file_path)
    if not target.is_file():
        raise FileNotFoundError(f"File not found: {target}")

    start = max(1, start_line)
    end = max(start, min(end_line, start + 159))

    text = target.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    total_lines = len(lines)
    selected = lines[start - 1 : end]
    numbered = "\n".join(f"{idx}: {line}" for idx, line in enumerate(selected, start=start))

    max_chars = 5_000
    truncated = False
    if len(numbered) > max_chars:
        numbered = f"{numbered[:max_chars]}\n... [truncated; request a narrower line range]"
        truncated = True

    return {
        "file_path": str(target),
        "start_line": start,
        "end_line": min(end, total_lines),
        "total_lines": total_lines,
        "truncated": truncated,
        "content": numbered,
    }


async def search_files_tool(
    folder_path: str = ".",
    query: str = "",
    file_pattern: str = "*",
    max_matches: int = 50,
) -> dict[str, Any]:
    """Search for a text substring across files in a local folder."""
    if not query.strip():
        raise ValueError("Search query must not be empty.")

    target = _resolve_path(folder_path)
    if not target.is_dir():
        raise ValueError(f"Not a directory: {target}")

    limit = max(1, min(max_matches, 200))
    needle = query.lower()
    matches: list[dict[str, Any]] = []

    for root, dirs, files in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in _IGNORED_DIRS)
        for fname in sorted(files):
            file_obj = Path(root) / fname
            if file_pattern != "*" and not file_obj.match(file_pattern):
                continue
            try:
                content = file_obj.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for line_no, line in enumerate(content.splitlines(), start=1):
                if needle in line.lower():
                    matches.append(
                        {
                            "file": str(file_obj.relative_to(target)).replace("\\", "/"),
                            "line": line_no,
                            "text": line.strip()[:240],
                        }
                    )
                    if len(matches) >= limit:
                        return {
                            "folder": str(target),
                            "query": query,
                            "truncated": True,
                            "matches": matches,
                        }

    return {
        "folder": str(target),
        "query": query,
        "truncated": False,
        "matches": matches,
    }


async def write_file_tool(
    file_path: str,
    content: str,
    overwrite: bool = True,
) -> dict[str, Any]:
    """Create or overwrite a local file inside the workspace."""
    target = _resolve_path(file_path)
    if target.exists() and not overwrite:
        raise FileExistsError(f"File already exists and overwrite=False: {target}")

    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8", newline="\n")
    return {
        "status": "written",
        "file_path": str(target),
        "bytes": target.stat().st_size,
    }


_LINE_PREFIX_RE = re.compile(r"^\d+:\s?")


def _strip_line_prefixes(text: str) -> str:
    """Strip ``'<line>: '`` prefixes if copied from ``read_file_tool`` output."""
    lines = text.splitlines(keepends=True)
    non_empty = [line for line in lines if line.strip()]
    if non_empty and all(_LINE_PREFIX_RE.match(line) for line in non_empty):
        return "".join(_LINE_PREFIX_RE.sub("", line, count=1) for line in lines)
    return text


async def edit_file_tool(
    file_path: str,
    target: str = "",
    replacement: str = "",
    start_line: int | None = None,
    end_line: int | None = None,
) -> dict[str, Any]:
    """Replace an exact text block or a 1-based line range in an existing local file."""
    path = _resolve_path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    original = path.read_text(encoding="utf-8")
    clean_replacement = _strip_line_prefixes(replacement)

    if start_line is not None and end_line is not None and not target.strip():
        lines = original.splitlines(keepends=True)
        if start_line < 1 or end_line < start_line or start_line > len(lines):
            raise ValueError(
                f"Invalid line range {start_line}-{end_line} for {path} ({len(lines)} lines)."
            )
        new_block = clean_replacement
        if new_block and not new_block.endswith("\n") and end_line < len(lines):
            new_block += "\n"
        updated = "".join(lines[: start_line - 1]) + new_block + "".join(lines[end_line:])
        path.write_text(updated, encoding="utf-8")
        return {
            "status": "edited",
            "file_path": str(path),
            "lines_replaced": f"{start_line}-{end_line}",
        }

    clean_target = _strip_line_prefixes(target)
    if not clean_target:
        raise ValueError("Target text or start_line/end_line must be provided.")

    if clean_target in original:
        updated = original.replace(clean_target, clean_replacement, 1)
    else:
        norm_original = original.replace("\r\n", "\n")
        norm_target = clean_target.replace("\r\n", "\n")
        if norm_target not in norm_original:
            raise ValueError(
                f"Target text not found in {path}. "
                "Do not include line-number prefixes, or pass start_line/end_line instead."
            )
        updated = norm_original.replace(
            norm_target, clean_replacement.replace("\r\n", "\n"), 1
        )

    path.write_text(updated, encoding="utf-8")
    return {
        "status": "edited",
        "file_path": str(path),
        "occurrences_replaced": 1,
    }


async def run_workspace_command_tool(
    command: str,
    timeout_seconds: int = 30,
) -> dict[str, Any]:
    """Run a local verification/build command inside the active workspace folder."""
    cleaned = command.strip()
    if not cleaned:
        raise ValueError("Command must not be empty.")

    cwd = _ACTIVE_WORKSPACE.get()
    if cwd is None:
        raise ValueError(
            "No active workspace bound. Specify workspace_path before running workspace commands."
        )
    timeout = max(1, min(timeout_seconds, 120))
    try:
        completed = await asyncio.to_thread(
            subprocess.run,
            cleaned,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {
            "status": "timeout",
            "exit_code": -1,
            "cwd": str(cwd),
            "stdout": "",
            "stderr": f"Command timed out after {timeout}s.",
        }

    stdout = (completed.stdout or b"").decode("utf-8", errors="replace")[-4000:]
    stderr = (completed.stderr or b"").decode("utf-8", errors="replace")[-2000:]
    return {
        "status": "completed" if completed.returncode == 0 else "failed",
        "exit_code": completed.returncode,
        "cwd": str(cwd),
        "stdout": stdout,
        "stderr": stderr,
    }


async def search_session_history_tool(
    query: str,
    limit: int = 6,
) -> dict[str, Any]:
    """Search earlier messages and tool outputs in the current session SQLite history."""
    cleaned = query.strip()
    if not cleaned:
        raise ValueError("Search query must not be empty.")

    session_id = _ACTIVE_SESSION_ID.get()
    if not session_id:
        raise ValueError("No active session is bound for history search.")

    repo = _ACTIVE_SESSION_REPO.get()
    if repo is None:
        from app.modules.planner.repository.session_repository import get_session_repository

        repo = get_session_repository()

    matches = repo.search_messages(session_id=session_id, query=cleaned, limit=limit)
    formatted_matches: list[dict[str, Any]] = []
    for msg in matches:
        content_text = " ".join(msg.content.split())
        if len(content_text) > 300:
            content_text = f"{content_text[:297]}..."
        tool_notes = [
            f"{tc.tool_name}({tc.status}): {tc.output_summary[:140]}"
            for tc in msg.tool_calls[:4]
        ]
        formatted_matches.append(
            {
                "role": msg.role,
                "created_at": msg.created_at,
                "content_snippet": content_text,
                "tools": tool_notes,
            }
        )

    return {
        "session_id": session_id,
        "query": cleaned,
        "count": len(formatted_matches),
        "matches": formatted_matches,
    }
