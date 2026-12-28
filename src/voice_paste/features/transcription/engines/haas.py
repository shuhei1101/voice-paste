"""Haas の文字起こしのエンジンを起動する関数。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from voice_paste.features.transcription.types import EngineOutput
from voice_paste.integrations.haas.server import HaasServer
from voice_paste.integrations.haas.settings import HaasSettings
from voice_paste.integrations.haas.transcriber import HaasTranscriber
from voice_paste.shared.timeouts import get_timeout

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.transcription.types import EngineDeps, EngineFn
    from voice_paste.shared.types import ProgressFn

HAAS_FALLBACK_MESSAGE: str = "Haas のサーバーへ接続できないため、ローカルの Whisper で起こします。"
"""Haas からローカルの Whisper へ切り戻したときの通知の文。"""

HAAS_SETTING_LABELS: dict[str, str] = {"model": "モデル", "dtype": "計算の精度", "device": "装置"}
"""動いている Haas のサーバーが設定と違うときの通知に出す項目の名前（画面設計『トレイの通知』の {違う項目}）。"""

HAAS_SETTING_SEPARATOR: str = "・"
"""通知に出す違う項目の名前をつなぐ文字。"""

TIMEOUTS_KEY: str = "transcription.haas.timeouts"
"""Haas のタイムアウトのまとまりの設定のキー。"""


def start_haas(deps: EngineDeps) -> tuple[EngineFn, Callable[[], None]]:
    """Haas のサーバーを確認して文字起こしを作る。サーバーへ接続できなければ EngineError。"""
    # 一覧（registry）が各エンジンの起動する関数を import するため、取得する関数は呼んだときに import する
    from voice_paste.features.transcription.registry import get_engine_settings

    # 1. サーバーを作り、確認を始める前に止める関数を引き渡す
    settings = get_engine_settings(deps.settings, "haas", HaasSettings)
    connect_timeout = get_timeout(deps.settings, f"{TIMEOUTS_KEY}.connect_sec")
    server = HaasServer(
        settings=settings,
        start_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.start_sec"),
        connect_timeout=connect_timeout,
    )
    deps.on_engine_created(server.stop)

    # 2. サーバーを確認する（接続できなければ EngineError のまま送出し、build_engine が切り戻す）
    differs = server.ensure_started()

    # 3. 起動の前から動いていたサーバーが設定と違えば通知し、そのサーバーのまま起こす
    if differs:
        names = HAAS_SETTING_SEPARATOR.join(HAAS_SETTING_LABELS[item] for item in differs)
        deps.notify("engine_settings_mismatch", names)

    def get_haas_settings() -> HaasSettings:
        """送信するたびに今の設定の Haas の設定を返却する。"""
        return get_engine_settings(deps.get_settings(), "haas", HaasSettings)

    # 4. 表記のヒントと調整の値を送信するたびに読み込む文字起こしを作る
    transcriber = HaasTranscriber(
        port=settings.port,
        get_vocabulary=deps.get_vocabulary,
        get_settings=get_haas_settings,
        ensure_server=server.ensure_started,
        connect_timeout=connect_timeout,
        response_timeout=get_timeout(deps.settings, f"{TIMEOUTS_KEY}.response_sec"),
    )

    def transcribe(
        audio_path: Path,
        *,
        on_progress: ProgressFn | None = None,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> EngineOutput:
        """サーバーの text を 1 つの区間（空なら区間なし）に、文を行にした EngineOutput にする。"""
        transcript = transcriber.transcribe(
            audio_path, on_progress=on_progress, hint=hint, allow_focus=allow_focus
        )
        return EngineOutput(
            segments=[transcript.text] if transcript.text else [], timed=transcript.lines
        )

    return transcribe, server.stop
