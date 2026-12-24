"""API サーバーの停止の猶予（api_graceful_shutdown）の非機能要件テスト。

本物の app を 127.0.0.1 で待ち受けさせ、MCP のセッションを始めて `GET /mcp` の SSE の応答を開いたまま、待ち受けを止めるまでの時間を測る。
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.glossary_helpers import GlossaryStack

STOP_LIMIT_SEC = 5.0
"""待ち受けのスレッドの終わりを待つ上限（秒）。"""

REQUEST_TIMEOUT_SEC = 10.0
"""MCP の要求の応答を待つ上限。"""

PROTOCOL_VERSION = "2025-06-18"

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
"""MCP の接続の始めの要求。"""

INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
"""MCP の接続の始めの終わりを知らせる通知。"""


def _open_session(client: httpx.Client, url: str) -> dict[str, str]:
    """MCP のセッションを始め、続く要求に付けるヘッダーを返す。"""
    response = client.post(url, json=INITIALIZE)
    assert response.status_code == 200
    headers = {
        "mcp-session-id": response.headers["mcp-session-id"],
        "mcp-protocol-version": PROTOCOL_VERSION,
    }
    assert client.post(url, json=INITIALIZED, headers=headers).status_code == 202
    return headers


def test_api_graceful_shutdown(glossary_stack: Callable[..., GlossaryStack]) -> None:
    """接続を開いたままの停止が、待ち受けのスレッドの待ちの上限より前に終わる（正常系）。"""
    # 準備
    stack = glossary_stack({"共通": [("くろーど", "Claude")]})
    headers = {
        "Authorization": f"Bearer {stack.token}",
        "Accept": "application/json, text/event-stream",
    }

    with httpx.Client(headers=headers, timeout=REQUEST_TIMEOUT_SEC) as client:
        session = _open_session(client, stack.url)
        with client.stream("GET", stack.url, headers=session) as opened:
            # 実行
            started = time.perf_counter()
            stack.runner.stop()
            elapsed = time.perf_counter() - started
            is_alive = stack.runner.is_alive()

    # 検証
    print(f"api_graceful_shutdown: {elapsed:.2f} sec")  # noqa: T201 測った値を実行の出力に残す
    assert opened.status_code == 200
    assert opened.headers["content-type"].startswith("text/event-stream")
    assert is_alive is False
    assert elapsed < STOP_LIMIT_SEC
