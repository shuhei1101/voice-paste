"""ブラウザ添付。選んだプリセットの画面をアプリのウィンドウで開き、貼り付けて、設定によって Enter まで送信する。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from voice_paste.features.outputs.browser.settings import BrowserPreset, BrowserPresetOptions
from voice_paste.shared.errors import DeliveryError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from voice_paste.features.outputs.types import OutputDeps
    from voice_paste.shared.settings import PresetBase
    from voice_paste.shared.types import TranscriptionOutcome

logger = logging.getLogger(__name__)


def send_to_browser(
    outcome: TranscriptionOutcome,
    preset: PresetBase,
    *,
    copy: Callable[[str], None],
    open_window: Callable[[str], None],
    paste: Callable[[], None],
    send_enter: Callable[[], None],
    sleep: Callable[[float], None],
    get_open_delay_sec: Callable[[], float],
    get_enter_delay_sec: Callable[[], float],
) -> None:
    """起こした文字をクリップボードへ書き、プリセットの画面を開いて、設定の間を置いて貼り付け、Enter まで送信するなら Enter を送信する。"""
    # 1. ブラウザ添付のプリセットでなければ断る（種類と関数の取り違え）
    if not isinstance(preset, BrowserPreset):
        msg = f"ブラウザ添付のプリセットではありません（種類: {preset.kind}）"
        raise DeliveryError(msg)

    # 2. クリップボードへ書き、プリセットの URL をアプリのウィンドウで開く（失敗は DeliveryError のまま伝え、そこで止める）
    copy(outcome.text)
    open_window(preset.url)

    # 3. 画面が開くまで待ち、貼り付けのキーを送信する
    sleep(get_open_delay_sec())
    paste()

    # 4. Enter まで送信するプリセットだけ、貼り付けてから待って Enter を送信する（送信しないなら貼り付けで止める）
    if preset.send_enter:
        sleep(get_enter_delay_sec())
        send_enter()
    logger.info(
        "ブラウザ添付で届けた（%s・%s・Enter まで送信した: %s）",
        outcome.session_id,
        preset.title,
        preset.send_enter,
    )


def inject_browser(deps: OutputDeps) -> Mapping[str, object]:
    """send_to_browser に部分適用する copy・open_window・paste・send_enter・sleep・get_open_delay_sec・get_enter_delay_sec を返却する。"""

    def get_open_delay_sec() -> float:
        """呼ぶたびに今の設定のブラウザ添付の、開いてから貼り付けるまでの秒数を返却する。"""
        options: BrowserPresetOptions = deps.get_settings().preset_options.browser  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType] 種類のオプションは組み立てたモデルが持つ
        return options.open_delay_sec

    return {
        "copy": deps.copy,
        "open_window": deps.open_window,
        "paste": deps.paste,
        "send_enter": deps.send_enter,
        "sleep": deps.sleep,
        "get_open_delay_sec": get_open_delay_sec,
        "get_enter_delay_sec": deps.get_enter_delay_sec,
    }
