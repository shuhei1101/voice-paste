"""画面を配信する（GET /web/）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、httpx で叩く。ゲートウェイを通した構成（Host は localhost:{ポート}・トークン無し）で要求する。
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from html.parser import HTMLParser
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

from tests.integration.helpers import (
    WEB_ORIGIN,
    EngineReply,
    Stack,
    UploadReply,
    WebPage,
    write_silent_wav,
)

if TYPE_CHECKING:
    from pathlib import Path

type OpenWebPage = Callable[..., WebPage]
"""conftest の web_page が返す、画面をブラウザで開く関数。"""

DIARIZE_KEY = "voice-paste.diarize"
"""端末（localStorage）に話者分離のチェックを覚えるキー。"""

LINE_BREAKS_KEY = "voice-paste.line_breaks"
"""端末（localStorage）に改行のチェックを覚えるキー。"""

UNSUPPORTED_DIARIZE = UploadReply(
    status=422, body={"detail": "今のエンジンは diarize に対応していません"}
)
"""エンジンが話者分離に対応していないときの、音声の送信の応答。"""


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
    ("supports_diarize", "supports_line_breaks", "diarize_shown", "line_breaks_shown", "row_shown"),
    [
        pytest.param(True, True, True, True, True, id="both"),
        pytest.param(True, False, True, False, True, id="diarize_only"),
        pytest.param(False, True, False, True, True, id="line_breaks_only"),
        pytest.param(False, False, False, False, False, id="neither"),
    ],
)
def test_normal_option_check_visible_when(
    web_page: OpenWebPage,
    supports_diarize: bool,
    supports_line_breaks: bool,
    diarize_shown: bool,
    line_breaks_shown: bool,
    row_shown: bool,
) -> None:
    """取得したエンジンの情報が対応している話者分離・改行のチェックだけを出す（正常系）。"""
    # 実行
    opened = web_page(
        engine=[
            EngineReply(
                supports_diarize=supports_diarize, supports_line_breaks=supports_line_breaks
            )
        ]
    )

    # 検証
    page = opened.page
    expect(page.locator("#diarize-label")).to_be_visible(visible=diarize_shown)
    expect(page.locator("#line-breaks-label")).to_be_visible(visible=line_breaks_shown)
    expect(page.locator("#option-row")).to_be_visible(visible=row_shown)
    expect(page.locator("#engine-fetch-notice")).to_be_hidden()


@pytest.mark.parametrize(
    "status",
    [
        pytest.param(403, id="forbidden"),
        pytest.param(503, id="unavailable"),
    ],
)
def test_normal_engine_fetch_notice_visible_when(web_page: OpenWebPage, status: int) -> None:
    """エンジンの情報を取得できないとき、取得失敗のメッセージを出し、話者分離・改行のチェックを出さない（正常系）。"""
    # 実行
    opened = web_page(engine=[EngineReply(status=status)])

    # 検証
    page = opened.page
    expect(page.locator("#engine-fetch-notice")).to_be_visible()
    expect(page.locator("#option-row")).to_be_hidden()


@pytest.mark.parametrize(
    "check_id",
    [
        pytest.param("diarize-check", id="diarize_check"),
        pytest.param("line-breaks-check", id="line_breaks_check"),
    ],
)
def test_normal_option_check_enabled_when(web_page: OpenWebPage, check_id: str) -> None:
    """録音中・一時停止中は話者分離・改行のチェックを押せず、押せない理由を「録音中は変更不可」で伝える（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page
    check = page.locator(f"#{check_id}")
    expect(check).to_be_enabled()

    # 実行
    page.locator("#record-button").click()
    expect(page.locator("#recorder")).to_be_visible()
    recording_disabled = check.is_disabled()
    recording_described = check.get_attribute("aria-describedby")
    page.locator("#pause-button").click()
    expect(page.locator("#pause-label")).to_have_text("再開")

    # 検証
    assert recording_disabled is True
    assert recording_described == "preset-help"
    expect(check).to_be_disabled()
    expect(check).to_have_attribute("aria-describedby", "preset-help")


@pytest.mark.parametrize(
    ("check_id", "key"),
    [
        pytest.param("diarize-check", DIARIZE_KEY, id="diarize_check"),
        pytest.param("line-breaks-check", LINE_BREAKS_KEY, id="line_breaks_check"),
    ],
)
def test_normal_option_check_action(web_page: OpenWebPage, check_id: str, key: str) -> None:
    """話者分離・改行のチェックを変えたら、その値を端末（localStorage）に覚える（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page

    # 実行
    page.locator(f"#{check_id}").check()
    stored_on = page.evaluate(f"localStorage.getItem('{key}')")
    page.locator(f"#{check_id}").uncheck()
    stored_off = page.evaluate(f"localStorage.getItem('{key}')")

    # 検証
    assert stored_on == "1"
    assert stored_off == "0"


@pytest.mark.parametrize(
    ("check_id", "key"),
    [
        pytest.param("diarize-check", DIARIZE_KEY, id="diarize_check"),
        pytest.param("line-breaks-check", LINE_BREAKS_KEY, id="line_breaks_check"),
    ],
)
def test_normal_option_check_retained_state(web_page: OpenWebPage, check_id: str, key: str) -> None:
    """端末に覚えたチェックを、画面を開き直したときに戻す（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page
    page.locator(f"#{check_id}").check()

    # 実行
    opened.load(reload=True)

    # 検証
    expect(page.locator(f"#{check_id}")).to_be_checked()
    assert page.evaluate(f"localStorage.getItem('{key}')") == "1"


def test_normal_option_check_retained_state_when_not_supported(web_page: OpenWebPage) -> None:
    """エンジンが対応せずチェックを出さないときも、端末に覚えた値を変えない（正常系）。"""
    # 準備
    stored = {DIARIZE_KEY: "1", LINE_BREAKS_KEY: "1"}

    # 実行
    opened = web_page(
        engine=[EngineReply(supports_diarize=False, supports_line_breaks=False)], stored=stored
    )

    # 検証
    page = opened.page
    expect(page.locator("#option-row")).to_be_hidden()
    assert page.evaluate(f"localStorage.getItem('{DIARIZE_KEY}')") == "1"
    assert page.evaluate(f"localStorage.getItem('{LINE_BREAKS_KEY}')") == "1"


@pytest.mark.parametrize(
    ("engine", "stored", "expected"),
    [
        pytest.param(
            EngineReply(),
            {},
            {"glossary_preset": ""},
            id="both_off",
        ),
        pytest.param(
            EngineReply(),
            {DIARIZE_KEY: "1", LINE_BREAKS_KEY: "0"},
            {"glossary_preset": "", "diarize": "true"},
            id="diarize_on",
        ),
        pytest.param(
            EngineReply(),
            {DIARIZE_KEY: "0", LINE_BREAKS_KEY: "1"},
            {"glossary_preset": "", "line_breaks": "true"},
            id="line_breaks_on",
        ),
        pytest.param(
            EngineReply(),
            {DIARIZE_KEY: "1", LINE_BREAKS_KEY: "1"},
            {"glossary_preset": "", "diarize": "true", "line_breaks": "true"},
            id="both_on",
        ),
        pytest.param(
            EngineReply(supports_diarize=False, supports_line_breaks=False),
            {DIARIZE_KEY: "1", LINE_BREAKS_KEY: "1"},
            {"glossary_preset": ""},
            id="on_but_not_shown",
        ),
    ],
)
def test_normal_option_check_target(
    web_page: OpenWebPage,
    tmp_path: Path,
    engine: EngineReply,
    stored: dict[str, str],
    expected: dict[str, str],
) -> None:
    """ファイル送信で、出していてオンの話者分離・改行のチェックだけを true で付け、それ以外は項目を付けない（正常系）。"""
    # 準備
    opened = web_page(engine=[engine], stored=stored)
    audio = write_silent_wav(tmp_path / "sample.wav", 1.0)

    # 実行
    opened.page.locator("#file-input").set_input_files(audio)
    expect(opened.page.locator("#results .result")).to_have_count(1)

    # 検証
    assert opened.uploads == [expected]


def test_normal_option_check_target_when_recorded(web_page: OpenWebPage) -> None:
    """録音停止・送信でも、オンの話者分離・改行のチェックを true で付ける（正常系）。"""
    # 準備
    opened = web_page(stored={DIARIZE_KEY: "1", LINE_BREAKS_KEY: "1"})
    page = opened.page
    page.locator("#record-button").click()
    expect(page.locator("#recorder")).to_be_visible()

    # 実行
    page.locator("#stop-button").click()
    expect(page.locator("#kept-state")).to_have_text("送信済み")

    # 検証
    assert opened.uploads == [{"glossary_preset": "", "diarize": "true", "line_breaks": "true"}]


def test_error_when_option_unsupported_recorded(web_page: OpenWebPage) -> None:
    """録った音声の送信がエンジンの対応していない話者分離で 422 になったら、未送信のまま残し、エンジンの情報を取り直してエラーを出す（異常系）。"""
    # 準備
    opened = web_page(
        engine=[EngineReply(), EngineReply(supports_diarize=False)],
        upload=UNSUPPORTED_DIARIZE,
        stored={DIARIZE_KEY: "1"},
    )
    page = opened.page
    page.locator("#record-button").click()
    expect(page.locator("#recorder")).to_be_visible()

    # 実行
    page.locator("#stop-button").click()
    expect(page.locator("#send-error")).to_be_visible()

    # 検証
    expect(page.locator("#send-error-title")).to_have_text("非対応のオプション")
    expect(page.locator("#send-error-body")).to_have_text(
        "今のエンジンは話者分離に対応していないため、録った音声は未送信です。指定を確認して、再送信してください。"
    )
    expect(page.locator("#kept-state")).to_have_text("未送信")
    expect(page.locator("#resend-button")).to_be_visible()
    expect(page.locator("#diarize-label")).to_be_hidden()
    expect(page.locator("#line-breaks-label")).to_be_visible()
    assert opened.engine_requests == 2
    assert page.evaluate(f"localStorage.getItem('{DIARIZE_KEY}')") == "1"


def test_error_when_option_unsupported_file(web_page: OpenWebPage, tmp_path: Path) -> None:
    """選んだファイルの送信がエンジンの対応していない話者分離で 422 になったら、エンジンの情報を取り直してファイル名つきのエラーを出す（異常系）。"""
    # 準備
    opened = web_page(
        engine=[EngineReply(), EngineReply(supports_diarize=False)],
        upload=UNSUPPORTED_DIARIZE,
        stored={DIARIZE_KEY: "1"},
    )
    page = opened.page
    audio = write_silent_wav(tmp_path / "sample.wav", 1.0)

    # 実行
    page.locator("#file-input").set_input_files(audio)
    expect(page.locator("#send-error")).to_be_visible()

    # 検証
    expect(page.locator("#send-error-title")).to_have_text("非対応のオプション")
    expect(page.locator("#send-error-body")).to_have_text(
        "今のエンジンは話者分離に対応していないため、sample.wav は未送信です。指定を確認して、ファイルをもう一度選択してください。"
    )
    expect(page.locator("#diarize-label")).to_be_hidden()
    expect(page.locator("#results .result")).to_have_count(0)
    assert opened.engine_requests == 2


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
