"""画面を配信する（GET /web/）の結合テスト。

本物の app を 127.0.0.1 の空きポートに立て、httpx で叩く。ゲートウェイを通した構成（Host は localhost:{ポート}・トークン無し）で要求する。
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, cast

import pytest
from playwright.sync_api import expect

from tests.integration.helpers import (
    WEB_ORIGIN,
    EngineReply,
    Stack,
    UploadReply,
    WebPage,
)
from tests.support.audio import write_silent_wav
from tests.support.settings import make_settings

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import FloatRect, Locator, Page

    from voice_paste.shared.settings import Settings

type OpenWebPage = Callable[..., WebPage]
"""conftest の web_page が返す、画面をブラウザで開く関数。"""

DIARIZE_KEY = "voice-paste.diarize"
"""端末（localStorage）に話者分離のチェックを覚えるキー。"""

LINE_BREAKS_KEY = "voice-paste.line_breaks"
"""端末（localStorage）に改行のチェックを覚えるキー。"""

RESULTS_KEY = "voice-paste.results"
"""端末（localStorage）に結果の一覧を覚えるキー。"""

BROKEN_RESULTS = json.dumps(
    [
        {
            "job_id": "broken",
            "state": "done",
            "source": "a.mp3",
            "duration_sec": None,
            "sent_at": "not-a-date",
            "text": "x",
        }
    ]
)
"""送信日時を日時として読めない結果の一覧。画面は日時を表示するときに例外を投げ、描画のエラーを出す。"""

LONG_RESULT = json.dumps(
    [
        {
            "job_id": "done",
            "state": "done",
            "source": "a.mp3",
            "duration_sec": None,
            "sent_at": "2099-01-01T00:00:00+00:00",
            "text": "あ" * 2000,
        }
    ]
)
"""起こした文字が 5 行を超え、「続きを読む」を出す結果の一覧。保存日時は、保存の期限で削除されない日時にする。"""

LONG_SOURCE_RESULT = json.dumps(
    [
        {
            "job_id": "done",
            "state": "done",
            "source": "a" * 120 + ".mp3",
            "duration_sec": None,
            "sent_at": "2099-01-01T00:00:00+00:00",
            "text": "x",
        }
    ]
)
"""元の音声の名前が長い結果の一覧。保存日時は、保存の期限で削除されない日時にする。"""

WAITING_RESULT = json.dumps(
    [
        {
            "job_id": "waiting",
            "state": "queued",
            "source": "a.mp3",
            "duration_sec": None,
            "sent_at": "2099-01-01T00:00:00+00:00",
            "text": None,
        }
    ]
)
"""文字起こし待ちの結果の一覧。画面は開いたときから結果を取りに行く。"""

HUNG_ALWAYS = 1000
"""応答を返さない回数。テストの間の全ての要求に応答しない。"""

PRESET_KEY = "voice-paste.glossary_preset"
"""端末（localStorage）に用語集のプリセットの選択を覚えるキー。"""

UNBROKEN_NAME = "customer_support_glossary_" * 8
"""切れ目の無い 208 文字の名前。"""

UNBROKEN_FILE = f"{UNBROKEN_NAME}.mp3"
"""切れ目の無い長い名前の音声ファイル。"""

DENY_CLIPBOARD = """() => {
  navigator.clipboard.writeText = () => Promise.reject(new DOMException('denied', 'NotAllowedError'));
}"""
"""クリップボードへの書き込みを拒否する JavaScript。"""

READ_OVERFLOWING_TEXTS = """(root) => [root, ...root.querySelectorAll('*')]
  .filter((element) => getComputedStyle(element).display !== 'inline')
  .filter((element) => element.scrollWidth > element.clientWidth)
  .map((element) => element.textContent)"""
"""中身が枠の幅からはみ出す要素の文字の並びを読む JavaScript（要素自身と子孫を調べる）。"""

RENDER_ERROR_LOG = "app:error-boundary"
"""描画のエラーを書き込むロガーの部品の名前（ブラウザのコンソールの JSON の component）。"""

UNSUPPORTED_DIARIZE = UploadReply(
    status=422, body={"detail": "今のエンジンは diarize に対応していません"}
)
"""エンジンが話者分離に対応していないときの、音声の送信の応答。"""

SEND_FAILED = UploadReply(status=503, body={"detail": "文字起こしを受け付けられません"})
"""音声の送信が失敗するときの応答。"""

EMPTY_RESULT = json.dumps(
    [
        {
            "job_id": "done",
            "state": "done",
            "source": "a.mp3",
            "duration_sec": None,
            "sent_at": "2099-01-01T00:00:00+00:00",
            "text": "",
        }
    ]
)
"""起こした文字が空の結果の一覧。保存日時は、保存の期限で削除されない日時にする。"""

RECORDER_BUTTONS = ("stop_button", "pause_button", "discard_button")
"""録音中の表示の操作（録音停止・送信、一時停止・再開、破棄）。"""

READ_CLIPPED_LABELS = """(names) => names.filter((name) => {
  const button = document.querySelector(`[data-element="${name}"]`);
  const parts = ['.mantine-Button-inner', '.mantine-Button-label'].map((part) => button.querySelector(part));
  return parts.some((part) => part.scrollWidth > part.clientWidth);
})"""
"""文言が省略されている（中身が枠からはみ出す）ボタンの要素名の並びを読む JavaScript。"""


READ_WAVEFORM_BARS = """(start) => {
  const canvas = document.querySelector('[data-element="recording_waveform"]');
  if (canvas === null || canvas.width === 0) return [];
  const { width, height } = canvas;
  const { data } = canvas.getContext('2d').getImageData(0, 0, width, height);
  const bars = [];
  for (let x = start < 0 ? width + start : start; x >= 1 && x + 1 < width; x += start < 0 ? -5 : 5) {
    const painted = Array.from({ length: height }, (_, y) => data[(y * width + x) * 4 + 3] > 0);
    const center = (Math.floor(height / 2) * width + x) * 4;
    bars.push({ height: painted.filter(Boolean).length, color: data.slice(center, center + 3).join(',') });
  }
  return bars;
}"""
"""波形の棒ごとの塗られた高さと中央の色を読む JavaScript。start は初めの棒の中央の列で、負なら右端から左へ、正なら左端から右へ、棒の間隔（5 px）ずつ読む。"""


def _gateway_headers(stack: Stack, **extra: str) -> dict[str, str]:
    """ゲートウェイを通した画面の要求のヘッダー（Host は localhost:{ポート}、Origin 無し）に extra を追加する。"""
    return {"Host": f"localhost:{stack.port}", **extra}


def _asset_paths(stack: Stack) -> list[str]:
    """配信した画面の HTML が読み込む `/web/assets/` の下のパス（Vite のビルドの出力。名前にハッシュを持つ）。"""
    page = stack.http.get("/web/", headers=_gateway_headers(stack))
    assert page.status_code == 200
    return re.findall(r'(?:src|href)="(/web/assets/[^"]+)"', page.text)


def _element(name: str) -> str:
    """画面設計の要素の id を持つ要素の CSS セレクタ。"""
    return f'[data-element="{name}"]'


def _fail_to_send_recording(page: Page) -> None:
    """録音して送信し、送信の失敗で端末内の音声が残るまで待つ（音声の送信の応答は SEND_FAILED にしておく）。"""
    page.locator(_element("record_button")).click()
    page.locator(_element("stop_button")).click()
    expect(page.locator(_element("kept_state"))).to_have_text("送信失敗")


def test_normal(stack_with_settings: Callable[[Settings], Stack]) -> None:
    """ゲートウェイを通した画面の要求に、設定値を埋め込んだ画面の HTML を返す（正常系）。"""
    # 準備: 応答と送信のタイムアウトを、既定と違う値にする
    stack = stack_with_settings(
        make_settings(api={"web": {"timeouts": {"request_sec": 12, "upload_sec": 34}}})
    )

    # 実行
    page = stack.http.get("/web/", headers=_gateway_headers(stack))
    asset_paths = _asset_paths(stack)
    assets = [stack.http.get(path, headers=_gateway_headers(stack)) for path in asset_paths]

    # 検証
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert len(asset_paths) >= 2
    assert [asset.status_code for asset in assets] == [200] * len(assets)
    embedded = re.search(
        r'<script type="application/json" id="web-settings">(.*?)</script>', page.text
    )
    assert embedded is not None
    assert cast("dict[str, float]", json.loads(embedded[1])) == {
        "request_timeout_sec": 12,
        "upload_timeout_sec": 34,
    }


def test_normal_when_allowed_origin(stack: Stack) -> None:
    """許す Origin が付いた画面の素材の要求を通す（正常系）。"""
    # 実行
    [style_path] = [path for path in _asset_paths(stack) if path.endswith(".css")]
    response = stack.http.get(style_path, headers=_gateway_headers(stack, Origin=WEB_ORIGIN))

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


CHECK_LABELS = [
    pytest.param("話者分離", id="diarize_check"),
    pytest.param("改行", id="line_breaks_check"),
]
"""話者分離・改行のチェックのラベル。"""


@pytest.mark.parametrize("label", CHECK_LABELS)
def test_normal_option_check_label(web_page: OpenWebPage, label: str) -> None:
    """話者分離・改行のチェックを、ラベルを名前に持つチェックボックスとして出す（正常系）。"""
    # 実行
    opened = web_page()

    # 検証
    check = opened.page.get_by_role("checkbox", name=label, exact=True)
    expect(check).to_be_visible()
    expect(check).to_have_attribute("type", "checkbox")


@pytest.mark.parametrize("label", CHECK_LABELS)
def test_normal_option_check_initial_value(web_page: OpenWebPage, label: str) -> None:
    """端末に覚えた値が無いときの話者分離・改行のチェックはオフ（正常系）。"""
    # 実行
    opened = web_page()

    # 検証
    expect(opened.page.get_by_role("checkbox", name=label, exact=True)).not_to_be_checked()


def test_normal_engine_fetch_notice_label(web_page: OpenWebPage) -> None:
    """エンジンの情報の取得失敗のメッセージを、文言と role=status で出す（正常系）。"""
    # 実行
    opened = web_page(engine=[EngineReply(status=503)])

    # 検証
    notice = opened.page.locator(_element("engine_fetch_notice"))
    expect(notice).to_have_text(
        "エンジンの情報を取得できませんでした。話者分離と改行は指定せずに送信します。"
    )
    expect(notice).to_have_attribute("role", "status")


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
    expect(page.get_by_role("checkbox", name="話者分離", exact=True)).to_be_visible(
        visible=diarize_shown
    )
    expect(page.get_by_role("checkbox", name="改行", exact=True)).to_be_visible(
        visible=line_breaks_shown
    )
    expect(page.locator(_element("option_row"))).to_be_visible(visible=row_shown)
    expect(page.locator(_element("engine_fetch_notice"))).to_be_hidden()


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
    expect(page.locator(_element("engine_fetch_notice"))).to_be_visible()
    expect(page.locator(_element("option_row"))).to_be_hidden()


def test_normal_engine_fetch_notice_visible_when_timeout(
    short_timeout_web_page: OpenWebPage,
) -> None:
    """エンジンの情報の応答が上限までに届かないとき、取得失敗のメッセージを出し、チェックを出さない（正常系）。"""
    # 実行
    opened = short_timeout_web_page(hung={"/web/engine": HUNG_ALWAYS})

    # 検証
    page = opened.page
    expect(page.locator(_element("engine_fetch_notice"))).to_be_visible()
    expect(page.locator(_element("option_row"))).to_be_hidden()


def test_normal_preset_fetch_notice_visible_when_timeout(
    short_timeout_web_page: OpenWebPage,
) -> None:
    """用語集のプリセットの一覧の応答が上限までに届かないとき、一覧の取得失敗のメッセージを出す（正常系）。"""
    # 実行
    opened = short_timeout_web_page(hung={"/web/glossary-presets": HUNG_ALWAYS})

    # 検証
    expect(opened.page.locator(_element("preset_fetch_notice"))).to_be_visible()


def test_error_send_error_notes_when_timeout(short_timeout_web_page: OpenWebPage) -> None:
    """音声の送信の応答が上限までに届かないとき、送信失敗と再送信の案内を出す（異常系）。"""
    # 準備
    opened = short_timeout_web_page(hung={"/web/transcriptions": HUNG_ALWAYS})

    # 実行: 録音して送信し、時間切れを待つ
    _fail_to_send_recording(opened.page)

    # 検証
    error = opened.page.locator(_element("send_error"))
    expect(error).to_contain_text("送信失敗")
    expect(error).to_contain_text("PC の voice-paste に接続不可。音声は端末内に保存済み。")


def test_normal_results_description_when_timeout(short_timeout_web_page: OpenWebPage) -> None:
    """結果の取得の応答が上限までに届かないとき、結果を失敗にせず次の間隔で取りに行く（正常系）。"""
    # 準備: 端末に覚えた終わっていない件の、初めの取得に応答しない
    job_path = "/web/transcriptions/waiting"
    opened = short_timeout_web_page(stored={RESULTS_KEY: WAITING_RESULT}, hung={job_path: 1})

    # 実行: 時間切れの後に、もう一度取りに行くまで待つ
    requested_again = opened.wait_for_requests(job_path, 2)

    # 検証
    assert requested_again
    expect(opened.page.locator(_element("result_status"))).to_have_text("文字起こし待ち")


@pytest.mark.parametrize("label", CHECK_LABELS)
def test_normal_option_check_enabled_when(web_page: OpenWebPage, label: str) -> None:
    """録音中・一時停止中は話者分離・改行のチェックを押せず、押せない理由を「録音中は変更不可」で伝える（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page
    check = page.get_by_role("checkbox", name=label, exact=True)
    expect(check).to_be_enabled()

    # 実行
    page.get_by_role("button", name="録音開始").click()
    expect(page.locator(_element("recorder"))).to_be_visible()
    recording_disabled = check.is_disabled()
    help_id = page.locator(_element("preset_help")).get_attribute("id")
    recording_described = (check.get_attribute("aria-describedby") or "").split()
    page.locator(_element("pause_button")).click()
    expect(page.locator(_element("pause_button"))).to_have_text("再開")

    # 検証
    assert recording_disabled is True
    assert help_id is not None
    assert help_id in recording_described
    expect(page.locator(_element("preset_help"))).to_have_text("録音中は変更不可")
    expect(check).to_be_disabled()
    assert help_id in (check.get_attribute("aria-describedby") or "").split()


@pytest.mark.parametrize(
    ("label", "key"),
    [
        pytest.param("話者分離", DIARIZE_KEY, id="diarize_check"),
        pytest.param("改行", LINE_BREAKS_KEY, id="line_breaks_check"),
    ],
)
def test_normal_option_check_action(web_page: OpenWebPage, label: str, key: str) -> None:
    """話者分離・改行のチェックを変えたら、その値を端末（localStorage）に覚える（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page

    # 実行
    check = page.get_by_role("checkbox", name=label, exact=True)
    check.check()
    stored_on = page.evaluate(f"localStorage.getItem('{key}')")
    check.uncheck()
    stored_off = page.evaluate(f"localStorage.getItem('{key}')")

    # 検証
    assert stored_on == "1"
    assert stored_off == "0"


@pytest.mark.parametrize(
    ("label", "key"),
    [
        pytest.param("話者分離", DIARIZE_KEY, id="diarize_check"),
        pytest.param("改行", LINE_BREAKS_KEY, id="line_breaks_check"),
    ],
)
def test_normal_option_check_retained_state(web_page: OpenWebPage, label: str, key: str) -> None:
    """端末に覚えたチェックを、画面を開き直したときに戻す（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page
    page.get_by_role("checkbox", name=label, exact=True).check()

    # 実行
    opened.load(reload=True)

    # 検証
    expect(page.get_by_role("checkbox", name=label, exact=True)).to_be_checked()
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
    expect(page.locator(_element("option_row"))).to_be_hidden()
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
    opened.page.locator("input[type=file]").set_input_files(audio)
    expect(opened.page.locator(f"{_element('results_list')} > li")).to_have_count(1)

    # 検証
    assert opened.uploads == [expected]


def test_normal_option_check_target_when_recorded(web_page: OpenWebPage) -> None:
    """録音停止・送信でも、オンの話者分離・改行のチェックを true で付ける（正常系）。"""
    # 準備
    opened = web_page(stored={DIARIZE_KEY: "1", LINE_BREAKS_KEY: "1"})
    page = opened.page
    page.get_by_role("button", name="録音開始").click()
    expect(page.locator(_element("recorder"))).to_be_visible()

    # 実行
    page.locator(_element("stop_button")).click()
    expect(page.locator(_element("kept_state"))).to_have_text("送信済み")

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
    page.get_by_role("button", name="録音開始").click()
    expect(page.locator(_element("recorder"))).to_be_visible()

    # 実行
    page.locator(_element("stop_button")).click()
    expect(page.locator(_element("send_error"))).to_be_visible()

    # 検証
    send_error = page.locator(_element("send_error"))
    expect(send_error).to_have_attribute("role", "alert")
    expect(send_error.get_by_text("非対応のオプション", exact=True)).to_be_visible()
    expect(
        send_error.get_by_text(
            "今のエンジンは話者分離に対応していないため、録った音声は未送信です。指定を確認して、再送信してください。"
        )
    ).to_be_visible()
    expect(page.locator(_element("kept_state"))).to_have_text("未送信")
    expect(page.locator(_element("resend_button"))).to_be_visible()
    expect(page.get_by_role("checkbox", name="話者分離", exact=True)).to_be_hidden()
    expect(page.get_by_role("checkbox", name="改行", exact=True)).to_be_visible()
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
    page.locator("input[type=file]").set_input_files(audio)
    expect(page.locator(_element("send_error"))).to_be_visible()

    # 検証
    send_error = page.locator(_element("send_error"))
    expect(send_error).to_have_attribute("role", "alert")
    expect(send_error.get_by_text("非対応のオプション", exact=True)).to_be_visible()
    expect(
        send_error.get_by_text(
            "今のエンジンは話者分離に対応していないため、sample.wav は未送信です。指定を確認して、ファイルをもう一度選択してください。"
        )
    ).to_be_visible()
    expect(page.get_by_role("checkbox", name="話者分離", exact=True)).to_be_hidden()
    expect(page.locator(f"{_element('results_list')} > li")).to_have_count(0)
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


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        pytest.param({RESULTS_KEY: BROKEN_RESULTS}, True, id="render_failed"),
        pytest.param({}, False, id="rendered"),
    ],
)
def test_normal_render_error_visible_when(
    web_page: OpenWebPage, stored: dict[str, str], shown: bool
) -> None:
    """描画中にエラーが起きたときだけ、画面の代わりに描画のエラーを出す（正常系）。"""
    # 実行
    opened = web_page(stored=stored)

    # 検証
    page = opened.page
    expect(page.locator(_element("render_error"))).to_be_visible(visible=shown)
    expect(page.locator(_element("send_heading"))).to_be_visible(visible=not shown)


def test_normal_render_error_label(web_page: OpenWebPage) -> None:
    """描画のエラーは、見出し・本文を role=alert で出し、throw された値を出さない（正常系）。"""
    # 実行
    opened = web_page(stored={RESULTS_KEY: BROKEN_RESULTS})

    # 検証
    error = opened.page.locator(_element("render_error"))
    expect(error).to_have_attribute("role", "alert")
    expect(error.get_by_text("画面を表示できません", exact=True)).to_be_visible()
    expect(
        error.get_by_text("再試行で解消しない場合は、ページを再読み込みしてください。")
    ).to_be_visible()
    expect(error).not_to_contain_text("Invalid time value")


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        pytest.param({RESULTS_KEY: BROKEN_RESULTS}, True, id="render_failed"),
        pytest.param({}, False, id="rendered"),
    ],
)
def test_normal_render_error_retry_visible_when(
    web_page: OpenWebPage, stored: dict[str, str], shown: bool
) -> None:
    """描画のエラーを出しているときだけ、再試行ボタンを出す（正常系）。"""
    # 実行
    opened = web_page(stored=stored)

    # 検証
    expect(opened.page.get_by_role("button", name="再試行", exact=True)).to_be_visible(
        visible=shown
    )


def test_normal_render_error_retry_label(web_page: OpenWebPage) -> None:
    """再試行ボタンの文言は「再試行」（正常系）。"""
    # 実行
    opened = web_page(stored={RESULTS_KEY: BROKEN_RESULTS})

    # 検証
    expect(opened.page.locator(_element("render_error_retry"))).to_have_text("再試行")


def test_normal_render_error_retry_action(web_page: OpenWebPage) -> None:
    """再試行で画面をもう一度描画し、端末に残した結果を削除しない（正常系）。"""
    # 準備
    opened = web_page(stored={RESULTS_KEY: BROKEN_RESULTS})
    page = opened.page
    expect(page.locator(_element("render_error"))).to_be_visible()

    # 実行（もう一度描画すると、同じ結果の一覧で同じ描画のエラーのログが出る）
    with page.expect_console_message(lambda message: RENDER_ERROR_LOG in message.text):
        page.get_by_role("button", name="再試行", exact=True).click()

    # 検証
    expect(page.locator(_element("render_error"))).to_be_visible()
    assert page.evaluate(f"localStorage.getItem('{RESULTS_KEY}')") == BROKEN_RESULTS


@pytest.mark.parametrize(
    "selector",
    [
        pytest.param(_element("record_button"), id="record_button"),
        pytest.param("button:has-text('ファイル送信')", id="file_input"),
        pytest.param(_element("preset_select"), id="preset_select"),
        pytest.param(_element("diarize_check"), id="diarize_check"),
        pytest.param("label:has-text('話者分離')", id="diarize_check_label"),
        pytest.param(_element("line_breaks_check"), id="line_breaks_check"),
        pytest.param(_element("keep_screen_check"), id="keep_screen_check"),
        pytest.param(_element("copy_button"), id="copy_button"),
        pytest.param(_element("delete_button"), id="delete_button"),
        pytest.param(_element("result_toggle"), id="result_toggle"),
    ],
)
def test_normal_cursor_when_pressable(web_page: OpenWebPage, selector: str) -> None:
    """画面を開いたときに押せるボタン・選択欄・チェックとその文言のカーソルは pointer（正常系）。"""
    # 実行
    opened = web_page(stored={RESULTS_KEY: LONG_RESULT})

    # 検証
    expect(opened.page.locator(selector)).to_have_css("cursor", "pointer")


def test_normal_cursor_when_preset_option(web_page: OpenWebPage) -> None:
    """用語集のプリセットの選択肢のカーソルは pointer（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page

    # 実行
    page.locator(_element("preset_select")).click()

    # 検証
    expect(page.get_by_role("option").first).to_have_css("cursor", "pointer")


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("stop_button", id="stop_button"),
        pytest.param("pause_button", id="pause_button"),
        pytest.param("discard_button", id="discard_button"),
    ],
)
def test_normal_cursor_when_recording(web_page: OpenWebPage, name: str) -> None:
    """録音中に出す操作のボタンのカーソルは pointer（正常系）。"""
    # 準備
    opened = web_page()

    # 実行
    opened.page.locator(_element("record_button")).click()

    # 検証
    expect(opened.page.locator(_element(name))).to_have_css("cursor", "pointer")


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("download_button", id="download_button"),
        pytest.param("resend_button", id="resend_button"),
    ],
)
def test_normal_cursor_when_kept_audio(web_page: OpenWebPage, name: str) -> None:
    """送信に失敗した端末内の音声の、ダウンロード・再送信のボタンのカーソルは pointer（正常系）。"""
    # 準備
    opened = web_page(upload=SEND_FAILED)

    # 実行
    _fail_to_send_recording(opened.page)

    # 検証
    expect(opened.page.locator(_element(name))).to_have_css("cursor", "pointer")


def test_normal_cursor_when_render_error(web_page: OpenWebPage) -> None:
    """描画のエラーの再試行ボタンのカーソルは pointer（正常系）。"""
    # 実行
    opened = web_page(stored={RESULTS_KEY: BROKEN_RESULTS})

    # 検証
    expect(opened.page.locator(_element("render_error_retry"))).to_have_css("cursor", "pointer")


@pytest.mark.parametrize(
    "selector",
    [
        pytest.param(_element("preset_select"), id="preset_select"),
        pytest.param(_element("diarize_check"), id="diarize_check"),
        pytest.param("label:has-text('話者分離')", id="diarize_check_label"),
        pytest.param(_element("line_breaks_check"), id="line_breaks_check"),
        pytest.param(_element("keep_screen_check"), id="keep_screen_check"),
    ],
)
def test_normal_cursor_when_disabled_by_recording(web_page: OpenWebPage, selector: str) -> None:
    """録音中に押せない選択欄・チェックとその文言のカーソルは not-allowed（正常系）。"""
    # 準備
    opened = web_page()

    # 実行
    opened.page.locator(_element("record_button")).click()

    # 検証
    expect(opened.page.locator(selector)).to_have_css("cursor", "not-allowed")


@pytest.mark.parametrize(
    "selector",
    [
        pytest.param(_element("record_button"), id="record_button"),
        pytest.param("button:has-text('ファイル送信')", id="file_input"),
    ],
)
def test_normal_cursor_when_disabled_by_sending(
    web_page: OpenWebPage, tmp_path: Path, selector: str
) -> None:
    """ファイルの送信中に押せない録音開始・ファイル送信のボタンのカーソルは not-allowed（正常系）。"""
    # 準備（音声の送信に応答せず、送信中のままにする）
    opened = web_page()
    page = opened.page
    page.route("**/web/transcriptions", lambda _route: None)
    audio = write_silent_wav(tmp_path / "sample.wav", 1.0)

    # 実行
    page.locator("input[type=file]").set_input_files(audio)

    # 検証
    expect(page.locator(selector)).to_have_css("cursor", "not-allowed")


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("page_title", id="page_title"),
        pytest.param("send_heading", id="send_heading"),
        pytest.param("send_hint", id="send_hint"),
        pytest.param("results_heading", id="results_heading"),
        pytest.param("results_meta", id="results_meta"),
        pytest.param("result_time", id="result_time"),
        pytest.param("result_source", id="result_source"),
        pytest.param("result_text", id="result_text"),
    ],
)
def test_normal_cursor_when_not_operable(web_page: OpenWebPage, name: str) -> None:
    """操作を持たない見出し・補足・結果の文字のカーソルは pointer にしない（正常系）。"""
    # 実行
    opened = web_page(stored={RESULTS_KEY: LONG_RESULT})

    # 検証
    element = opened.page.locator(_element(name))
    expect(element).to_be_visible()
    expect(element).not_to_have_css("cursor", "pointer")


def test_normal_cursor_when_status(web_page: OpenWebPage) -> None:
    """端末内の音声の状態の表示のカーソルは pointer にしない（正常系）。"""
    # 準備
    opened = web_page(upload=SEND_FAILED)

    # 実行
    _fail_to_send_recording(opened.page)

    # 検証
    expect(opened.page.locator(_element("kept_state"))).not_to_have_css("cursor", "pointer")


def _open_delete_dialog(page: Page) -> None:
    """結果の削除の確認を開く。"""
    page.locator(_element("delete_button")).click()


def _open_discard_dialog(page: Page) -> None:
    """録音を始めて、録音の破棄の確認を開く。"""
    page.locator(_element("record_button")).click()
    page.locator(_element("discard_button")).click()


def _open_replace_dialog(page: Page) -> None:
    """録った音声の送信に失敗した後に録音を始めて、音声の置換の確認を開く。"""
    _fail_to_send_recording(page)
    page.locator(_element("record_button")).click()


@pytest.mark.parametrize(
    ("open_dialog", "prefix"),
    [
        pytest.param(_open_delete_dialog, "delete", id="delete_dialog"),
        pytest.param(_open_discard_dialog, "discard", id="discard_dialog"),
        pytest.param(_open_replace_dialog, "replace", id="replace_dialog"),
    ],
)
def test_normal_dialog_cursor(
    web_page: OpenWebPage, open_dialog: Callable[[Page], None], prefix: str
) -> None:
    """確認モーダルのカーソルは、フッターのボタンを pointer にし、見出し・本文・外側を pointer にしない（正常系）。"""
    # 準備
    opened = web_page(upload=SEND_FAILED, stored={RESULTS_KEY: LONG_RESULT})
    page = opened.page

    # 実行
    open_dialog(page)

    # 検証
    expect(page.locator(_element(f"{prefix}_cancel"))).to_have_css("cursor", "pointer")
    expect(page.locator(_element(f"{prefix}_confirm"))).to_have_css("cursor", "pointer")
    expect(page.locator(_element(f"{prefix}_title"))).not_to_have_css("cursor", "pointer")
    expect(page.locator(_element(f"{prefix}_body"))).not_to_have_css("cursor", "pointer")
    expect(page.locator(".mantine-Modal-overlay")).not_to_have_css("cursor", "pointer")


def _start_recording(page: Page) -> None:
    """録音を始める。"""
    page.locator(_element("record_button")).click()
    expect(page.locator(_element("recording_state"))).to_have_text("録音中")


def _pause_recording(page: Page) -> None:
    """録音を始めて一時停止する。"""
    _start_recording(page)
    page.locator(_element("pause_button")).click()
    expect(page.locator(_element("recording_state"))).to_have_text("一時停止中")


def _stop_recording(page: Page) -> None:
    """録音を始めて停止し、送信が済むまで待つ。"""
    _start_recording(page)
    page.locator(_element("stop_button")).click()
    expect(page.locator(_element("kept_state"))).to_have_text("送信済み")


def _discard_recording(page: Page) -> None:
    """録音を始めて破棄する。"""
    _open_discard_dialog(page)
    page.locator(_element("discard_confirm")).click()
    expect(page.locator(_element("record_button"))).to_be_visible()


def _wait_for_waveform(page: Page, start: int, condition: str) -> None:
    """波形の棒（bars）が condition の JavaScript の式を満たすまで待つ。start は READ_WAVEFORM_BARS に渡す。"""
    page.wait_for_function(
        f"(start) => {{ const bars = ({READ_WAVEFORM_BARS})(start); return {condition}; }}",
        arg=start,
    )


def _waveform_shape(page: Page) -> str:
    """波形の棒の並び（高さと色）を、右端から左への順の JSON で返す。"""
    return cast("str", page.evaluate(f"JSON.stringify(({READ_WAVEFORM_BARS})(-2))"))


@pytest.mark.parametrize(
    "operate",
    [
        pytest.param(_start_recording, id="recording"),
        pytest.param(_pause_recording, id="paused"),
    ],
)
def test_normal_recording_waveform_visible_when(
    web_page: OpenWebPage, operate: Callable[[Page], None]
) -> None:
    """録音中・一時停止中は波形を表示し、飾りとして読み上げから除外する（正常系）。"""
    # 準備
    opened = web_page()

    # 実行
    operate(opened.page)

    # 検証
    waveform = opened.page.locator(_element("recording_waveform"))
    expect(waveform).to_be_visible()
    expect(waveform).to_have_attribute("aria-hidden", "true")


@pytest.mark.parametrize(
    "operate",
    [
        pytest.param(_stop_recording, id="stopped"),
        pytest.param(_discard_recording, id="discarded"),
    ],
)
def test_normal_recording_waveform_visible_when_not_recording(
    web_page: OpenWebPage, operate: Callable[[Page], None]
) -> None:
    """録音の前と、停止・破棄した後は波形を表示しない（正常系）。"""
    # 準備
    opened = web_page()
    waveform = opened.page.locator(_element("recording_waveform"))
    expect(waveform).to_have_count(0)

    # 実行
    operate(opened.page)

    # 検証
    expect(waveform).to_have_count(0)


def test_error_recording_waveform_visible_when_unavailable(web_page: OpenWebPage) -> None:
    """音量を取得できないブラウザでは波形もエラーも出さず、録音と送信を続けられる（異常系）。"""
    # 準備（Web Audio を持たないブラウザにする）
    opened = web_page()
    page = opened.page
    page.add_init_script("delete window.AudioContext")
    opened.load(reload=True)

    # 実行
    _start_recording(page)

    # 検証
    expect(page.locator(_element("recording_progress"))).to_be_visible()
    expect(page.locator(_element("recording_waveform"))).to_have_count(0)
    expect(page.locator(_element("send_error"))).to_have_count(0)
    page.locator(_element("stop_button")).click()
    expect(page.locator(_element("kept_state"))).to_have_text("送信済み")
    assert len(opened.uploads) == 1


def test_normal_recording_waveform_description(web_page: OpenWebPage) -> None:
    """マイクの音がある間は棒が高く、無音の間は最小の高さになる（正常系）。"""
    # 準備（Chromium の偽物のマイクは、短い音と無音を繰り返す）
    opened = web_page()

    # 実行
    _start_recording(opened.page)

    # 検証
    _wait_for_waveform(
        opened.page,
        -2,
        "bars.some((bar) => bar.height >= 20) && bars.some((bar) => bar.height === 2)",
    )


def test_normal_recording_waveform_description_when_paused(web_page: OpenWebPage) -> None:
    """一時停止中は最後の形状のまま止まり、再開すると続きから流れる（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page
    _start_recording(page)
    _wait_for_waveform(page, -2, "bars.some((bar) => bar.height >= 20)")

    # 実行
    page.locator(_element("pause_button")).click()
    expect(page.locator(_element("recording_state"))).to_have_text("一時停止中")
    page.wait_for_timeout(200)
    paused = _waveform_shape(page)
    page.wait_for_timeout(500)

    # 検証
    assert _waveform_shape(page) == paused
    page.locator(_element("pause_button")).click()
    # 再開すると棒の色も変わるため、高さの並びのみで比べる
    page.wait_for_function(
        f"(paused) => JSON.stringify(({READ_WAVEFORM_BARS})(-2).map((bar) => bar.height))"
        " !== JSON.stringify(JSON.parse(paused).map((bar) => bar.height))",
        arg=paused,
    )


def test_normal_recording_waveform_description_when_reduced_motion(
    web_page: OpenWebPage,
) -> None:
    """端末の「動きを減らす」設定を録音中に有効にすると、同じ高さの棒を今の音量の分のみ左から塗る表示に変わる（正常系）。"""
    # 準備
    opened = web_page()
    page = opened.page
    _start_recording(page)
    _wait_for_waveform(page, -2, "bars.some((bar) => bar.height !== bars[0].height)")

    # 実行
    page.emulate_media(reduced_motion="reduce")

    # 検証（同じ高さの棒のうち、音がある間は半数を超えて塗り、無音の間は 1 割未満に減る。偽物のマイクの無音はごく小さい音量を持つ）
    _wait_for_waveform(
        page,
        1,
        "bars.length > 1 && bars.every((bar) => bar.height === bars[0].height)"
        " && bars.filter((bar) => bar.color === '209,36,47').length > bars.length / 2",
    )
    _wait_for_waveform(
        page,
        1,
        "bars.filter((bar) => bar.color === '209,36,47').length < bars.length / 10"
        " && bars.at(-1).color === '209,217,224'",
    )


def _box(page: Page, name: str) -> FloatRect:
    """要素の位置と大きさを返す。"""
    box = page.locator(_element(name)).bounding_box()
    assert box is not None
    return box


@pytest.mark.parametrize(
    "operate",
    [
        pytest.param(_start_recording, id="recording"),
        pytest.param(_pause_recording, id="paused"),
    ],
)
@pytest.mark.parametrize(
    "width",
    [
        pytest.param(320, id="smallest"),
        pytest.param(390, id="phone"),
        pytest.param(545, id="panel_under_30rem"),
    ],
)
def test_normal_stop_button_description_when_narrow(
    web_page: OpenWebPage, width: int, operate: Callable[[Page], None]
) -> None:
    """録音中の表示の幅が 30rem 未満なら、録音停止・送信を 1 行目に幅いっぱい、一時停止と破棄を 2 行目に同じ幅で並べ、文言を省略しない（正常系）。"""
    # 準備
    page = web_page().page
    page.set_viewport_size({"width": width, "height": 800})

    # 実行
    operate(page)

    # 検証
    recorder = _box(page, "recorder")
    stop, pause, discard = (_box(page, name) for name in RECORDER_BUTTONS)
    assert stop["x"] == pytest.approx(recorder["x"])
    assert stop["width"] == pytest.approx(recorder["width"])
    assert pause["y"] > stop["y"]
    assert discard["y"] == pytest.approx(pause["y"])
    assert discard["x"] > pause["x"]
    assert discard["width"] == pytest.approx(pause["width"], abs=0.1)
    assert page.evaluate(READ_CLIPPED_LABELS, list(RECORDER_BUTTONS)) == []


@pytest.mark.parametrize(
    "width",
    [
        pytest.param(546, id="panel_30rem"),
        pytest.param(1280, id="desktop"),
    ],
)
def test_normal_stop_button_description_when_wide(web_page: OpenWebPage, width: int) -> None:
    """録音中の表示の幅が 30rem 以上なら、録音停止・送信、一時停止、破棄の順に 1 行に並べ、文言を省略しない（正常系）。"""
    # 準備
    page = web_page().page
    page.set_viewport_size({"width": width, "height": 800})

    # 実行
    _start_recording(page)

    # 検証
    recorder = _box(page, "recorder")
    stop, pause, discard = (_box(page, name) for name in RECORDER_BUTTONS)
    assert stop["x"] == pytest.approx(recorder["x"])
    assert pause["y"] == pytest.approx(stop["y"])
    assert discard["y"] == pytest.approx(stop["y"])
    assert pause["x"] > stop["x"] + stop["width"]
    assert discard["x"] > pause["x"] + pause["width"]
    assert page.evaluate(READ_CLIPPED_LABELS, list(RECORDER_BUTTONS)) == []


def test_normal_recording_elapsed_description_when_paused(web_page: OpenWebPage) -> None:
    """経過時間は、一時停止中のみ補足の色（残り時間と同じ色）にし、再開すると元の色に戻る（正常系）。"""
    # 準備
    page = web_page().page
    _start_recording(page)
    elapsed = page.locator(_element("recording_elapsed"))
    expect(elapsed).to_have_css("color", "rgb(31, 35, 40)")

    # 実行
    page.locator(_element("pause_button")).click()

    # 検証
    expect(page.locator(_element("recording_remaining"))).to_have_css("color", "rgb(89, 99, 110)")
    expect(elapsed).to_have_css("color", "rgb(89, 99, 110)")
    page.locator(_element("pause_button")).click()
    expect(elapsed).to_have_css("color", "rgb(31, 35, 40)")


def test_normal_result_text_description_when_empty(web_page: OpenWebPage) -> None:
    """起こした文字が空の結果には「文字なし」を表示する（正常系）。"""
    # 準備・実行
    opened = web_page(stored={RESULTS_KEY: EMPTY_RESULT})

    # 検証
    expect(opened.page.locator(_element("result_text"))).to_have_text("文字なし")


@pytest.mark.parametrize(
    "selector",
    [
        pytest.param(f"{_element('page_title')} > p", id="page_title"),
        pytest.param(_element("send_hint"), id="send_hint"),
        pytest.param(_element("results_meta"), id="results_meta"),
        pytest.param(_element("results_empty"), id="results_empty"),
    ],
)
def test_normal_dimmed_color(web_page: OpenWebPage, selector: str) -> None:
    """画面名・送信の補足・結果の件数・結果なしの表示は、補足の色にする（正常系）。"""
    # 実行
    opened = web_page()

    # 検証
    expect(opened.page.locator(selector)).to_have_css("color", "rgb(89, 99, 110)")


def test_normal_dimmed_color_when_dark(web_page: OpenWebPage) -> None:
    """暗い配色では、補足の文字を暗い配色の補足の色にする（正常系）。"""
    # 準備
    page = web_page().page

    # 実行
    page.emulate_media(color_scheme="dark")

    # 検証
    expect(page.locator(_element("send_hint"))).to_have_css("color", "rgb(145, 152, 161)")


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("result_time", id="result_time"),
        pytest.param("result_source", id="result_source"),
    ],
)
def test_normal_dimmed_color_when_result(web_page: OpenWebPage, name: str) -> None:
    """結果の日時と元の音声は、補足の色にする（正常系）。"""
    # 実行
    opened = web_page(stored={RESULTS_KEY: LONG_RESULT})

    # 検証
    expect(opened.page.locator(_element(name))).to_have_css("color", "rgb(89, 99, 110)")


def test_normal_dimmed_color_when_recording(web_page: OpenWebPage) -> None:
    """録音中の選択欄の補足は、補足の色にする（正常系）。"""
    # 準備
    page = web_page().page

    # 実行
    _start_recording(page)

    # 検証
    expect(page.locator(_element("preset_help"))).to_have_css("color", "rgb(89, 99, 110)")


def test_normal_file_sending_color(web_page: OpenWebPage, tmp_path: Path) -> None:
    """送信中のファイルの名前・大きさとプリセットは補足の色、送信の状態は青の太字にする（正常系）。"""
    # 準備（音声の送信に応答せず、送信中のままにする）
    page = web_page().page
    page.route("**/web/transcriptions", lambda _route: None)
    audio = write_silent_wav(tmp_path / "sample.wav", 1.0)

    # 実行
    page.locator("input[type=file]").set_input_files(audio)

    # 検証
    name = page.locator(_element("file_sending_name"))
    expect(name.get_by_text("sample.wav", exact=True)).to_have_css("color", "rgb(89, 99, 110)")
    expect(name.get_by_text("・32 KB", exact=True)).to_have_css("color", "rgb(89, 99, 110)")
    expect(page.locator(_element("file_sending_preset"))).to_have_css("color", "rgb(89, 99, 110)")
    state = page.locator(f"{_element('file_sending_state')} > p")
    expect(state).to_have_css("color", "rgb(9, 105, 218)")
    expect(state).to_have_css("font-weight", "700")


def test_normal_kept_audio_color_when_sent(web_page: OpenWebPage) -> None:
    """端末内の音声の見出しは太さ 600、情報は補足の色、送信済みの状態は補足の色の太字にする（正常系）。"""
    # 準備
    page = web_page().page

    # 実行
    _stop_recording(page)

    # 検証
    expect(page.locator(_element("kept_label"))).to_have_css("font-weight", "600")
    expect(page.locator(_element("kept_meta"))).to_have_css("color", "rgb(89, 99, 110)")
    state = page.locator(f"{_element('kept_state')} > p")
    expect(state).to_have_css("color", "rgb(89, 99, 110)")
    expect(state).to_have_css("font-weight", "700")


def test_normal_kept_audio_color_when_send_failed(web_page: OpenWebPage) -> None:
    """送信に失敗した端末内の音声の状態は、文字とマーカーを赤にし、文字を太字にする（正常系）。"""
    # 準備
    page = web_page(upload=SEND_FAILED).page

    # 実行
    _fail_to_send_recording(page)

    # 検証
    state = page.locator(f"{_element('kept_state')} > p")
    expect(state).to_have_css("color", "rgb(209, 36, 47)")
    expect(state).to_have_css("font-weight", "700")
    expect(page.locator(f"{_element('kept_state')} > svg")).to_have_css("color", "rgb(209, 36, 47)")


def test_normal_recording_remaining_color_when_low(web_page: OpenWebPage) -> None:
    """残り時間は、残り 60 秒未満になると赤の太字にする（正常系）。"""
    # 準備
    page = web_page().page
    _start_recording(page)
    remaining = page.locator(_element("recording_remaining"))
    expect(remaining).to_have_css("font-weight", "400")

    # 実行（画面の時計を、録音の上限 30 分の 50 秒前まで進める）
    page.clock.set_fixed_time(datetime.now(UTC) + timedelta(seconds=1750))

    # 検証
    expect(remaining).to_contain_text("上限で自動送信")
    expect(remaining).to_have_css("color", "rgb(209, 36, 47)")
    expect(remaining).to_have_css("font-weight", "700")


def test_normal_result_source_description_when_long_name(web_page: OpenWebPage) -> None:
    """狭い幅で元の音声の名前が長くても、名前を 1 行で省略し、横スクロールを出さない（正常系）。"""
    # 準備
    page = web_page(stored={RESULTS_KEY: LONG_SOURCE_RESULT}).page

    # 実行
    page.set_viewport_size({"width": 390, "height": 844})

    # 検証
    source = page.locator(_element("result_source"))
    expect(source).to_have_css("text-overflow", "ellipsis")
    assert source.evaluate("(element) => element.scrollWidth > element.clientWidth") is True
    root = page.locator("html")
    assert root.evaluate("(element) => element.scrollWidth <= element.clientWidth") is True


def _stored_result(text: str) -> dict[str, str]:
    """起こした文字が text の結果 1 件を、端末に覚えた値にする。"""
    return _stored_results(("done", "done", text))


def _collapsed_height(page: Page) -> float:
    """起こした文字の、折りたたみの枠の高さを返す。"""
    box = page.locator(f"{_element('result')} [role=region]").bounding_box()
    assert box is not None
    return box["height"]


def test_normal_result_text_description_when_six_lines(web_page: OpenWebPage) -> None:
    """起こした文字が 6 行なら、5 行分の高さに折りたたみ、続きを読むを出す（正常系）。"""
    # 実行
    page = web_page(stored=_stored_result("1\n2\n3\n4\n5\n6")).page

    # 検証
    expect(page.locator(_element("result_toggle"))).to_have_text("続きを読む")
    assert _collapsed_height(page) == pytest.approx(101.5, abs=0.5)


def test_normal_result_text_description_when_five_lines(web_page: OpenWebPage) -> None:
    """起こした文字がちょうど 5 行なら、折りたたまず、続きを読むを出さない（正常系）。"""
    # 実行
    page = web_page(stored=_stored_result("1\n2\n3\n4\n5")).page

    # 検証
    expect(page.locator(_element("result_text"))).to_be_visible()
    expect(page.locator(_element("result_toggle"))).to_have_count(0)
    assert _collapsed_height(page) == pytest.approx(101.5, abs=0.5)


def test_normal_result_text_description_when_toggled(web_page: OpenWebPage) -> None:
    """続きを読むで 7 行の全文を出し、折りたたむで 5 行分の高さに戻す（正常系）。"""
    # 準備
    page = web_page(stored=_stored_result("1\n2\n3\n4\n5\n6\n7")).page
    toggle = page.locator(_element("result_toggle"))

    # 実行
    toggle.click()

    # 検証
    expect(toggle).to_have_text("折りたたむ")
    assert _collapsed_height(page) == pytest.approx(142.1, abs=0.5)
    toggle.click()
    expect(toggle).to_have_text("続きを読む")
    assert _collapsed_height(page) == pytest.approx(101.5, abs=0.5)


def _stored_results(*results: tuple[str, str, str | None]) -> dict[str, str]:
    """（ジョブの ID・状態・起こした文字）の並びを、日時と元の音声が同じ結果の一覧として、端末に覚えた値にする。"""
    return {
        RESULTS_KEY: json.dumps(
            [
                {
                    "job_id": job_id,
                    "state": state,
                    "source": "a.mp3",
                    "duration_sec": None,
                    "sent_at": "2099-01-01T00:00:00+00:00",
                    "text": text,
                }
                for job_id, state, text in results
            ]
        )
    }


def _result_regions(page: Page) -> Locator:
    """起こした文字を入れる領域を、一覧の上から順に指す。"""
    return page.locator(f"{_element('result')} [role=region]")


def test_normal_result_text_accessible_name(web_page: OpenWebPage) -> None:
    """起こした文字の領域の読み上げ名は、終わっていない件を含む一覧の順番で、日時と元の音声が同じ結果でも異なる（正常系）。"""
    # 実行（1 件目は折りたたむ 6 行、3 件目は折りたたまない 1 行）
    page = web_page(
        stored=_stored_results(
            ("six-lines", "done", "1\n2\n3\n4\n5\n6"),
            ("pending", "queued", None),
            ("one-line", "done", "1"),
        )
    ).page

    # 検証
    expect(page.locator(_element("result_status"))).to_have_text("文字起こし待ち")
    regions = _result_regions(page)
    expect(regions).to_have_count(2)
    expect(regions.nth(0)).to_have_accessible_name("1 件目の起こした文字")
    expect(regions.nth(1)).to_have_accessible_name("3 件目の起こした文字")


def test_normal_result_text_accessible_name_when_failed(web_page: OpenWebPage) -> None:
    """失敗した件が上にあっても、起こした文字の領域の読み上げ名は、その件を含む一覧の順番にする（正常系）。"""
    # 準備
    page = web_page(stored=_stored_results(("failed", "queued", None), ("done", "done", "x"))).page

    # 実行
    page.route(
        "**/web/transcriptions/failed",
        lambda route: route.fulfill(
            json={
                "job_id": "failed",
                "state": "failed",
                "progress": 0,
                "reports_progress": False,
                "text": None,
                "error": "x",
            }
        ),
    )

    # 検証
    expect(page.locator(_element("result_status"))).to_have_text("文字起こし失敗")
    expect(_result_regions(page)).to_have_accessible_name("2 件目の起こした文字")


def test_normal_result_text_accessible_name_when_added(web_page: OpenWebPage) -> None:
    """音声を送信して件が先頭に増えると、起こした文字の領域の読み上げ名の順番が 1 つ増える（正常系）。"""
    # 準備
    page = web_page(stored=_stored_results(("done", "done", "x"))).page
    expect(_result_regions(page)).to_have_accessible_name("1 件目の起こした文字")

    # 実行
    page.locator("input[type=file]").set_input_files(
        {"name": "b.mp3", "mimeType": "audio/mpeg", "buffer": b"0"}
    )

    # 検証
    expect(page.locator(_element("result_status"))).to_have_text("文字起こし待ち")
    expect(_result_regions(page)).to_have_accessible_name("2 件目の起こした文字")


def test_normal_result_text_accessible_name_when_deleted(web_page: OpenWebPage) -> None:
    """上の結果を削除すると、残った起こした文字の領域の読み上げ名の順番が 1 つ減る（正常系）。"""
    # 準備
    page = web_page(
        stored=_stored_results(("first", "done", "一つ目"), ("second", "done", "二つ目"))
    ).page
    regions = _result_regions(page)
    expect(regions.nth(1)).to_have_accessible_name("2 件目の起こした文字")

    # 実行
    page.locator(_element("delete_button")).first.click()
    page.locator(_element("delete_confirm")).click()

    # 検証
    expect(regions).to_have_text(["二つ目"])
    expect(regions).to_have_accessible_name("1 件目の起こした文字")


@pytest.mark.parametrize(
    "width",
    [
        pytest.param(390, id="phone"),
        pytest.param(1280, id="desktop"),
    ],
)
def test_error_copy_button_feedback(web_page: OpenWebPage, width: int) -> None:
    """クリップボードへ書き込めないと、結果の頭の行の下に、起こした文字と同じ幅で失敗のメッセージを出す（異常系）。"""
    # 準備
    page = web_page(stored=_stored_result("x")).page
    page.set_viewport_size({"width": width, "height": 800})
    page.evaluate(DENY_CLIPBOARD)

    # 実行
    page.locator(_element("copy_button")).click()

    # 検証
    error = page.locator(_element("copy_error"))
    expect(error).to_have_attribute("role", "alert")
    expect(error).to_have_text(
        "コピーできませんでした。ブラウザがクリップボードへの書き込みを許可していません。"
    )
    message, button, text = (
        _box(page, name) for name in ("copy_error", "copy_button", "result_text")
    )
    assert message["y"] >= button["y"] + button["height"]
    assert message["y"] + message["height"] <= text["y"]
    assert message["x"] == pytest.approx(text["x"])
    assert message["width"] == pytest.approx(text["width"])


def test_normal_copy_button_feedback_when_retried(web_page: OpenWebPage) -> None:
    """コピーの失敗の後にもう一度コピーを押すと、失敗のメッセージを非表示にする（正常系）。"""
    # 準備
    page = web_page(stored=_stored_result("x")).page
    page.evaluate(DENY_CLIPBOARD)
    page.locator(_element("copy_button")).click()
    expect(page.locator(_element("copy_error"))).to_be_visible()

    # 実行
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.resolve(); }")
    page.locator(_element("copy_button")).click()

    # 検証
    expect(page.get_by_text("コピーしました", exact=True)).to_have_count(1)
    expect(page.locator(_element("copy_error"))).to_have_count(0)


def _open_with_long_preset(web_page: OpenWebPage, **options: UploadReply) -> Page:
    """用語集のプリセットの一覧を切れ目の無い長い名前 1 件にし、その名前を選んだ画面を幅 390px で開く。"""
    opened = web_page(stored={PRESET_KEY: UNBROKEN_NAME}, **options)
    page = opened.page
    page.route(
        "**/web/glossary-presets",
        lambda route: route.fulfill(json={"presets": [UNBROKEN_NAME], "active": UNBROKEN_NAME}),
    )
    page.evaluate("([key, name]) => localStorage.setItem(key, name)", [PRESET_KEY, UNBROKEN_NAME])
    page.set_viewport_size({"width": 390, "height": 844})
    opened.load(reload=True)
    expect(page.locator(_element("preset_select"))).to_have_value(UNBROKEN_NAME)
    return page


def _select_long_file(page: Page) -> None:
    """切れ目の無い長い名前の音声ファイル（540 KB）を選ぶ。"""
    page.locator("input[type=file]").set_input_files(
        {"name": UNBROKEN_FILE, "mimeType": "audio/mpeg", "buffer": b"0" * 540_000}
    )


def _hold_upload(page: Page) -> None:
    """音声の送信に応答せず、送信中のままにする。"""
    page.route("**/web/transcriptions", lambda _route: None)


def _send_long_file(page: Page) -> None:
    """長い名前のファイルを選んで、送信中のままにする。"""
    _hold_upload(page)
    _select_long_file(page)


def _send_recording(page: Page) -> None:
    """録音して、送信中のままにする。"""
    _hold_upload(page)
    _start_recording(page)
    page.locator(_element("stop_button")).click()


def _fail_transcription(page: Page) -> None:
    """長い名前のファイルを送信し、文字起こしを切れ目の無い長い詳細で失敗させる。"""
    page.route(
        "**/web/transcriptions/*",
        lambda route: route.fulfill(
            json={
                "job_id": "x",
                "state": "failed",
                "progress": 0,
                "reports_progress": False,
                "text": None,
                "error": UNBROKEN_NAME,
            }
        ),
    )
    _select_long_file(page)


@pytest.mark.parametrize(
    ("name", "operate", "upload", "tail"),
    [
        pytest.param(
            "send_error",
            _select_long_file,
            UploadReply(status=415, body={"detail": "x"}),
            "対応形式: WAV・MP3・webm・ogg・mp4",
            id="send_error",
        ),
        pytest.param(
            "preset_not_found_error",
            _select_long_file,
            UploadReply(status=400, body={"detail": "x"}),
            "ファイルをもう一度選択してください。",
            id="preset_not_found_error",
        ),
        pytest.param(
            "result_detail", _fail_transcription, UploadReply(), UNBROKEN_NAME, id="result_detail"
        ),
        pytest.param(
            "file_sending_preset",
            _send_long_file,
            UploadReply(),
            f"プリセット「{UNBROKEN_NAME}」",
            id="file_sending_preset",
        ),
        pytest.param(
            "kept_meta",
            _send_recording,
            UploadReply(),
            f"プリセット「{UNBROKEN_NAME}」",
            id="kept_meta",
        ),
    ],
)
def test_normal_overflow_when_wrap(
    web_page: OpenWebPage,
    name: str,
    operate: Callable[[Page], None],
    upload: UploadReply,
    tail: str,
) -> None:
    """狭い幅で切れ目の無い長い値を折り返して最後の文まで表示し、横スクロールを出さない（正常系）。"""
    # 準備
    page = _open_with_long_preset(web_page, upload=upload)

    # 実行
    operate(page)

    # 検証
    target = page.locator(_element(name))
    expect(target).to_contain_text(tail)
    assert target.evaluate(READ_OVERFLOWING_TEXTS) == []
    assert page.locator("html").evaluate("(e) => e.scrollWidth <= e.clientWidth") is True


def test_normal_file_sending_name_overflow(web_page: OpenWebPage) -> None:
    """狭い幅で送信中のファイルの名前が長いと、名前だけを 1 行で省略して全文を title に出し、大きさは省略しない（正常系）。"""
    # 準備
    page = web_page().page
    page.set_viewport_size({"width": 390, "height": 844})

    # 実行
    _send_long_file(page)

    # 検証
    name = page.locator(_element("file_sending_name")).get_by_title(UNBROKEN_FILE, exact=True)
    expect(name).to_have_css("text-overflow", "ellipsis")
    assert name.evaluate("(e) => e.scrollWidth > e.clientWidth") is True
    size = page.locator(_element("file_sending_name")).get_by_text("・540 KB", exact=True)
    expect(size).to_be_in_viewport(ratio=1)
    assert size.evaluate("(e) => e.scrollWidth <= e.clientWidth") is True
    assert page.locator("html").evaluate("(e) => e.scrollWidth <= e.clientWidth") is True


def test_normal_file_sending_name_display_format(web_page: OpenWebPage) -> None:
    """送信中のファイルの名前が短ければ、名前と大きさを省略せずに出す（正常系）。"""
    # 準備
    page = web_page().page
    page.set_viewport_size({"width": 390, "height": 844})
    _hold_upload(page)

    # 実行
    page.locator("input[type=file]").set_input_files(
        {"name": "a.mp3", "mimeType": "audio/mpeg", "buffer": b"0" * 540_000}
    )

    # 検証
    target = page.locator(_element("file_sending_name"))
    expect(target).to_have_text("a.mp3・540 KB")
    assert target.evaluate(READ_OVERFLOWING_TEXTS) == []


def test_normal_preset_select_overflow(web_page: OpenWebPage) -> None:
    """長いプリセット名は、閉じた選択欄では末尾を省略し、開いた選択肢の一覧では折り返して全文を出す（正常系）。"""
    # 準備・実行
    page = _open_with_long_preset(web_page)

    # 検証（閉じた選択欄）
    select = page.locator(_element("preset_select"))
    expect(select).not_to_be_focused()
    expect(select).to_have_css("text-overflow", "ellipsis")
    assert select.evaluate("(e) => e.scrollWidth > e.clientWidth") is True
    # 検証（選択肢の一覧）
    select.click()
    option = page.get_by_role("option", name=UNBROKEN_NAME, exact=True)
    expect(option).to_be_visible()
    assert option.evaluate(READ_OVERFLOWING_TEXTS) == []


def test_normal_delete_quote_overflow(web_page: OpenWebPage) -> None:
    """削除する結果の切れ目の無い長い文字を、折り返して 3 行で省略する（正常系）。"""
    # 準備
    page = web_page(stored=_stored_result(UNBROKEN_NAME)).page
    page.set_viewport_size({"width": 390, "height": 844})

    # 実行
    _open_delete_dialog(page)

    # 検証
    quote = page.locator(f"{_element('delete_quote')} p")
    expect(quote).to_be_visible()
    assert quote.evaluate("(e) => e.scrollWidth <= e.clientWidth") is True
    assert quote.evaluate("(e) => e.scrollHeight > e.clientHeight") is True
    assert quote.evaluate("(e) => e.clientHeight") == pytest.approx(61, abs=1)
