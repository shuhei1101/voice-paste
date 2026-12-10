"""features/outputs/browser/service.py（send_to_browser・inject_browser）の単体テスト。

クリップボード（copy）・画面を開く（open_window）・貼り付けのキー（paste）・Enter（send_enter）・間（sleep）は、
呼ばれた順を 1 本の列で見られる Mock にして、順序と引数を確かめる。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock, call

import pytest

from tests.unit.voice_paste.features.outputs.helpers import make_output_deps
from voice_paste.shared.errors import DeliveryError
from voice_paste.shared.types import TranscriptionOutcome

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.unit.voice_paste.settings_helpers import MakeSettings
    from voice_paste.features.outputs.browser.settings import BrowserPreset

URL = "https://chatgpt.com"
OPEN_DELAY_SEC = 3.0
ENTER_DELAY_SEC = 0.5


def _outcome() -> TranscriptionOutcome:
    """届ける結果（起こした文字「テスト」）を作る。"""
    return TranscriptionOutcome(
        session_id="session-1", result="transcribed", text="テスト", error=None
    )


def _preset(*, send_enter: bool) -> BrowserPreset:
    """URL が https://chatgpt.com のブラウザ添付のプリセットを作る。"""
    from voice_paste.features.outputs.browser.settings import BrowserPreset

    return BrowserPreset(title="ChatGPT", url=URL, send_enter=send_enter)


def test_send_to_browser() -> None:
    """Enter まで送信するプリセットは、コピー・開く・待ち・貼り付け・待ち・Enter の順に送信する（正常系）。"""
    from voice_paste.features.outputs.browser.service import send_to_browser

    # 準備
    parent = MagicMock()
    get_open_delay_sec = MagicMock(return_value=OPEN_DELAY_SEC)
    get_enter_delay_sec = MagicMock(return_value=ENTER_DELAY_SEC)

    # 実行
    send_to_browser(
        _outcome(),
        _preset(send_enter=True),
        copy=parent.copy,
        open_window=parent.open_window,
        paste=parent.paste,
        send_enter=parent.send_enter,
        sleep=parent.sleep,
        get_open_delay_sec=get_open_delay_sec,
        get_enter_delay_sec=get_enter_delay_sec,
    )

    # 検証
    assert parent.mock_calls == [
        call.copy("テスト"),
        call.open_window(URL),
        call.sleep(OPEN_DELAY_SEC),
        call.paste(),
        call.sleep(ENTER_DELAY_SEC),
        call.send_enter(),
    ]


def test_send_to_browser_when_paste_only() -> None:
    """Enter まで送信しないプリセットは貼り付けで止める（正常系）。"""
    from voice_paste.features.outputs.browser.service import send_to_browser

    # 準備
    parent = MagicMock()
    get_open_delay_sec = MagicMock(return_value=OPEN_DELAY_SEC)
    get_enter_delay_sec = MagicMock(return_value=ENTER_DELAY_SEC)

    # 実行
    send_to_browser(
        _outcome(),
        _preset(send_enter=False),
        copy=parent.copy,
        open_window=parent.open_window,
        paste=parent.paste,
        send_enter=parent.send_enter,
        sleep=parent.sleep,
        get_open_delay_sec=get_open_delay_sec,
        get_enter_delay_sec=get_enter_delay_sec,
    )

    # 検証
    assert parent.mock_calls == [
        call.copy("テスト"),
        call.open_window(URL),
        call.sleep(OPEN_DELAY_SEC),
        call.paste(),
    ]
    parent.send_enter.assert_not_called()
    get_enter_delay_sec.assert_not_called()


def test_send_to_browser_when_open_failed() -> None:
    """画面を開けなければ貼り付けない（異常系）。"""
    from voice_paste.features.outputs.browser.service import send_to_browser

    # 準備
    copy = MagicMock()
    open_window = MagicMock(side_effect=DeliveryError("画面を開けない"))
    paste = MagicMock()
    send_enter = MagicMock()
    sleep = MagicMock()

    # 実行・検証
    with pytest.raises(DeliveryError, match="画面を開けない"):
        send_to_browser(
            _outcome(),
            _preset(send_enter=True),
            copy=copy,
            open_window=open_window,
            paste=paste,
            send_enter=send_enter,
            sleep=sleep,
            get_open_delay_sec=MagicMock(return_value=OPEN_DELAY_SEC),
            get_enter_delay_sec=MagicMock(return_value=ENTER_DELAY_SEC),
        )
    paste.assert_not_called()
    send_enter.assert_not_called()


# === inject_browser ===


def test_inject_browser(make_settings: MakeSettings) -> None:
    """ブラウザ添付が使用するものだけを引き渡し、開いてから貼り付けるまでの秒数を呼ぶたびに設定から読み込む（正常系）。"""
    from voice_paste.features.outputs.browser.service import inject_browser

    # 準備
    get_settings = MagicMock(
        return_value=make_settings({"preset_options": {"browser": {"open_delay_sec": 1.5}}})
    )
    deps = make_output_deps(get_settings=get_settings)

    # 実行: 取り出した後に設定を差し替え、前後で秒数を取得する
    injected = inject_browser(deps)
    seconds_before = cast("Callable[[], float]", injected["get_open_delay_sec"])()
    get_settings.return_value = make_settings(
        {"preset_options": {"browser": {"open_delay_sec": 2.5}}}
    )
    seconds_after = cast("Callable[[], float]", injected["get_open_delay_sec"])()

    # 検証
    assert set(injected) == {
        "copy",
        "open_window",
        "paste",
        "send_enter",
        "sleep",
        "get_open_delay_sec",
        "get_enter_delay_sec",
    }
    assert injected["copy"] is deps.copy
    assert injected["open_window"] is deps.open_window
    assert injected["paste"] is deps.paste
    assert injected["send_enter"] is deps.send_enter
    assert injected["sleep"] is deps.sleep
    assert injected["get_enter_delay_sec"] is deps.get_enter_delay_sec
    assert seconds_before == 1.5
    assert seconds_after == 2.5
