"""登録した文字起こしのエンジンの一覧と、名前からエンジン・エンジンの設定を取得する関数。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from voice_paste.features.transcription.engines.haas import HAAS_FALLBACK_MESSAGE, start_haas
from voice_paste.features.transcription.engines.local_whisper import start_local_whisper
from voice_paste.features.transcription.engines.openai import start_openai
from voice_paste.features.transcription.types import EngineSpec
from voice_paste.integrations.haas.settings import HaasSettings
from voice_paste.integrations.openai.settings import OpenAISettings
from voice_paste.integrations.whisper.settings import LocalWhisperSettings
from voice_paste.shared.errors import StartupError
from voice_paste.shared.os_kind import OsKind
from voice_paste.shared.settings import EngineSettingsBase, Settings

if TYPE_CHECKING:
    from collections.abc import Sequence

ENGINES: tuple[EngineSpec, ...] = (
    EngineSpec(
        name="local_whisper",
        title="ローカルの Whisper",
        settings_model=LocalWhisperSettings,
        start=start_local_whisper,
        reports_progress=True,
    ),
    EngineSpec(
        name="openai",
        title="OpenAI API",
        settings_model=OpenAISettings,
        start=start_openai,
        reports_progress=False,
    ),
    EngineSpec(
        name="haas",
        title="Haas（WSL）",
        settings_model=HaasSettings,
        start=start_haas,
        reports_progress=False,
        fallback="local_whisper",
        fallback_message=HAAS_FALLBACK_MESSAGE,
        unavailable_on=frozenset({OsKind.LINUX}),
    ),
)
"""登録した文字起こしのエンジン。エンジンを 1 つ追加するときに既存のモジュールで変えるのはここだけ。"""


def find_engine(name: str) -> EngineSpec:
    """名前のエンジンを ENGINES から返却する。登録していない名前は StartupError。"""
    # 呼ぶたびにモジュールの ENGINES を参照する（テストが一覧を差し替える）
    spec = next((engine for engine in ENGINES if engine.name == name), None)
    if spec is None:
        msg = f"登録していない文字起こしのエンジンです: {name}"
        raise StartupError(msg)
    return spec


def get_engine_settings[T: EngineSettingsBase](settings: Settings, name: str, model: type[T]) -> T:
    """設定の transcription から、名前のエンジンの設定を指定したモデルの型で返却する。"""
    value = getattr(settings.transcription, name, None)
    # 項目が無いか型が違うのは登録の誤り
    if not isinstance(value, model):
        msg = f"transcription.{name} が {model.__name__} ではない（{type(value).__name__}）"
        raise TypeError(msg)
    return value


def hidden_engine_setting_keys(
    os_kind: OsKind, engines: Sequence[EngineSpec] = ENGINES
) -> frozenset[str]:
    """os_kind で使用できないエンジンの設定のキー（設定画面で出さない欄）を返却する。"""
    return frozenset(
        f"transcription.{engine.name}.{field_name}"
        for engine in engines
        if os_kind in engine.unavailable_on
        for field_name in engine.settings_model.model_fields
    )
