"""server/web_page.py（serve_web_page・mount_web_assets・WebAssetFiles）の単体テスト。

build_fastapi が組み込んだ画面の配信を、TestClient（base_url は 127.0.0.1:{ポート}）で確かめる。
"""

from __future__ import annotations

import json
import mimetypes
import re
from typing import TYPE_CHECKING, cast

import pytest

from tests.unit.voice_paste.server.helpers import make_web_client
from voice_paste.server.web_page import WEB_ASSETS_DIR_NAME, WEB_DIR

if TYPE_CHECKING:
    from pathlib import Path


WEB_SETTINGS_PATTERN = re.compile(
    r'<head>.*<script type="application/json" id="web-settings">(.*?)</script>.*</head>', re.DOTALL
)
"""head の中の、設定値を持つ script 要素。"""


def _embedded_settings(html: str) -> object:
    """画面の HTML に埋め込まれた設定値を、JSON として読む。"""
    found = WEB_SETTINGS_PATTERN.search(html)
    assert found is not None
    return cast("object", json.loads(found.group(1)))


def built_asset_url(pattern: str) -> str:
    """Vite がビルドした `server/web/assets/` の、名前にハッシュを持つ素材の URL を返却する。"""
    [asset] = (WEB_DIR / WEB_ASSETS_DIR_NAME).glob(pattern)
    return f"/web/assets/{asset.name}"


def test_serve_web_page(tmp_path: Path) -> None:
    """画面を返す（正常系）。"""
    # 準備
    client, _queue, _probe_audio = make_web_client(tmp_path)

    # 実行
    page = client.get("/web/", follow_redirects=False)
    moved = client.get("/web", follow_redirects=False)

    # 検証
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["cache-control"] == "no-cache"
    assert _embedded_settings(page.text) == {"request_timeout_sec": 60, "upload_timeout_sec": 600}
    assert moved.status_code == 307
    assert moved.headers["location"].endswith("/web/")


def test_render_web_page() -> None:
    """設定値を埋め込む（正常系）。"""
    from voice_paste.server.web_page import WebPageSettings, render_web_page

    # 準備
    settings = WebPageSettings(request_timeout_sec=60, upload_timeout_sec=600)

    # 実行
    html = render_web_page("<html><head></head><body></body></html>", settings)

    # 検証
    assert _embedded_settings(html) == {"request_timeout_sec": 60, "upload_timeout_sec": 600}


def test_render_web_page_when_no_head() -> None:
    """head が無い HTML を断る（異常系）。"""
    from voice_paste.server.web_page import WebPageSettings, render_web_page

    # 準備
    settings = WebPageSettings(request_timeout_sec=60, upload_timeout_sec=600)

    # 実行・検証
    with pytest.raises(ValueError, match="</head>"):
        render_web_page("<html></html>", settings)


def test_mount_web_assets(tmp_path: Path) -> None:
    """素材を返し、置き場所の外は 404（正常系）。"""
    # 準備
    client, _queue, _probe_audio = make_web_client(tmp_path)

    # 実行
    asset = client.get(built_asset_url("index-*.js"))
    outside = client.get("/web/assets/..%2F..%2Fapp.py")

    # 検証
    assert asset.status_code == 200
    assert asset.headers["content-type"] == "text/javascript; charset=utf-8"
    assert outside.status_code == 404
    assert outside.headers["content-type"].startswith("application/problem+json")


def test_file_response_when_registry_differs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """端末の mimetypes が別の型を返却しても、.js は JS_MEDIA_TYPE で返却する（正常系）。"""
    # 準備
    original_guess_type = mimetypes.guess_type

    def guess_type_like_runner(url: str, strict: bool = True) -> tuple[str | None, str | None]:
        """ランナーの Windows のレジストリと同じく .js に application/javascript を返却し、ほかは元の guess_type へ委ねる。"""
        if str(url).endswith(".js"):
            return "application/javascript", None
        return original_guess_type(url, strict)

    monkeypatch.setattr("starlette.responses.guess_type", guess_type_like_runner)
    client, _queue, _probe_audio = make_web_client(tmp_path)

    # 実行
    script = client.get(built_asset_url("index-*.js"))
    style = client.get(built_asset_url("index-*.css"))

    # 検証
    assert script.status_code == 200
    assert script.headers["content-type"] == "text/javascript; charset=utf-8"
    assert style.status_code == 200
    assert style.headers["content-type"].startswith("text/css")
