"""PoC のサーバー。今の build_fastapi・ApiServerRunner に MCP を組み込み、停止の合図のファイルで stop() を測定する。

使い方: pythonw server.py {none|mount|route|route-nosub} {ポート} {停止の猶予の秒数か exit か -}
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from voice_paste.features.session.types import SessionApiDeps
from voice_paste.server.app import build_fastapi
from voice_paste.server.runner import ApiServerRunner
from voice_paste.server.token import create_token, write_token_file

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from fastapi import FastAPI

variant, port, grace = sys.argv[1], int(sys.argv[2]), sys.argv[3]
DATA_DIR = Path(os.environ["LOCALAPPDATA"]) / "voice-paste-poc-404"
logging.basicConfig(
    filename=DATA_DIR / "server.log",
    level=logging.INFO,
    encoding="utf-8",
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)
logger = logging.getLogger("poc")

# route-nosub は subscriptions/listen を提供しない（ツールの一覧は動作中に変わらない）
mcp = MCPServer(
    "voice-paste-poc",
    instructions="PoC 用のサーバー",
    subscriptions=False if variant == "route-nosub" else None,
)
notes: list[str] = []


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True))
def poc_read() -> str:
    """サーバーの PID と、書き込まれた値を返却する。"""
    return json.dumps({"pid": os.getpid(), "notes": notes}, ensure_ascii=False)


@mcp.tool()
def poc_write(value: str) -> str:
    """値を 1 件書き込む。"""
    notes.append(value)
    return f"書き込んだ: {value}"


def embed(app: FastAPI) -> None:
    """MCP の app を variant の方法で組み込み、session manager を app の lifespan で動かす。"""
    sub = mcp.streamable_http_app()
    if variant == "mount":
        app.mount("/", sub)
    else:
        # sub の持つ /mcp の Route だけを追加する
        app.router.routes.extend(sub.routes)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    app.router.lifespan_context = lifespan


manager = MagicMock()
manager.start.return_value = SimpleNamespace(id="session-1")
from voice_paste.shared.errors import SessionNotFoundError  # noqa: E402

manager.stop.side_effect = SessionNotFoundError("録音セッションが無い")
token = create_token()
app = build_fastapi(
    SessionApiDeps(
        session_manager=manager,
        is_callback_allowed=lambda _url: True,
        glossary_preset_exists=lambda _name: True,
        check_options=lambda _options: None,
    ),
    token,
    port,
    web_api=MagicMock(),
    allowed_web_origins=[],
)
if variant != "none":
    embed(app)
runner = ApiServerRunner(app, port)
if grace not in ("-", "exit"):
    runner._server.config.timeout_graceful_shutdown = int(grace)  # noqa: SLF001

started = runner.start(10)
write_token_file(DATA_DIR / "api_token", port, token)
result: dict[str, object] = {
    "variant": variant,
    "grace": grace,
    "exe": sys.executable,
    "python": sys.version.split()[0],
    "stdout_is_none": sys.stdout is None,
    "pid": os.getpid(),
    "started": started,
}
(DATA_DIR / "started.json").write_text(json.dumps(result), encoding="utf-8")
stop_file = DATA_DIR / "stop"
while started and not stop_file.exists():
    time.sleep(0.05)
stop_file.unlink(missing_ok=True)
begin = time.monotonic()
if grace == "exit":
    # sse-starlette が停止の検出に使用する Server.handle_exit を、stop() の前に呼ぶ
    runner._server.handle_exit(signal.SIGTERM, None)  # noqa: SLF001
runner.stop()
result |= {"stop_sec": round(time.monotonic() - begin, 3), "alive_after_stop": runner.is_alive()}
(DATA_DIR / "stopped.json").write_text(json.dumps(result), encoding="utf-8")
logger.info("終了 %s", result)
