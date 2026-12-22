"""server/mcp_server.py（build_mcp_server）の単体テスト。"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock


def test_build_mcp_server() -> None:
    """instructions とツールを持つ（正常系）。"""
    from mcp.client.client import Client
    from voice_paste.server.mcp_server import build_mcp_server

    from voice_paste.shared.prompts import load_mcp_prompt

    # 準備
    server = build_mcp_server(MagicMock())

    async def connect() -> tuple[str | None, set[str]]:
        """接続して、instructions とツールの名前を返す。"""
        async with Client(server) as client:
            tools = await client.list_tools()
            return client.instructions, {tool.name for tool in tools.tools}

    # 実行
    instructions, tool_names = asyncio.run(connect())

    # 検証
    assert instructions == load_mcp_prompt("mcp/voice-paste").instructions
    assert tool_names == {
        "list_glossaries",
        "search_glossary_entries",
        "check_glossary_changes",
        "apply_glossary_changes",
    }
