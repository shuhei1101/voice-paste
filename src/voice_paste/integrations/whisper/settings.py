"""ローカルの Whisper のエンジンの設定のモデル。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal, override

from pydantic import BaseModel, ConfigDict, Field

from voice_paste.shared.settings import RELOAD_RESTART, EngineSettingsBase, timeout_field

if TYPE_CHECKING:
    from pydantic.fields import FieldInfo


def _restart_field(
    description: str, *, ge: float | None = None, le: float | None = None
) -> FieldInfo:
    """説明・再起動が要るマーカー・範囲を持つ項目を作る（既定値は宣言の代入が持つ）。"""
    info: FieldInfo = Field(
        description=description, json_schema_extra={"reload": RELOAD_RESTART}, ge=ge, le=le
    )
    return info


class LocalWhisperTimeouts(BaseModel):
    """文字起こしワーカーの準備・出力・終わりを待つ上限（秒）。"""

    model_config = ConfigDict(extra="forbid")

    first_ready_sec: Annotated[
        float, timeout_field("常駐アプリの起動時に、準備を終えるまで待つ上限。モデルの取得を含む")
    ] = 600.0
    ready_sec: Annotated[float, timeout_field("再起動したワーカーが準備を終えるまで待つ上限")] = (
        60.0
    )
    output_idle_sec: Annotated[
        float, timeout_field("文字起こし中に、出力が途絶えてから、応答しないと判定するまでの時間")
    ] = 120.0
    stop_sec: Annotated[
        float, timeout_field("標準入力を閉じた後と terminate の後の、それぞれの終わりを待つ上限")
    ] = 5.0


class LocalWhisperSettings(EngineSettingsBase):
    """ローカルの Whisper の設定。項目の並びは設定画面のタブの欄の並び。"""

    model: Annotated[str, _restart_field("faster-whisper のモデル")] = "large-v3"
    # Linux の既定（cpu・int8）は config/defaults.yaml の os_overrides が持つ
    device: Annotated[Literal["cuda", "cpu"], _restart_field("動かすデバイス")] = "cuda"
    compute_type: Annotated[Literal["float16", "int8", "float32"], _restart_field("計算の精度")] = (
        "float16"
    )
    language: Annotated[str, _restart_field("認識する言語")] = "ja"
    cpu_threads: Annotated[int, _restart_field("CPU のスレッド数（0 は自動）", ge=0)] = 0
    num_workers: Annotated[int, _restart_field("並列のデコードの数", ge=1)] = 1
    beam_size: Annotated[int, _restart_field("ビームサーチの幅", ge=1)] = 10
    best_of: Annotated[int, _restart_field("サンプリングの候補の数", ge=1)] = 5
    temperature: Annotated[float, _restart_field("サンプリングの温度", ge=0)] = 0.0
    no_speech_threshold: Annotated[
        float, _restart_field("区間を無音とみなす確信度の閾値", ge=0, le=1)
    ] = 0.6
    vad_filter: Annotated[bool, _restart_field("無音の区間を除くか")] = True
    vad_threshold: Annotated[float, _restart_field("音声とみなす確信度の閾値", ge=0, le=1)] = 0.5
    vad_min_speech_ms: Annotated[
        int, _restart_field("これより短い音を雑音として除く（ミリ秒）", ge=0)
    ] = 250
    vad_min_silence_ms: Annotated[
        int, _restart_field("これ以上の無音で区間を区切る（ミリ秒）", ge=0)
    ] = 2000
    condition_on_previous_text: Annotated[
        bool, _restart_field("前の区間の文字を次の区間の文脈に使用するか")
    ] = False
    timeouts: LocalWhisperTimeouts = Field(
        default_factory=LocalWhisperTimeouts, description="タイムアウト（設定画面には欄を出さない）"
    )

    @override
    def stop_wait_sec(self) -> float:
        """停止にかかる待ち（標準入力を閉じた後と、terminate の後）の秒数を返却する。"""
        return self.timeouts.stop_sec * 2
