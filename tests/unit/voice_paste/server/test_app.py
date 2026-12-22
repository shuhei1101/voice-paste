"""server/app.py（build_fastapi）の単体テスト。

SessionManager は Mock にして、TestClient（base_url は 127.0.0.1:{ポート}）で要求の守りを通した先を確かめる。
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from pydantic import BaseModel, Field

from tests.unit.voice_paste.server.helpers import (
    AUTHORIZATION,
    CALLBACK_URL,
    make_client,
    make_client_without_web,
)

if TYPE_CHECKING:
    import httpx
    from fastapi.testclient import TestClient

MCP_INITIALIZE = {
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

MCP_ACCEPT = {"Accept": "application/json, text/event-stream"}
"""Streamable HTTP の要求に付ける Accept。"""


def _initialize(client: TestClient, headers: dict[str, str]) -> httpx.Response:
    """POST /mcp に initialize を送信する。"""
    return client.post("/mcp", json=MCP_INITIALIZE, headers={**MCP_ACCEPT, **headers})


class _ServerInfo(BaseModel):
    """MCP の接続の始めの応答の、サーバーの情報。"""

    name: str


class _InitializeResult(BaseModel):
    """MCP の接続の始めの応答の結果。"""

    server_info: _ServerInfo = Field(alias="serverInfo")


class _InitializeMessage(BaseModel):
    """MCP の接続の始めの応答のうち、テストで使用する項目。"""

    result: _InitializeResult


def _server_name(response: httpx.Response) -> str:
    """SSE の応答の、空でない最初の data の行から、サーバーの名前を読む。"""
    data = next(
        line.removeprefix("data:").strip()
        for line in response.text.splitlines()
        if line.startswith("data:") and line.removeprefix("data:").strip()
    )
    return _InitializeMessage.model_validate_json(data).result.server_info.name


def test_build_fastapi() -> None:
    """守りを通った開始が録音セッション管理へ届く（正常系）。"""
    # 準備
    client, session_manager = make_client()

    # 実行
    response = client.post("/sessions", json={"callback_url": CALLBACK_URL}, headers=AUTHORIZATION)

    # 検証
    assert response.status_code == 202
    assert response.json() == {"session_id": "session-1"}
    session_manager.start.assert_called_once_with(
        entry="api",
        callback_url=CALLBACK_URL,
        continuous=False,
        glossary_preset=None,
        options=None,
    )


@pytest.mark.parametrize("path", ["/docs", "/openapi.json"])
def test_build_fastapi_when_docs_requested(path: str) -> None:
    """文書のページを出さない（正常系）。"""
    # 準備
    client, _session_manager = make_client()

    # 実行
    response = client.get(path, headers=AUTHORIZATION)

    # 検証
    assert response.status_code == 404


def test_build_fastapi_when_web_disabled() -> None:
    """web_api が None ならブラウザの画面と API を持たない（正常系）。"""
    # 準備
    client, _session_manager = make_client_without_web()

    # 実行
    page = client.get("/web/")
    page_with_origin = client.get("/web/", headers={"Origin": "http://evil.example"})
    upload = client.post("/web/transcriptions")

    # 検証
    assert page.status_code == 404
    assert page_with_origin.status_code == 404
    assert upload.status_code == 404


def test_build_fastapi_when_mcp_requested() -> None:
    """トークンを確認した要求だけが MCP サーバーへ届く（正常系）。"""
    # 準備
    client, _session_manager = make_client()

    # 実行: with で開いて lifespan を動かす
    with client:
        accepted = _initialize(client, AUTHORIZATION)
        without_token = _initialize(client, {})
        with_origin = _initialize(client, {**AUTHORIZATION, "Origin": "http://evil.example"})

    # 検証
    assert accepted.status_code == 200
    assert _server_name(accepted) == "voice-paste"
    assert without_token.status_code == 401
    assert with_origin.status_code == 403


def test_build_fastapi_when_mcp_prompt_invalid(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """説明文を読み込めなくても、今の API を提供する（正常系）。"""
    from voice_paste.shared.errors import PromptError

    # 準備
    caplog.set_level(logging.ERROR)
    monkeypatch.setattr(
        "voice_paste.server.app.build_mcp_server",
        MagicMock(side_effect=PromptError("プロンプトファイルが無い（mcp/voice-paste）")),
    )
    client, _session_manager = make_client()

    # 実行
    with client:
        started = client.post(
            "/sessions", json={"callback_url": CALLBACK_URL}, headers=AUTHORIZATION
        )
        mcp = _initialize(client, AUTHORIZATION)

    # 検証
    assert started.status_code == 202
    assert mcp.status_code == 404
    [record] = [
        record
        for record in caplog.records
        if record.levelno == logging.ERROR and record.name.startswith("voice_paste")
    ]
    assert "プロンプトファイルが無い（mcp/voice-paste）" in record.getMessage()


def test_build_fastapi_when_mcp_added() -> None:
    """MCP のルートを加えても、無い経路と合わないメソッドの応答が変わらない（正常系）。"""
    # 準備
    client, _session_manager = make_client()

    # 実行
    with client:
        wrong_method = client.get("/sessions", headers=AUTHORIZATION)
        missing_path = client.get("/no-such-path", headers=AUTHORIZATION)

    # 検証
    assert wrong_method.status_code == 405
    assert missing_path.status_code == 404
    assert missing_path.headers["content-type"] == "application/problem+json"
