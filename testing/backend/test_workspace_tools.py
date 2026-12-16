"""Tests for local workspace folder tools and path containment."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.modules.planner.service.workspace_tools import (
    edit_file_tool,
    list_directory_tool,
    read_file_tool,
    reset_active_workspace,
    search_files_tool,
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
    finally:
        reset_active_workspace(token)
