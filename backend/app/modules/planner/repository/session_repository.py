"""Lightweight SQLite persistence for Workbench sessions and conversation messages."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal, cast
from uuid import uuid4

from app.core.config import get_settings
from app.modules.planner.schemas.planner_schema import (
    AgentMode,
    IntentKind,
    SessionDetail,
    SessionInfo,
    SessionMessageRecord,
    ToolCallRecord,
)

_DEFAULT_TITLE = "New Session"


def _utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(UTC).isoformat()


def _derive_title_from_prompt(prompt: str, max_len: int = 60) -> str:
    """Build a concise single-line session title from an initial user prompt."""
    cleaned = " ".join(prompt.split())
    if not cleaned:
        return _DEFAULT_TITLE
    if len(cleaned) <= max_len:
        return cleaned
    return f"{cleaned[: max_len - 3].rstrip()}..."


class SessionRepository:
    """SQLite-backed repository for Workbench sessions and message history."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        """Initialize the repository and ensure the SQLite schema exists."""
        resolved = Path(db_path) if db_path is not None else get_settings().session_db_path
        self._db_path = resolved
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        """Open a SQLite connection with row factory enabled."""
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        """Create sessions and messages tables if they do not exist."""
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    context_summary TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(sessions)").fetchall()
            }
            if "context_summary" not in cols:
                conn.execute(
                    "ALTER TABLE sessions ADD COLUMN context_summary TEXT NOT NULL DEFAULT ''"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    model_id TEXT,
                    intent TEXT,
                    tool_calls_json TEXT NOT NULL,
                    mode TEXT,
                    models_used_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            msg_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(messages)").fetchall()
            }
            if "mode" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN mode TEXT")
            if "models_used_json" not in msg_cols:
                conn.execute(
                    "ALTER TABLE messages ADD COLUMN models_used_json TEXT NOT NULL DEFAULT '[]'"
                )
            if "status" not in msg_cols:
                conn.execute("ALTER TABLE messages ADD COLUMN status TEXT")
            conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_messages_session_id
                ON messages (session_id, created_at)
                """
            )

    def create_session(
        self,
        title: str = _DEFAULT_TITLE,
        mode: AgentMode = "auto",
        session_id: str | None = None,
    ) -> SessionInfo:
        """Create and persist a new session record."""
        sid = session_id or uuid4().hex
        now = _utc_now_iso()
        clean_title = title.strip() or _DEFAULT_TITLE
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (id, title, mode, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (sid, clean_title, mode, now, now),
            )
        return SessionInfo(
            id=sid,
            title=clean_title,
            mode=mode,
            created_at=now,
            updated_at=now,
        )

    def get_session(self, session_id: str) -> SessionDetail | None:
        """Return a session and its ordered messages, or ``None`` if not found."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, title, mode, created_at, updated_at FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            if row is None:
                return None

            msg_rows = conn.execute(
                """
                SELECT id, session_id, role, content, model_id, intent,
                       tool_calls_json, mode, models_used_json, status, created_at
                FROM messages
                WHERE session_id = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (session_id,),
            ).fetchall()

        messages = [self._row_to_message_record(msg) for msg in msg_rows]

        return SessionDetail(
            id=row["id"],
            title=row["title"],
            mode=cast(AgentMode, row["mode"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            messages=messages,
        )

    def list_sessions(self, limit: int = 50) -> list[SessionInfo]:
        """Return recent sessions ordered by most recently updated."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, mode, created_at, updated_at
                FROM sessions
                ORDER BY updated_at DESC, rowid DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

        return [
            SessionInfo(
                id=row["id"],
                title=row["title"],
                mode=cast(AgentMode, row["mode"]),
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    def delete_session(self, session_id: str) -> bool:
        """Delete a session and all of its messages; return True if deleted."""
        with self._connect() as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            cursor = conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_message_record(msg: sqlite3.Row) -> SessionMessageRecord:
        """Convert a SQLite messages row into a :class:`SessionMessageRecord`."""
        raw_tools = json.loads(msg["tool_calls_json"] or "[]")
        parsed_tools = [ToolCallRecord.model_validate(item) for item in raw_tools]
        raw_models = json.loads(msg["models_used_json"] or "[]")
        parsed_models = [str(m) for m in raw_models]
        return SessionMessageRecord(
            id=msg["id"],
            session_id=msg["session_id"],
            role=cast(Literal["user", "assistant"], msg["role"]),
            content=msg["content"],
            model_id=msg["model_id"],
            intent=cast(IntentKind | None, msg["intent"]),
            tool_calls=parsed_tools,
            mode=cast(AgentMode | None, msg["mode"]),
            models_used=parsed_models,
            status=msg["status"],
            created_at=msg["created_at"],
        )

    def append_message(
        self,
        session_id: str,
        role: Literal["user", "assistant"],
        content: str,
        model_id: str | None = None,
        intent: IntentKind | None = None,
        tool_calls: list[ToolCallRecord] | None = None,
        mode: AgentMode | None = None,
        models_used: list[str] | None = None,
        status: str | None = None,
    ) -> SessionMessageRecord:
        """Append a message to an existing session and bump ``updated_at``."""
        msg_id = uuid4().hex
        now = _utc_now_iso()
        saved_tools = list(tool_calls or [])
        saved_models = list(models_used or [])
        serialized_tools = json.dumps([tc.model_dump() for tc in saved_tools])
        serialized_models = json.dumps(saved_models)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    id, session_id, role, content, model_id, intent,
                    tool_calls_json, mode, models_used_json, status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    session_id,
                    role,
                    content,
                    model_id,
                    intent,
                    serialized_tools,
                    mode,
                    serialized_models,
                    status,
                    now,
                ),
            )
            conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (now, session_id),
            )

        return SessionMessageRecord(
            id=msg_id,
            session_id=session_id,
            role=role,
            content=content,
            model_id=model_id,
            intent=intent,
            tool_calls=saved_tools,
            mode=mode,
            models_used=saved_models,
            status=status,
            created_at=now,
        )

    def update_session_title_if_default(self, session_id: str, prompt: str) -> None:
        """Replace the default session title with a summary of the first prompt."""
        new_title = _derive_title_from_prompt(prompt)
        if new_title == _DEFAULT_TITLE:
            return
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE sessions
                SET title = ?, updated_at = ?
                WHERE id = ? AND (title = ? OR title = '')
                """,
                (new_title, now, session_id, _DEFAULT_TITLE),
            )

    def get_context_summary(self, session_id: str) -> str:
        """Return the rolling context summary stored for *session_id*."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT context_summary FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
        return str(row["context_summary"]) if row and row["context_summary"] else ""

    def update_context_summary(self, session_id: str, summary: str) -> None:
        """Persist an updated rolling context summary for *session_id*."""
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET context_summary = ? WHERE id = ?",
                (summary, session_id),
            )

    def search_messages(
        self,
        session_id: str,
        query: str,
        limit: int = 8,
    ) -> list[SessionMessageRecord]:
        """Search persisted messages and tool summaries for *session_id*."""
        cleaned = query.strip()
        if not cleaned:
            raise ValueError("Search query must not be empty.")

        escaped = (
            cleaned.replace("\\", "\\\\")
            .replace("%", "\\%")
            .replace("_", "\\_")
        )
        pattern = f"%{escaped}%"
        safe_limit = max(1, min(limit, 20))

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, model_id, intent,
                       tool_calls_json, mode, models_used_json, status, created_at
                FROM messages
                WHERE session_id = ?
                  AND (content LIKE ? ESCAPE '\\' OR tool_calls_json LIKE ? ESCAPE '\\')
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (session_id, pattern, pattern, safe_limit),
            ).fetchall()

        return [self._row_to_message_record(msg) for msg in rows]


def compact_history_summary(
    messages: list[SessionMessageRecord],
    keep_recent: int = 6,
    max_chars: int = 1200,
) -> str:
    """Compact older turns into a concise rolling summary to keep prompt RAM small."""
    if len(messages) <= keep_recent:
        return ""

    older = messages[:-keep_recent]
    lines: list[str] = []
    for msg in older:
        snippet = " ".join(msg.content.split())
        if len(snippet) > 140:
            snippet = f"{snippet[:137]}..."
        line = f"- {msg.role.capitalize()}: {snippet}"
        if msg.role == "assistant" and msg.tool_calls:
            tools = ", ".join(tc.tool_name for tc in msg.tool_calls[:4])
            line = f"{line} [tools: {tools}]"
        lines.append(line)

    # Keep the newest compacted lines if the summary exceeds max_chars.
    kept: list[str] = []
    total = 0
    for line in reversed(lines):
        added = len(line) + (1 if kept else 0)
        if total + added > max_chars:
            break
        kept.append(line)
        total += added
    kept.reverse()
    return "\n".join(kept)


@lru_cache(maxsize=1)
def _default_session_repository() -> SessionRepository:
    """Return the cached default :class:`SessionRepository` singleton."""
    return SessionRepository()


def get_session_repository(db_path: Path | str | None = None) -> SessionRepository:
    """Return the singleton :class:`SessionRepository`, or an isolated instance for tests."""
    if db_path is not None:
        return SessionRepository(db_path=db_path)
    return _default_session_repository()
