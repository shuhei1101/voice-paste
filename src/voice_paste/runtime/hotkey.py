"""グローバルのホットキーの受付（pynput の GlobalHotKeys を別のスレッドで動かす）。"""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from pynput import keyboard

from voice_paste.shared.errors import HotkeyError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from voice_paste.shared.timeouts import TimeoutLimit

logger = logging.getLogger(__name__)


def _guard(handler: Callable[[], None], suspended: threading.Event) -> Callable[[], None]:
    """pynput のスレッドで例外を出して受付を止めないよう、例外を握ってログに書く関数で包む。suspended が立っている間は呼ばない。"""

    def _guarded() -> None:
        """包んだ関数を呼び、想定外の例外はログに書いて握る。"""
        # 設定画面のホットキーの欄が入力待ちの間: 押されたキーを伝えない
        if suspended.is_set():
            return
        try:
            handler()
        except Exception:  # pynput のスレッドから漏らすと受付が止まるため
            logger.exception("ホットキーの処理で想定外の例外")

    return _guarded


def validate_hotkeys(hotkeys: Iterable[str]) -> None:
    """ホットキーを pynput が読めるかを、受付を始めずに確かめる。読めなければ HotkeyError を送出する。"""
    for hotkey in hotkeys:
        try:
            keyboard.HotKey.parse(hotkey)
        except ValueError as error:
            msg = f"ホットキーを読めません（{hotkey}）"
            raise HotkeyError(msg) from error


class HotkeyListener:
    """設定のホットキーを pynput で受け付け、押されたら配線された関数を呼ぶ。録音セッションは import しない。"""

    def __init__(self, stop_timeout: TimeoutLimit) -> None:
        """止めた受付のスレッドの終わりを待つ上限を受ける。受付はまだ始めない。"""
        # Linux の pynput は次のキー入力まで終わらないため、上限で手放す
        self._stop_timeout = stop_timeout
        self._listener: keyboard.GlobalHotKeys | None = None
        self._lock = threading.Lock()
        self._suspended = threading.Event()

    def start(self, bindings: dict[str, Callable[[], None]]) -> None:
        """ホットキーと関数の組を登録して受付を始める。動いていれば、新しい受付を作れたときだけ入れ替える。"""
        with self._lock:
            # 1. 各関数を、伝えない間は呼ばずに戻り、例外を握る関数で包む
            guarded = {
                hotkey: _guard(handler, self._suspended) for hotkey, handler in bindings.items()
            }

            # 2. 新しい受付を先に作る（作るときに pynput が書式を確かめる。読めなければ動いている受付はそのまま）
            try:
                new_listener = keyboard.GlobalHotKeys(guarded)
            except ValueError as error:
                msg = f"ホットキーを読めません（{error}）"
                raise HotkeyError(msg) from error

            # 3. 動いている受付があれば止め、スレッドの終わりを上限まで待つ
            self._stop_running()

            # 4. 新しい受付を始める
            new_listener.start()
            self._listener = new_listener
            logger.info("ホットキーの受付を始めた（%s）", ", ".join(bindings))

    def set_suspended(self, suspended: bool) -> None:
        """押されたホットキーを関数へ伝えるかを切り替える（受付は止めない）。"""
        if suspended:
            self._suspended.set()
        else:
            self._suspended.clear()

    def stop(self) -> None:
        """受付を止め、スレッドの終わりを上限まで待つ。上限を過ぎたら手放して戻る。動いていなければ何もしない。"""
        with self._lock:
            self._stop_running()

    def _stop_running(self) -> None:
        """動いている受付があれば止め、スレッドの終わりを上限まで待って手放す（ロックを取った中で呼ぶ）。"""
        if self._listener is not None:
            self._listener.stop()
            self._listener.join(self._stop_timeout.sec)
            # 上限までにスレッドが終わらなかったか
            if self._listener.is_alive():
                # 終わらなかった: 手放して進む（pynput のスレッドは daemon のため、プロセスの終了を妨げない）
                logger.warning(
                    "ホットキーの受付が %s 待っても終わらないため手放した", self._stop_timeout
                )
            self._listener = None
