"""用語集の一覧を返す（MCP のツール list_glossaries）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、公式の MCP Python SDK のクライアントで呼ぶ。
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import httpx
import pytest

from tests.integration.helpers import REQUEST_TIMEOUT_SEC

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack

GLOSSARIES = {
    "共通": [("くろーど", "Claude"), ("ぎっとはぶ", "GitHub"), ("浅いな", "assignee", False)],
    "会議": [("アジェンだ", "agenda")],
    "壊れた表": None,
}
"""変換が 3 つ（1 つはオフ）・1 つ・見出しの列が無い CSV の用語集。"""

PRESETS = {"既定": ["共通", "壊れた表"], "会議用": ["会議"]}
"""1 つ目の「既定」を選んでいる。"""

UNREADABLE_REASON = "見出しに「誤変換」「正しい表記」の列がありません"

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
"""MCP の接続の始めの要求。"""


def _post(stack: GlossaryStack, headers: dict[str, str]) -> httpx.Response:
    """MCP のクライアントを使用せずに、ヘッダーを指定して /mcp へ送信する。"""
    accept = {"Accept": "application/json, text/event-stream"}
    return httpx.post(
        stack.url, json=INITIALIZE, headers={**accept, **headers}, timeout=REQUEST_TIMEOUT_SEC
    )


def test_normal(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """用語集ごとの件数と、使用中かと、読み込めない理由を返却する（正常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES, PRESETS)

    # 実行
    reply = stack.call("list_glossaries", {"format": "json"})

    # 検証
    assert reply.data == {
        "active_preset": "既定",
        "glossaries": [
            {
                "name": "共通",
                "in_use": True,
                "presets": ["既定"],
                "entry_count": 3,
                "enabled_count": 2,
                "error": None,
            },
            {
                "name": "会議",
                "in_use": False,
                "presets": ["会議用"],
                "entry_count": 1,
                "enabled_count": 1,
                "error": None,
            },
            {
                "name": "壊れた表",
                "in_use": True,
                "presets": ["既定"],
                "entry_count": None,
                "enabled_count": None,
                "error": UNREADABLE_REASON,
            },
        ],
    }
    assert json.loads(reply.text) == reply.data


def test_normal_when_markdown(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """format を省くと、同じ内容を Markdown で返却する（正常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES, PRESETS)

    # 実行
    reply = stack.call("list_glossaries")

    # 検証
    assert reply.is_error is False
    assert reply.structured is None
    assert "| 共通 | ✓ | 既定 | 3 | 2 |  |" in reply.text
    assert "| 会議 |  | 会議用 | 1 | 1 |  |" in reply.text
    assert f"| 壊れた表 | ✓ | 既定 | - | - | {UNREADABLE_REASON} |" in reply.text


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no_token"),
        pytest.param({"Authorization": "Bearer other-token"}, id="other_token"),
    ],
)
def test_error_when_token_mismatch(
    glossary_stack: Callable[..., GlossaryStack], headers: dict[str, str]
) -> None:
    """今回の起動のトークンでない要求を、ツールに届く前に断る（異常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES, PRESETS)

    # 実行
    response = _post(stack, headers)

    # 検証
    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "共通" not in response.text


def test_error_when_origin_present(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """ブラウザのページからの要求を断る（異常系）。"""
    # 準備
    stack = glossary_stack(GLOSSARIES, PRESETS)

    # 実行
    response = _post(
        stack, {"Authorization": f"Bearer {stack.token}", "Origin": "http://evil.example"}
    )

    # 検証
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "共通" not in response.text
