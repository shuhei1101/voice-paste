"""ホットキーの録音セッションが、確定で選んだ出力先・ブラウザ添付のプリセットへ届ける結合テスト。

SessionManager でホットキーの録音セッションを始めて確定し、main.py の配線（_wire_outputs）で作った出力先へ届くことを確かめる。
マイク・システム音量・文字起こしのエンジンと、キーボード・ブラウザのアダプタ（copy_to_clipboard・send_paste・send_enter・open_app_window）・間（time.sleep）は偽物。
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import call

from tests.support.settings import default_output, make_settings
from voice_paste.features.outputs.browser.settings import BrowserPreset

if TYPE_CHECKING:
    from collections.abc import Callable

    from tests.integration.helpers import OutputStack
    from voice_paste.shared.settings import Settings

CHAT_URL = "https://chatgpt.com"


def test_normal_when_paste_and_send(output_stack: Callable[[Settings | None], OutputStack]) -> None:
    """貼り付けて送信を選んで確定すると、コピー・貼り付け・待ち・Enter の順に届く（正常系）。"""
    # 準備
    stack = output_stack(None)

    # 実行
    stack.confirm("paste_and_send")

    # 検証
    assert stack.wait_for_idle()
    assert stack.adapters.mock_calls == [
        call.copy_to_clipboard("てすと"),
        call.send_paste("<ctrl>+v"),
        call.sleep(0.5),
        call.send_enter(()),
    ]
    assert "delivery_failed" not in stack.events()


def test_normal_when_enter_modifiers(
    output_stack: Callable[[Settings | None], OutputStack],
) -> None:
    """貼り付けて送信で Ctrl をオンにして確定すると、待った後に Ctrl を押したまま Enter を送信する（正常系）。"""
    # 準備
    settings = make_settings(
        outputs=[
            default_output("paste_and_send", enter_modifiers=["ctrl"]),
            default_output("paste_only"),
            default_output("copy_only"),
        ]
    )
    stack = output_stack(settings)

    # 実行
    stack.confirm("paste_and_send")

    # 検証
    assert stack.wait_for_idle()
    assert stack.adapters.mock_calls == [
        call.copy_to_clipboard("てすと"),
        call.send_paste("<ctrl>+v"),
        call.sleep(0.5),
        call.send_enter(("ctrl",)),
    ]
    assert "delivery_failed" not in stack.events()


def test_normal_when_browser_preset(
    output_stack: Callable[[Settings | None], OutputStack],
) -> None:
    """ブラウザ添付のプリセットを選んで確定すると、その URL を開いて貼り付けて Enter まで送信する（正常系）。"""
    # 準備
    preset = BrowserPreset(title="ChatGPT", url=CHAT_URL)
    stack = output_stack(make_settings(presets=[preset]))

    # 実行
    stack.confirm(preset=preset)

    # 検証
    assert stack.wait_for_idle()
    assert stack.adapters.mock_calls == [
        call.copy_to_clipboard("てすと"),
        call.open_app_window(CHAT_URL),
        call.sleep(3.0),
        call.send_paste("<ctrl>+v"),
        call.sleep(0.5),
        call.send_enter(),
    ]
    assert "delivery_failed" not in stack.events()


def test_normal_when_browser_preset_and_enter_modifiers(
    output_stack: Callable[[Settings | None], OutputStack],
) -> None:
    """貼り付けて送信で Ctrl をオンにしていても、ブラウザ添付のプリセットは修飾キーなしで Enter を送信する（正常系）。"""
    # 準備
    preset = BrowserPreset(title="ChatGPT", url=CHAT_URL)
    settings = make_settings(
        presets=[preset],
        outputs=[
            default_output("paste_and_send", enter_modifiers=["ctrl"]),
            default_output("paste_only"),
            default_output("copy_only"),
        ],
    )
    stack = output_stack(settings)

    # 実行
    stack.confirm(preset=preset)

    # 検証
    assert stack.wait_for_idle()
    assert stack.adapters.mock_calls == [
        call.copy_to_clipboard("てすと"),
        call.open_app_window(CHAT_URL),
        call.sleep(3.0),
        call.send_paste("<ctrl>+v"),
        call.sleep(0.5),
        call.send_enter(),
    ]
    assert "delivery_failed" not in stack.events()


def test_normal_when_browser_preset_without_enter(
    output_stack: Callable[[Settings | None], OutputStack],
) -> None:
    """Enter まで送信しないブラウザ添付のプリセットを選んで確定すると、貼り付けで止まる（正常系）。"""
    # 準備
    preset = BrowserPreset(title="ChatGPT", url=CHAT_URL, send_enter=False)
    settings = make_settings(
        presets=[preset],
        preset_options=dict(browser=dict(open_delay_sec=1.0)),
    )
    stack = output_stack(settings)

    # 実行
    stack.confirm(preset=preset)

    # 検証
    assert stack.wait_for_idle()
    assert stack.adapters.mock_calls == [
        call.copy_to_clipboard("てすと"),
        call.open_app_window(CHAT_URL),
        call.sleep(1.0),
        call.send_paste("<ctrl>+v"),
    ]
    assert "delivery_failed" not in stack.events()


def test_error_when_output_disabled(output_stack: Callable[[Settings | None], OutputStack]) -> None:
    """設定でオフの出力先を選んで確定すると、届けずに delivery_failed を知らせて待機中に戻る（異常系）。"""
    # 準備
    settings = make_settings(
        outputs=[
            default_output("paste_and_send"),
            default_output("paste_only"),
            default_output("copy_only", enabled=False),
        ]
    )
    stack = output_stack(settings)

    # 実行
    stack.confirm("copy_only")

    # 検証
    assert stack.wait_for_idle()
    assert stack.adapters.mock_calls == []
    assert "delivery_failed" in stack.events()
