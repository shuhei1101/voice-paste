"""runtime/hotkey.py（HotkeyListener の start・stop、validate_hotkeys）の単体テスト。

pynput の GlobalHotKeys は、受付を始めずに登録と開始・停止の呼び出しだけを覚える偽物に差し替える。
書式を読めないことの確かめは、本物の pynput の読み取りで行う。
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

import pytest

from tests.support.timeouts import TEST_TIMEOUT_KEY, make_limit

if TYPE_CHECKING:
    from collections.abc import Callable

START_KEY = "<ctrl>+<alt>+d"
INVALID_KEY = "<ctrl>+<nokey>"
STOP_TIMEOUT_SEC = 0.5


class FakeGlobalHotKeys:
    """pynput.keyboard.GlobalHotKeys の偽物。登録された組と、start・stop・join の呼ばれた順と join に渡された上限を覚える。

    alive が True の間は、join が戻ってもスレッドが終わっていない（is_alive が True）状態を表す。
    """

    def __init__(self, hotkeys: dict[str, Callable[[], None]]) -> None:
        self.hotkeys = hotkeys
        self.calls: list[str] = []
        self.join_timeouts: list[float | None] = []
        self.alive = False

    def start(self) -> None:
        """受付を始めたことを覚える。"""
        self.calls.append("start")

    def stop(self) -> None:
        """受付を止めたことを覚える。"""
        self.calls.append("stop")

    def join(self, timeout: float | None = None) -> None:
        """スレッドの終わりを待ったことと、渡された上限を覚える。"""
        self.calls.append("join")
        self.join_timeouts.append(timeout)

    def is_alive(self) -> bool:
        """スレッドがまだ終わっていないか。"""
        return self.alive


@pytest.fixture
def listeners(monkeypatch: pytest.MonkeyPatch) -> list[FakeGlobalHotKeys]:
    """GlobalHotKeys を偽物に差し替え、作られた偽物を作られた順に並べたリストを返す。"""
    created: list[FakeGlobalHotKeys] = []

    def _factory(hotkeys: dict[str, Callable[[], None]]) -> FakeGlobalHotKeys:
        """偽物を作って控える。"""
        fake = FakeGlobalHotKeys(hotkeys)
        created.append(fake)
        return fake

    monkeypatch.setattr("pynput.keyboard.GlobalHotKeys", _factory)
    return created


class CountingHandler:
    """呼ばれた回数を覚える関数。raise_always が True なら、呼ばれるたびに例外を出す。"""

    def __init__(self, *, raise_always: bool = False) -> None:
        self.count = 0
        self._raise_always = raise_always

    def __call__(self) -> None:
        """呼ばれた回数を 1 増やす。"""
        self.count += 1
        if self._raise_always:
            msg = "関数の失敗"
            raise RuntimeError(msg)


# === HotkeyListener.start ===


def test_start(listeners: list[FakeGlobalHotKeys]) -> None:
    """登録したホットキーで関数を呼ぶ（正常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener

    # 準備
    handler = CountingHandler()
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))

    # 実行
    listener.start({START_KEY: handler})
    listeners[0].hotkeys[START_KEY]()

    # 検証
    assert handler.count == 1
    assert listeners[0].calls == ["start"]


def test_start_when_restarted(listeners: list[FakeGlobalHotKeys]) -> None:
    """張り直すと前の受付を止める（正常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener

    # 準備
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))
    listener.start({START_KEY: CountingHandler()})

    # 実行
    listener.start({START_KEY: CountingHandler()})

    # 検証
    assert len(listeners) == 2
    assert listeners[0].calls == ["start", "stop", "join"]
    assert listeners[1].calls == ["start"]


def test_start_when_handler_raised(
    listeners: list[FakeGlobalHotKeys], caplog: pytest.LogCaptureFixture
) -> None:
    """関数の例外で受付を止めない（正常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener

    # 準備
    caplog.set_level(logging.ERROR)
    handler = CountingHandler(raise_always=True)
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))
    listener.start({START_KEY: handler})

    # 実行
    listeners[0].hotkeys[START_KEY]()
    after_first_call = [record for record in caplog.records if record.levelno == logging.ERROR]
    listeners[0].hotkeys[START_KEY]()

    # 検証
    assert len(after_first_call) == 1
    assert handler.count == 2


def test_start_when_invalid_hotkey() -> None:
    """読めない書式は断る（異常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener
    from voice_paste.shared.errors import HotkeyError

    # 準備
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))

    # 実行・検証
    with pytest.raises(HotkeyError):
        listener.start({INVALID_KEY: CountingHandler()})


def test_start_when_invalid_hotkey_while_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """張り直しに失敗しても前の受付を止めない（異常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener
    from voice_paste.shared.errors import HotkeyError

    # 準備: 2 回目の生成だけが書式を読めずに ValueError を出す
    created: list[FakeGlobalHotKeys] = []

    def _factory(hotkeys: dict[str, Callable[[], None]]) -> FakeGlobalHotKeys:
        """1 回目は偽物を作り、2 回目は ValueError を出す。"""
        if created:
            msg = "書式を読めない"
            raise ValueError(msg)
        fake = FakeGlobalHotKeys(hotkeys)
        created.append(fake)
        return fake

    monkeypatch.setattr("pynput.keyboard.GlobalHotKeys", _factory)
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))
    listener.start({START_KEY: CountingHandler()})

    # 実行・検証
    with pytest.raises(HotkeyError):
        listener.start({INVALID_KEY: CountingHandler()})
    assert created[0].calls == ["start"]


# === HotkeyListener.stop ===


def test_stop(listeners: list[FakeGlobalHotKeys]) -> None:
    """止めた後は動いていない（正常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener

    # 準備
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))
    listener.start({START_KEY: CountingHandler()})

    # 実行
    listener.stop()
    listener.stop()

    # 検証
    assert listeners[0].calls == ["start", "stop", "join"]


def test_stop_when_join_timed_out(
    listeners: list[FakeGlobalHotKeys], caplog: pytest.LogCaptureFixture
) -> None:
    """スレッドが上限までに終わらなくても戻る（正常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener

    # 準備: join が戻ってもスレッドが終わっていない受付を始める
    caplog.set_level(logging.WARNING)
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))
    listener.start({START_KEY: CountingHandler()})
    listeners[0].alive = True

    # 実行
    listener.stop()
    listener.start({START_KEY: CountingHandler()})

    # 検証: 上限を付けて待ち、手放した受付は止め直さず、新しい受付だけが動いている
    assert listeners[0].join_timeouts == [STOP_TIMEOUT_SEC]
    assert listeners[0].calls == ["start", "stop", "join"]
    assert len([record for record in caplog.records if record.levelno == logging.WARNING]) == 1
    assert "0.5 秒" in caplog.text
    assert TEST_TIMEOUT_KEY in caplog.text
    assert listeners[1].calls == ["start"]


# === validate_hotkeys ===


def test_validate_hotkeys() -> None:
    """読める書式は通す（正常系）。"""
    from voice_paste.runtime.hotkey import validate_hotkeys

    # 実行・検証（例外が出ない）
    validate_hotkeys(["<ctrl>+<alt>+d", "<ctrl>+<shift>+<f5>"])


def test_validate_hotkeys_when_invalid() -> None:
    """読めない書式を断る（異常系）。"""
    from voice_paste.runtime.hotkey import validate_hotkeys
    from voice_paste.shared.errors import HotkeyError

    # 実行・検証
    with pytest.raises(HotkeyError, match=re.escape(INVALID_KEY)):
        validate_hotkeys([INVALID_KEY])


# === HotkeyListener.set_suspended ===


def test_set_suspended(listeners: list[FakeGlobalHotKeys]) -> None:
    """伝えない間は関数を呼ばず、戻すとまた呼ぶ（正常系）。"""
    from voice_paste.runtime.hotkey import HotkeyListener

    # 準備
    handler = CountingHandler()
    listener = HotkeyListener(make_limit(STOP_TIMEOUT_SEC))
    listener.start({START_KEY: handler})
    wrapped = listeners[0].hotkeys[START_KEY]

    # 実行
    listener.set_suspended(True)
    wrapped()
    count_while_suspended = handler.count
    listener.set_suspended(False)
    wrapped()

    # 検証
    assert count_while_suspended == 0
    assert handler.count == 1
    assert "stop" not in listeners[0].calls
