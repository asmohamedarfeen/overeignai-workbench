"""Tests for local workspace folder tools and path containment."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modules.planner.repository.session_repository import SessionRepository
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


@pytest.mark.asyncio
async def test_workspace_tools_crud_and_containment(tmp_path: Path) -> None:
    """Workspace tools list, read, search, write, edit, and block path traversal."""
    token = set_active_workspace(str(tmp_path))
    try:
        written = await write_file_tool("notes/hello.txt", "alpha\nbeta\ngamma\n")
        assert written["status"] == "written"

        listed = await list_directory_tool(".", recursive=True)
        names = {item["name"] for item in listed["entries"]}
        assert "notes" in names
        assert "notes/hello.txt" in names

        read_res = await read_file_tool("notes/hello.txt", start_line=1, end_line=3)
        assert "2: beta" in read_res["content"]

        search_res = await search_files_tool(".", query="beta")
        assert len(search_res["matches"]) == 1
        assert search_res["matches"][0]["line"] == 2

        edited = await edit_file_tool("notes/hello.txt", target="beta", replacement="BETA_2")
        assert edited["occurrences_replaced"] == 1

        read_after = await read_file_tool("notes/hello.txt")
        assert "2: BETA_2" in read_after["content"]

        with pytest.raises(ValueError, match="Access denied"):
            await read_file_tool("../outside.txt")

        # Explicit absolute path outside workspace is allowed when explicitly referenced.
        outside_dir = tmp_path.parent / f"{tmp_path.name}_ext"
        outside_dir.mkdir(exist_ok=True)
        outside_file = outside_dir / "ext.txt"
        outside_file.write_text("external_ok\n", encoding="utf-8")
        ext_res = await read_file_tool(str(outside_file))
        assert "external_ok" in ext_res["content"]

        # Line-number prefixes copied from read_file_tool are stripped automatically.
        prefixed_edit = await edit_file_tool(
            "notes/hello.txt",
            target="2: BETA_2",
            replacement="2: BETA_3",
        )
        assert prefixed_edit["occurrences_replaced"] == 1
        assert "2: BETA_3" in (await read_file_tool("notes/hello.txt"))["content"]

        # Line-range replacement works cleanly without needing exact target matching.
        range_edit = await edit_file_tool(
            "notes/hello.txt",
            replacement="BETA_4",
            start_line=2,
            end_line=2,
        )
        assert range_edit["lines_replaced"] == "2-2"
        assert "2: BETA_4" in (await read_file_tool("notes/hello.txt"))["content"]

        # Local workspace command runs inside active workspace.
        cmd_res = await run_workspace_command_tool("echo workspace_ok")
        assert cmd_res["status"] == "completed"
        assert "workspace_ok" in cmd_res["stdout"]
    finally:
        reset_active_workspace(token)


@pytest.mark.asyncio
async def test_search_session_history_tool_and_like_escaping(tmp_path: Path) -> None:
    """search_session_history_tool recalls exact SQLite messages and escapes SQLite wildcards."""
    repo = SessionRepository(db_path=tmp_path / "workbench.db")
    session = repo.create_session(title="History Test", mode="auto")
    repo.append_message(session.id, "user", "Set target metric to 100% and var_name=foo_bar.")
    repo.append_message(session.id, "assistant", "Configured foo_bar=100% successfully.")
    repo.append_message(session.id, "user", "Unrelated message with 1000 items.")

    tokens = set_active_session(session.id, repo)
    try:
        exact_pct = await search_session_history_tool("100%")
        assert exact_pct["count"] == 2
        assert all("100%" in m["content_snippet"] for m in exact_pct["matches"])

        exact_under = await search_session_history_tool("foo_bar")
        assert exact_under["count"] == 2

        with pytest.raises(ValueError, match="must not be empty"):
            await search_session_history_tool("   ")
    finally:
        reset_active_session(tokens)
