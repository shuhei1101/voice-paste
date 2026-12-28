"""録音セッションとブラウザの文字起こしの route・画面の配信・MCP サーバー・要求の守り・本文の上限・例外ハンドラを組み込んだ FastAPI の app を組み立てる。"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

from fastapi import FastAPI

from voice_paste.features.session import SessionApiDeps, router
from voice_paste.features.web_transcription import WebApiDeps
from voice_paste.features.web_transcription import router as web_router
from voice_paste.server.body_limit import BodyLimitMiddleware
from voice_paste.server.error_handlers import register_exception_handlers
from voice_paste.server.mcp_server import build_mcp_server
from voice_paste.server.middleware import RequestGuardMiddleware
from voice_paste.server.web_page import WebPageSettings, mount_web_assets, web_page_router
from voice_paste.shared.errors import PromptError

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Sequence

    from mcp.server.mcpserver import MCPServer
    from pydantic import SecretStr

    from voice_paste.features.correction import GlossaryToolDeps

logger = logging.getLogger(__name__)


def build_fastapi(
    session_api: SessionApiDeps,
    token: SecretStr,
    port: int,
    *,
    glossary_tools: GlossaryToolDeps,
    web_api: WebApiDeps | None,
    allowed_web_origins: Sequence[str],
    web_page_settings: WebPageSettings,
) -> FastAPI:
    """文書のページを持たない app に、route・画面の配信・MCP サーバー・例外ハンドラ・本文の上限・要求の守りを組み込んで返す。"""
    # 1. MCP サーバーを作り、自動で作られる文書のページ（docs・redoc・openapi.json）を持たない app を作る
    mcp_server = _build_mcp_server_or_none(glossary_tools)
    # session_manager は、/mcp のルートを持つアプリを作った後に使用できる
    mcp_routes = [] if mcp_server is None else mcp_server.streamable_http_app().routes

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        """app が動いている間、MCP サーバーの接続の管理を動かす。"""
        # 組み込んでいない: 何も動かさない
        if mcp_server is None:
            yield
            return
        async with mcp_server.session_manager.run():
            yield

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    # 2. 録音セッションの API の依存を置き、録音セッションの route を集める
    app.state.session_api = session_api
    app.include_router(router)

    # 3. ブラウザの機能を組み込むか（web_api が None の OS では組み込まず、/web/ の下は route が無いため 404 になる）
    if web_api is not None:
        # 組み込む: ブラウザの API の依存と画面へ引き渡す設定値を置き、ブラウザの文字起こしの route と画面の配信を集めて、画面の素材を組み込む
        app.state.web_api = web_api
        app.state.web_page_settings = web_page_settings
        app.include_router(web_router)
        app.include_router(web_page_router)
        mount_web_assets(app)

    # 3a. /mcp のルートだけを加える（`/` への Mount は、ほかの経路の 404・405 の応答を変える）
    app.router.routes.extend(mcp_routes)

    # 4. 例外ハンドラを登録する
    register_exception_handlers(app)

    # 5. 本文の上限を組み込む
    app.add_middleware(BodyLimitMiddleware)

    # 6. 要求の守りをトークン・ポート・許す Origin・ブラウザの機能を組み込んだかつきで組み込む（最後に追加するため、本文の上限より先に動き、断る要求の本文を読まない）
    app.add_middleware(
        RequestGuardMiddleware,
        token=token,
        port=port,
        allowed_web_origins=allowed_web_origins,
        web_enabled=web_api is not None,
    )
    return app


def _build_mcp_server_or_none(glossary_tools: GlossaryToolDeps) -> MCPServer | None:
    """MCP サーバーを作る。説明文を読み込めなければ、録音と今の API を止めないよう、組み込まずに続ける。"""
    try:
        return build_mcp_server(glossary_tools)
    except PromptError as error:
        logger.exception("MCP サーバーを組み込めなかった（%s）", error)
        return None
