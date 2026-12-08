"""ローカルの Whisper のエンジンの設定のモデル。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from voice_paste.shared.settings import RELOAD_RESTART, EngineSettingsBase


def _restart_field(default: Any, description: str, **constraints: Any) -> Any:  # noqa: ANN401 pydantic の Field と同じく、型の注釈を持つ項目へ代入できる値を返す
    """既定値・説明・再起動が要るマーカー・範囲を持つ項目を作る。"""
    return Field(
        default,
        description=description,
        json_schema_extra={"reload": RELOAD_RESTART},
        **constraints,
    )


class LocalWhisperSettings(EngineSettingsBase):
    """ローカルの Whisper の設定。項目の並びは設定画面のタブの欄の並び。"""

    model: str = _restart_field("large-v3", "faster-whisper のモデル")
    # Linux の既定（cpu・int8）は config/defaults.yaml の os_overrides が持つ
    device: Literal["cuda", "cpu"] = _restart_field("cuda", "動かすデバイス")
    compute_type: Literal["float16", "int8", "float32"] = _restart_field("float16", "計算の精度")
    language: str = _restart_field("ja", "認識する言語")
    cpu_threads: int = _restart_field(0, "CPU のスレッド数（0 は自動）", ge=0)
    num_workers: int = _restart_field(1, "並列のデコードの数", ge=1)
    beam_size: int = _restart_field(10, "ビームサーチの幅", ge=1)
    best_of: int = _restart_field(5, "サンプリングの候補の数", ge=1)
    temperature: float = _restart_field(0.0, "サンプリングの温度", ge=0)
    no_speech_threshold: float = _restart_field(0.6, "区間を無音とみなす確信度の閾値", ge=0, le=1)
    vad_filter: bool = _restart_field(True, "無音の区間を除くか")
    vad_threshold: float = _restart_field(0.5, "音声とみなす確信度の閾値", ge=0, le=1)
    vad_min_speech_ms: int = _restart_field(250, "これより短い音を雑音として除く（ミリ秒）", ge=0)
    vad_min_silence_ms: int = _restart_field(2000, "これ以上の無音で区間を区切る（ミリ秒）", ge=0)
    condition_on_previous_text: bool = _restart_field(
        False, "前の区間の文字を次の区間の文脈に使用するか"
    )
