"""画面を配信する（GET /web/）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、httpx で叩く。ゲートウェイを通した構成（Host は localhost:{ポート}・トークン無し）で要求する。
"""

from __future__ import annotations

import logging
import re
from html.parser import HTMLParser

import pytest

from tests.integration.helpers import WEB_ORIGIN, Stack


def _gateway_headers(stack: Stack, **extra: str) -> dict[str, str]:
    """ゲートウェイを通した画面の要求のヘッダー（Host は localhost:{ポート}、Origin 無し）に extra を追加する。"""
    return {"Host": f"localhost:{stack.port}", **extra}


def test_normal(stack: Stack) -> None:
    """ゲートウェイを通した画面の要求に、画面の HTML を返す（正常系）。"""
    # 実行
    page = stack.http.get("/web/", headers=_gateway_headers(stack))
    asset_paths = re.findall(r'(?:src|href)="(assets/[^"]+)"', page.text)
    assets = [
        stack.http.get(f"/web/{path}", headers=_gateway_headers(stack)) for path in asset_paths
    ]

    # 検証
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert len(asset_paths) >= 2
    assert [asset.status_code for asset in assets] == [200] * len(assets)


def test_normal_when_allowed_origin(stack: Stack) -> None:
    """許す Origin が付いた画面の素材の要求を通す（正常系）。"""
    # 実行
    response = stack.http.get(
        "/web/assets/style.css", headers=_gateway_headers(stack, Origin=WEB_ORIGIN)
    )

    # 検証
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/css")


def test_error_when_origin_not_allowed(stack: Stack, caplog: pytest.LogCaptureFixture) -> None:
    """許す Origin に無い Origin が付いた要求を断る（異常系）。"""
    # 準備
    caplog.set_level(logging.WARNING)

    # 実行
    response = stack.http.get(
        "/web/", headers=_gateway_headers(stack, Origin="http://evil.example")
    )

    # 検証
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "http://evil.example" in caplog.text
    assert f"localhost:{stack.port}" in caplog.text


def test_error_when_host_not_loopback(stack: Stack) -> None:
    """Host が待ち受けのホストでない要求を断る（異常系）。"""
    # 実行
    response = stack.http.get("/web/", headers={"Host": "evil.example"})

    # 検証
    assert response.status_code == 403
    assert response.headers["content-type"].startswith("application/problem+json")


_VOID_TAGS = frozenset({"input", "img", "br", "meta", "link", "hr", "source"})


class _ElementCollector(HTMLParser):
    """画面の HTML から、id を持つ要素の属性と、その要素の中の文字を集める。"""

    def __init__(self) -> None:
        super().__init__()
        self.attrs: dict[str, dict[str, str | None]] = {}
        self.texts: dict[str, str] = {}
        self._open: list[str | None] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        element_id = attr_map.get("id")
        # id を持つ要素: 属性を覚え、中の文字を集め始める
        if element_id is not None:
            self.attrs[element_id] = attr_map
            self.texts[element_id] = ""
        # 閉じタグを持つ要素: 開いている要素の並びに追加する（id の無い要素は None で追加する）
        if tag not in _VOID_TAGS:
            self._open.append(element_id)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _VOID_TAGS and self._open:
            self._open.pop()

    def handle_data(self, data: str) -> None:
        # 開いている id を持つ要素の全てに、中の文字として追加する
        for element_id in self._open:
            if element_id is not None:
                self.texts[element_id] += data


def _collect_elements(stack: Stack) -> _ElementCollector:
    """配信した画面の HTML を参照し、id を持つ要素を集める。"""
    page = stack.http.get("/web/", headers=_gateway_headers(stack))
    assert page.status_code == 200
    collector = _ElementCollector()
    collector.feed(page.text)
    return collector


@pytest.mark.parametrize(
    ("label_id", "check_id", "name", "label"),
    [
        pytest.param("diarize-label", "diarize-check", "diarize", "話者分離", id="diarize_check"),
        pytest.param(
            "line-breaks-label", "line-breaks-check", "line_breaks", "改行", id="line_breaks_check"
        ),
    ],
)
def test_normal_option_check_label(
    stack: Stack, label_id: str, check_id: str, name: str, label: str
) -> None:
    """話者分離・改行のチェックのラベルと、送信する項目の名前を持つ（正常系）。"""
    # 実行
    elements = _collect_elements(stack)

    # 検証
    assert elements.texts[label_id].strip() == label
    assert elements.attrs[label_id].get("for") == check_id
    assert elements.attrs[check_id].get("type") == "checkbox"
    assert elements.attrs[check_id].get("name") == name


@pytest.mark.parametrize(
    "check_id",
    [
        pytest.param("diarize-check", id="diarize_check"),
        pytest.param("line-breaks-check", id="line_breaks_check"),
    ],
)
def test_normal_option_check_initial_value(stack: Stack, check_id: str) -> None:
    """端末に覚えた値が無いときの話者分離・改行のチェックはオフで、エンジンの情報を取得するまで出さない（正常系）。"""
    # 実行
    elements = _collect_elements(stack)

    # 検証
    assert "checked" not in elements.attrs[check_id]
    assert "hidden" in elements.attrs["option-row"]


def test_normal_engine_fetch_notice_label(stack: Stack) -> None:
    """エンジンの情報の取得失敗のメッセージの文言を role=status で持ち、取得に失敗するまで出さない（正常系）。"""
    # 実行
    elements = _collect_elements(stack)

    # 検証
    notice = elements.attrs["engine-fetch-notice"]
    assert elements.texts["engine-fetch-notice"].strip() == (
        "エンジンの情報を取得できませんでした。話者分離と改行は指定せずに送信します。"
    )
    assert notice.get("role") == "status"
    assert "hidden" in notice


@pytest.mark.parametrize(
    "path",
    [
        pytest.param("/web/assets/none.js", id="missing_file"),
        pytest.param("/web/assets/..%2F..%2Fsettings.yaml", id="outside_directory"),
    ],
)
def test_error_when_asset_not_found(stack: Stack, path: str) -> None:
    """画面の置き場所に無いパスと、置き場所の外を指すパスを 404 にする（異常系）。"""
    # 実行
    response = stack.http.get(path, headers=_gateway_headers(stack))

    # 検証
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize(
    "extra",
    [
        pytest.param({}, id="without_origin"),
        pytest.param({"Origin": "http://evil.example"}, id="not_allowed_origin"),
    ],
)
def test_error_when_running_on_linux(linux_stack: Stack, extra: dict[str, str]) -> None:
    """常駐サービスが Linux で動いているときは、Origin によらず 404 を返す（異常系）。"""
    # 実行
    response = linux_stack.http.get("/web/", headers=_gateway_headers(linux_stack, **extra))

    # 検証
    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
