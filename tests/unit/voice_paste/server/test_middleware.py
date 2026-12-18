"""server/middleware.py（RequestGuardMiddleware.__call__）の単体テスト。

純粋な ASGI middleware のため、次の ASGI アプリは呼ばれた回数を控えて 204 を返す関数にして、
scope・receive・send を直接渡して守りが通した・断ったかだけを確かめる。
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

import pytest
from pydantic import SecretStr

from tests.unit.voice_paste.server.helpers import PORT, TOKEN, WEB_ORIGIN

if TYPE_CHECKING:
    from starlette.types import Message, Receive, Scope, Send

VALID_HEADERS = {"host": f"127.0.0.1:{PORT}", "authorization": f"Bearer {TOKEN}"}


WEB_HEADERS = {"host": f"localhost:{PORT}"}
"""ゲートウェイを通した /web/ の要求のヘッダー（Host は localhost:{ポート}。トークンは付かない）。"""

NEXT_APP_STATUS = 204
"""次の ASGI アプリが返す応答の状態コード。"""


class _NextApp:
    """呼ばれた回数と受けた scope を控え、NEXT_APP_STATUS の応答を返す次の ASGI アプリ。"""

    def __init__(self) -> None:
        self.calls = 0
        self.scopes: list[Scope] = []

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        self.calls += 1
        self.scopes.append(scope)
        if scope["type"] == "http":
            await send({"type": "http.response.start", "status": NEXT_APP_STATUS, "headers": []})
            await send({"type": "http.response.body", "body": b""})


def _scope(headers: dict[str, str], method: str, path: str) -> Scope:
    """method と path の http の scope を、headers を付けて作る。"""
    return {
        "type": "http",
        "method": method,
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(key.encode(), value.encode()) for key, value in headers.items()],
        "scheme": "http",
        "server": ("127.0.0.1", PORT),
        "client": ("127.0.0.1", 50000),
        "http_version": "1.1",
    }


async def _receive() -> Message:
    """本文の無い要求の receive。"""
    return {"type": "http.request", "body": b"", "more_body": False}


def _run(scope: Scope, *, web_enabled: bool = True) -> tuple[list[Message], _NextApp]:
    """守りに scope を通し、send に渡された応答のメッセージと次の ASGI アプリを返す。

    web_enabled は、ブラウザの機能を組み込んだか（RequestGuardMiddleware の web_enabled）。
    """
    from voice_paste.server.middleware import RequestGuardMiddleware

    sent: list[Message] = []

    async def send(message: Message) -> None:
        sent.append(message)

    next_app = _NextApp()
    middleware = RequestGuardMiddleware(
        next_app,
        token=SecretStr(TOKEN),
        port=PORT,
        allowed_web_origins=[WEB_ORIGIN],
        web_enabled=web_enabled,
    )
    asyncio.run(middleware(scope, _receive, send))
    return sent, next_app


def _call(
    headers: dict[str, str],
    method: str = "POST",
    path: str = "/sessions",
    *,
    web_enabled: bool = True,
) -> tuple[int, _NextApp]:
    """守りに method と path の要求を headers つきで通し、送信された応答の状態コードと次の ASGI アプリを返す。"""
    sent, next_app = _run(_scope(headers, method, path), web_enabled=web_enabled)
    start = next(message for message in sent if message["type"] == "http.response.start")
    status: int = start["status"]
    return status, next_app


def test_call() -> None:
    """正しい要求は通す（正常系）。"""
    # 実行
    status, next_app = _call(VALID_HEADERS)

    # 検証
    assert next_app.calls == 1
    assert status == 204


def test_call_when_origin_present(caplog: pytest.LogCaptureFixture) -> None:
    """Origin 付きは 403（正常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    status, next_app = _call({**VALID_HEADERS, "origin": "http://evil.example"})

    # 検証
    assert status == 403
    assert next_app.calls == 0
    assert "WARNING" in caplog.text
    assert TOKEN not in caplog.text


def test_call_when_host_mismatch() -> None:
    """ほかの Host は 403（正常系）。"""
    # 実行
    status, next_app = _call({**VALID_HEADERS, "host": "evil.example"})

    # 検証
    assert status == 403
    assert next_app.calls == 0


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"host": f"127.0.0.1:{PORT}"}, id="no_authorization"),
        pytest.param(
            {"host": f"127.0.0.1:{PORT}", "authorization": "Bearer wrong-token"},
            id="wrong_token",
        ),
    ],
)
def test_call_when_token_mismatch(headers: dict[str, str]) -> None:
    """トークンが合わなければ 401（正常系）。"""
    # 実行
    status, next_app = _call(headers)

    # 検証
    assert status == 401
    assert next_app.calls == 0


def test_call_when_web_get_without_origin() -> None:
    """/web/ の下の Origin の無い GET はトークン無しで通す（正常系）。"""
    # 実行
    status, next_app = _call(WEB_HEADERS, method="GET", path="/web/")

    # 検証
    assert next_app.calls == 1
    assert status == 204


def test_call_when_web_post_with_allowed_origin() -> None:
    """/web/ の下の許す Origin の POST を通す（正常系）。"""
    # 実行
    status, next_app = _call(
        {**WEB_HEADERS, "origin": WEB_ORIGIN}, method="POST", path="/web/transcriptions"
    )

    # 検証
    assert next_app.calls == 1
    assert status == 204


def test_call_when_web_post_without_origin() -> None:
    """/web/ の下の Origin の無い POST をトークン無しで通す（正常系）。"""
    # 実行
    status, next_app = _call(WEB_HEADERS, method="POST", path="/web/transcriptions")

    # 検証
    assert next_app.calls == 1
    assert status == 204


@pytest.mark.parametrize(
    ("method", "path"),
    [
        pytest.param("POST", "/web/transcriptions", id="post"),
        pytest.param("GET", "/web/", id="get"),
    ],
)
def test_call_when_web_origin_not_allowed(method: str, path: str) -> None:
    """/web/ の下の許さない Origin は 403（異常系）。"""
    # 実行
    status, next_app = _call(
        {**WEB_HEADERS, "origin": "http://evil.example"}, method=method, path=path
    )

    # 検証
    assert status == 403
    assert next_app.calls == 0


def test_call_when_sessions_with_allowed_origin() -> None:
    """/web/ の外は許す Origin でも 403（異常系）。"""
    # 実行
    status, next_app = _call({**VALID_HEADERS, "origin": WEB_ORIGIN})

    # 検証
    assert status == 403
    assert next_app.calls == 0


def test_call_when_web_disabled() -> None:
    """ブラウザの機能が無ければ /web/ の下は Origin を見ずに次へ渡す（正常系）。"""
    # 実行
    status, next_app = _call(
        {**WEB_HEADERS, "origin": "http://evil.example"}, "GET", "/web/", web_enabled=False
    )

    # 検証
    assert next_app.calls == 1
    assert status == 204


def test_call_when_not_http() -> None:
    """http でない scope は確認せずに次へ引き渡す（正常系）。"""
    # 準備
    scope: Scope = {"type": "lifespan"}

    # 実行
    sent, next_app = _run(scope)

    # 検証
    assert next_app.scopes == [scope]
    assert sent == []
