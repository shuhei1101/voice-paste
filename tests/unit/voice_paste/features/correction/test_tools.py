"""features/correction/tools.py（to_tool_result・register_glossary_tools）の単体テスト。"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel

from tests.unit.voice_paste.features.correction.helpers import NEWEST_AT, make_env

if TYPE_CHECKING:
    from pathlib import Path

    from mcp.types import CallToolResult, Tool

    from voice_paste.features.correction.types import HistoryExample


def _text(result: CallToolResult) -> str:
    """ツールの結果の 1 つ目の text を返す。"""
    from mcp.types import TextContent

    content = result.content[0]
    assert isinstance(content, TextContent)
    return content.text


def _structured(result: CallToolResult) -> object:
    """ツールの結果の structuredContent を返す。"""
    return cast("object", result.structured_content)


def _make_example() -> HistoryExample:
    """日時を持つ結果を作る。"""
    from voice_paste.features.correction.types import HistoryExample

    return HistoryExample(recorded_at=NEWEST_AT, before="くろーど", after="Claude")


# === to_tool_result ===


def test_to_tool_result_when_json() -> None:
    """同じ内容を 2 か所に入れる（正常系）。"""
    from voice_paste.features.correction.tools import to_tool_result
    from voice_paste.features.correction.types import CheckedHistory

    # 準備
    history = CheckedHistory(checked_count=1, oldest_at=None, newest_at=NEWEST_AT, truncated=False)

    # 実行
    result = to_tool_result(history, output_format="json", render=lambda _result: "使用しない")

    # 検証
    assert _structured(result) == {
        "checked_count": 1,
        "oldest_at": None,
        "newest_at": "2026-12-22T14:05:09",
        "truncated": False,
    }
    assert json.loads(_text(result)) == _structured(result)


def test_to_tool_result_when_markdown() -> None:
    """text だけで返却する（正常系）。"""
    from voice_paste.features.correction.tools import to_tool_result

    # 実行
    result = to_tool_result(
        _make_example(), output_format="markdown", render=lambda example: f"- {example.after}"
    )

    # 検証
    assert _text(result) == "- Claude"
    assert _structured(result) is None


# === register_glossary_tools ===


class _Argument(BaseModel):
    """ツールの引数のスキーマのうち、テストで使用する項目。"""

    description: str


class _InputSchema(BaseModel):
    """ツールの入力のスキーマのうち、テストで使用する項目。"""

    properties: dict[str, _Argument]


def _argument_descriptions(tool: Tool) -> dict[str, str]:
    """ツールの引数の名前と説明を返す。"""
    schema = _InputSchema.model_validate(tool.input_schema)
    return {name: argument.description for name, argument in schema.properties.items()}


def test_register_glossary_tools(tmp_path: Path) -> None:
    """説明文と性質を付けて登録する（正常系）。"""
    from mcp.server.mcpserver import MCPServer

    from voice_paste.features.correction.tools import register_glossary_tools
    from voice_paste.shared.prompts import load_mcp_prompt

    # 準備
    env = make_env(tmp_path, {"共通": []})
    prompt = load_mcp_prompt("mcp/voice-paste")
    server = MCPServer("voice-paste")

    # 実行
    register_glossary_tools(server, env.deps, prompt)
    tools = asyncio.run(server.list_tools())

    # 検証
    assert {tool.name: tool.description for tool in tools} == {
        name: tool.description for name, tool in prompt.tools.items()
    }
    assert {tool.name: _argument_descriptions(tool) for tool in tools} == {
        name: dict(tool.args) for name, tool in prompt.tools.items()
    }
    assert {
        tool.name: tool.annotations.read_only_hint if tool.annotations else None for tool in tools
    } == {
        "list_glossaries": True,
        "search_glossary_entries": True,
        "check_glossary_changes": True,
        "apply_glossary_changes": None,
    }


def test_register_glossary_tools_when_edit_error(tmp_path: Path) -> None:
    """断った理由をツールの実行エラーにする（正常系）。"""
    from mcp.client.client import Client
    from mcp.server.mcpserver import MCPServer

    from voice_paste.features.correction.tools import register_glossary_tools
    from voice_paste.shared.prompts import load_mcp_prompt

    # 準備
    env = make_env(tmp_path, {"共通": []})
    server = MCPServer("voice-paste")
    register_glossary_tools(server, env.deps, load_mcp_prompt("mcp/voice-paste"))

    async def search() -> CallToolResult:
        """一覧に無い用語集を検索する。"""
        async with Client(server) as client:
            return await client.call_tool("search_glossary_entries", {"glossary": "無い用語集"})

    # 実行
    result = asyncio.run(search())

    # 検証
    assert result.is_error is True
    assert "共通" in _text(result)


def test_register_glossary_tools_when_description_missing() -> None:
    """説明の無い引数を見逃さない（異常系）。"""
    from mcp.server.mcpserver import MCPServer

    from voice_paste.features.correction.tools import register_glossary_tools
    from voice_paste.shared.errors import PromptError
    from voice_paste.shared.prompts import load_mcp_prompt

    # 準備: apply_glossary_changes の check_id の説明を除く
    prompt = load_mcp_prompt("mcp/voice-paste")
    apply_tool = prompt.tools["apply_glossary_changes"]
    args = {name: text for name, text in apply_tool.args.items() if name != "check_id"}
    broken = dataclasses.replace(
        prompt,
        tools={
            **prompt.tools,
            "apply_glossary_changes": dataclasses.replace(apply_tool, args=args),
        },
    )

    # 実行・検証
    with pytest.raises(PromptError, match="check_id"):
        register_glossary_tools(MCPServer("voice-paste"), MagicMock(), broken)
