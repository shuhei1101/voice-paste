"""外の端末のブラウザで開く画面（`GET /web/`）と、画面が読む素材（`/web/assets/`）の配信。"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, cast

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

if TYPE_CHECKING:
    import os

    from starlette.responses import Response
    from starlette.types import Scope

WEB_DIR: Path = Path(__file__).parent / "web"
"""画面の HTML と素材をパッケージに同梱した場所。"""

WEB_PAGE_FILE: str = "index.html"
"""画面の HTML のファイル名。"""

WEB_ASSETS_DIR_NAME: str = "assets"
"""画面が読む JS・CSS を置くフォルダの名前（`/web/assets/` に組み込む）。"""

JS_MEDIA_TYPE: str = "text/javascript; charset=utf-8"
"""`/web/assets/` の下の `.js` の Content-Type。端末の `mimetypes`（Windows ではレジストリの値）に依らず RFC 9239 の型にする。"""

WEB_SETTINGS_ELEMENT_ID: str = "web-settings"
"""画面へ引き渡す設定値の JSON を持つ script 要素の id。画面の `web-settings.ts` と同じ値にする。"""

HEAD_END_TAG: str = "</head>"
"""設定値の要素を、直前に加えるタグ。"""

web_page_router = APIRouter()


@dataclass(frozen=True, slots=True, kw_only=True)
class WebPageSettings:
    """外の端末の画面へ引き渡す設定値。項目の名前が、画面の読む JSON のキーになる。"""

    request_timeout_sec: float
    """情報の取得の応答を待つ上限の秒数。"""

    upload_timeout_sec: float
    """音声の送信を始めてから、受け付けの応答を受け取るまで待つ上限の秒数。"""


def render_web_page(html: str, settings: WebPageSettings) -> str:
    """画面の HTML の `</head>` の前に、設定値の JSON を持つ script 要素を加える。"""
    # ビルドした画面の誤り
    if HEAD_END_TAG not in html:
        msg = f"画面の HTML に {HEAD_END_TAG} が無い"
        raise ValueError(msg)
    # 値は数値だけのため、HTML のエスケープは要らない
    element = (
        f'<script type="application/json" id="{WEB_SETTINGS_ELEMENT_ID}">'
        f"{json.dumps(asdict(settings))}</script>"
    )
    return html.replace(HEAD_END_TAG, f"{element}{HEAD_END_TAG}", 1)


def get_web_page_settings(request: Request) -> WebPageSettings:
    """app に置いた、画面へ引き渡す設定値を返却する。"""
    app = cast("FastAPI", request.app)
    return cast("WebPageSettings", app.state.web_page_settings)


@web_page_router.get("/web/")
def serve_web_page(
    settings: Annotated[WebPageSettings, Depends(get_web_page_settings)],
) -> HTMLResponse:
    """同梱した画面の HTML に設定値を埋め込み、キャッシュさせずに返す。"""
    html = (WEB_DIR / WEB_PAGE_FILE).read_text(encoding="utf-8")
    return HTMLResponse(render_web_page(html, settings), headers={"Cache-Control": "no-cache"})


@web_page_router.get("/web")
def redirect_web_page() -> RedirectResponse:
    """末尾の `/` が無い `/web` を `/web/` へ移す。"""
    return RedirectResponse("/web/", status_code=307)


class WebAssetFiles(StaticFiles):
    """`.js` の Content-Type を JS_MEDIA_TYPE に固定する StaticFiles。"""

    def file_response(
        self,
        full_path: os.PathLike[str] | str,
        stat_result: os.stat_result,
        scope: Scope,
        status_code: int = 200,
    ) -> Response:
        """StaticFiles の応答のうち、`.js` で Content-Type を持つもの（304 は持たない）の Content-Type を JS_MEDIA_TYPE に変更する。"""
        response = super().file_response(full_path, stat_result, scope, status_code)
        if Path(full_path).suffix == ".js" and "content-type" in response.headers:
            response.headers["content-type"] = JS_MEDIA_TYPE
        return response


def mount_web_assets(app: FastAPI) -> None:
    """`/web/assets` に同梱した素材を組み込む（`.js` は JS_MEDIA_TYPE で返却する。置き場所の外を指す `..` と無いファイルは StaticFiles が 404 にする）。"""
    app.mount(
        "/web/assets",
        WebAssetFiles(directory=WEB_DIR / WEB_ASSETS_DIR_NAME),
        name="web_assets",
    )
