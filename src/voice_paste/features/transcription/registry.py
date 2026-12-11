"""登録した文字起こしのエンジンの一覧と、名前からエンジン・エンジンの設定を取得する関数。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from voice_paste.features.transcription.engines.haas import HAAS_FALLBACK_MESSAGE, start_haas
from voice_paste.features.transcription.engines.local_whisper import start_local_whisper
from voice_paste.features.transcription.engines.openai import start_openai
from voice_paste.features.transcription.types import EngineSpec
from voice_paste.integrations.haas.settings import HaasSettings
from voice_paste.integrations.openai.settings import OpenAISettings
from voice_paste.integrations.whisper.settings import LocalWhisperSettings
from voice_paste.shared.errors import StartupError, UnsupportedOptionError
from voice_paste.shared.os_kind import OsKind
from voice_paste.shared.settings import EngineSettingsBase, Settings
from voice_paste.shared.types import EngineInfo

if TYPE_CHECKING:
    from collections.abc import Sequence

    from voice_paste.shared.types import TranscriptionOptions

logger = logging.getLogger(__name__)

ENGINES: tuple[EngineSpec, ...] = (
    EngineSpec(
        name="local_whisper",
        title="ローカルの Whisper",
        settings_model=LocalWhisperSettings,
        start=start_local_whisper,
        reports_progress=True,
        supports_diarize=True,
        supports_line_breaks=True,
    ),
    EngineSpec(
        name="openai",
        title="OpenAI API",
        settings_model=OpenAISettings,
        start=start_openai,
        reports_progress=False,
        supports_diarize=True,
        supports_line_breaks=True,
    ),
    EngineSpec(
        name="haas",
        title="Haas（WSL）",
        settings_model=HaasSettings,
        start=start_haas,
        reports_progress=False,
        supports_diarize=True,
        supports_line_breaks=True,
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


def describe_engine(settings: Settings) -> EngineInfo:
    """設定のエンジンの名前・モデルの名前と、話者分離・改行に対応しているかを返却する。"""
    spec = find_engine(settings.transcription.engine)
    engine_settings = get_engine_settings(settings, spec.name, spec.settings_model)
    model = getattr(engine_settings, spec.settings_model.model_field)
    return EngineInfo(
        engine=spec.name,
        model=str(model),
        supports_diarize=spec.supports_diarize,
        supports_line_breaks=spec.supports_line_breaks,
    )


def check_options(settings: Settings, options: TranscriptionOptions) -> None:
    """指定した話者分離・改行に設定のエンジンが対応していなければ UnsupportedOptionError を送出する。"""
    spec = find_engine(settings.transcription.engine)
    unsupported = [
        name
        for name, requested, supported in (
            ("diarize", options.diarize, spec.supports_diarize),
            ("line_breaks", options.line_breaks, spec.supports_line_breaks),
        )
        if requested and not supported
    ]
    # 対応していないオプションがあれば、その名前を並べて断る
    if unsupported:
        names = "・".join(unsupported)
        logger.warning("対応していないオプションを断った（%s・%s）", spec.name, names)
        msg = f"今のエンジン（{spec.name}）は {names} に対応していません"
        raise UnsupportedOptionError(msg)
