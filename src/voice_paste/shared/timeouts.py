"""タイムアウトの値と設定のキーの組、入れ子の待ちの大小の確認、設定画面に出さないタイムアウトのキーの導出。

shared/settings.py の検証がこのファイルを使用するため、Settings は型の注釈のみで参照する（実行時に import すると循環する）。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import reduce
from typing import TYPE_CHECKING, cast, override

from pydantic import BaseModel

if TYPE_CHECKING:
    from voice_paste.shared.settings import Settings

TIMEOUTS_FIELD_NAME: str = "timeouts"
"""設定のモデルで、タイムアウトの設定を持つまとまりの項目名。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class TimeoutLimit:
    """待つ上限の秒数と、その値を持つ設定のキーの組。待つ処理は時間切れのエラーとログに両方を出す。"""

    sec: float
    """待つ上限の秒数。"""

    key: str
    """値を変える設定のキー（例 `api.timeouts.callback_sec`）。"""

    @override
    def __str__(self) -> str:
        """エラーとログに出す、秒数と設定のキーを並べた文を返却する。"""
        return f"{self.sec:g} 秒（設定 {self.key}）"


def get_timeout(settings: Settings, key: str) -> TimeoutLimit:
    """ドットで結んだ設定のキーの値を、キーと組にして返却する。"""
    sec = cast("float", reduce(getattr, key.split("."), settings))
    return TimeoutLimit(sec=sec, key=key)


def list_short_timeouts(settings: Settings) -> list[tuple[str, float]]:
    """外側の待ちのうち、内側の待ちの 1 件より短いものを、（外側のキー, 最も長い内側の待ちの秒数）で返却する。"""
    api = settings.api.timeouts
    service = settings.service.timeouts
    # 常駐サービスの終了は複数の待ちが順に並ぶ。全てが同時に上限まで掛かる前提の合計とは比べず、最も長い 1 件と比べる
    exit_waits = [
        settings.hotkeys.timeouts.stop_sec,
        settings.hotkeys.timeouts.gsettings_sec * 2,
        service.timer_stop_sec,
        api.stop_sec,
        settings.recording.timeouts.segment_stop_sec,
        settings.recording.timeouts.fade_stop_sec * 2,
        settings.recording.timeouts.display_release_sec * 2,
        *(engine.stop_wait_sec() for engine in settings.list_engine_settings()),
        settings.diarization.timeouts.stop_sec * 2,
        settings.keyboard.timeouts.focused_window_sec,
        service.quit_listener_stop_sec,
    ]
    # （外側のキー, 外側の秒数, 最も長い内側の秒数）
    nested = [
        ("api.timeouts.stop_sec", api.stop_sec, api.stop_grace_sec),
        ("service.timeouts.previous_exit_sec", service.previous_exit_sec, max(exit_waits)),
    ]
    return [(key, inner) for key, outer, inner in nested if outer < inner]


def timeout_setting_keys(model: type[BaseModel]) -> frozenset[str]:
    """設定のモデルをたどり、名前が `timeouts` のまとまりのキーを全て返却する（一覧の要素はたどらない）。"""
    keys: set[str] = set()
    for name, field in model.model_fields.items():
        # タイムアウトのまとまりか
        if name == TIMEOUTS_FIELD_NAME:
            # そう: キーを加え、中はたどらない
            keys.add(name)
        elif isinstance(field.annotation, type) and issubclass(field.annotation, BaseModel):
            # ほかのまとまり: 中のキーに、このまとまりの名前を付ける
            keys.update(f"{name}.{key}" for key in timeout_setting_keys(field.annotation))
    return frozenset(keys)
