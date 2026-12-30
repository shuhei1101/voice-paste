"""Haas の文字起こしのエンジンの設定のモデルと、その項目の確認。"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Annotated, ClassVar, Literal, LiteralString, override

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError

from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio
from voice_paste.shared.settings import (
    RELOAD_IMMEDIATE,
    RELOAD_RESTART,
    EngineSettingsBase,
    timeout_field,
)

if TYPE_CHECKING:
    from pydantic.config import JsonDict
    from pydantic.fields import FieldInfo

HAAS_MODEL_EMPTY_ERROR_TYPE: LiteralString = "haas_model_empty"
"""Haas のモデルが空のときの、失敗の種類。"""

HAAS_DEVICE_FORM_ERROR_TYPE: LiteralString = "haas_device_form"
"""Haas の装置が HAAS_DEVICE_PATTERN に合わないときの、失敗の種類。"""

HAAS_SEPARATOR_TOO_LONG_ERROR_TYPE: LiteralString = "haas_separator_too_long"
"""Haas の区切りをつなぐ文字が HAAS_SEPARATOR_MAX_LENGTH 文字を超えるときの、失敗の種類。"""

HAAS_DEVICE_PATTERN: re.Pattern[str] = re.compile(r"\A(cuda(:\d+)?|cpu)\Z")
"""transcription.haas.device に許可する形式（cuda・cuda:{番号}・cpu）。"""

HAAS_SEPARATOR_MAX_LENGTH: int = 16
"""transcription.haas.separator の文字数の上限（Haas のサーバーの要求の制約と同じ）。"""

HAAS_NOTE: str = (
    "文字起こしのエンジンが Haas（WSL）のときに使う。"
    "WSL2 のネットワークを mirrored にし、このディストリビューションにサーバーの環境を作っておく。"
    "空なら WSL の既定のディストリビューションを使う。"
)
"""Haas の設定のまとまりの欄の下に出す補助文。"""

HAAS_DTYPE_LABELS: dict[str, str] = {
    "auto": "自動",
    "bfloat16": "bfloat16",
    "float16": "float16",
    "float32": "float32",
}
"""Haas の計算の精度の値 → 設定画面のラジオボタンの名前。"""

HAAS_MODE_LABELS: dict[str, str] = {
    "verbatim": "残す（逐語表記）",
    "intended": "除く（意図表記）",
}
"""Haas の表記の値 → 設定画面のフィラーの扱いのラジオボタンの名前。"""


def _haas_field(
    description: str,
    note: str | None,
    *,
    reload: str,
    ge: float | None = None,
    le: float | None = None,
) -> FieldInfo:
    """説明・補助文・再起動が要るかのマーカー・範囲を持つ Haas の設定の項目を作る（既定値は宣言の代入が持つ）。"""
    extra: JsonDict = {"reload": reload}
    # 補助文があれば欄の下に出す
    if note is not None:
        extra["note"] = note
    info: FieldInfo = Field(description=description, json_schema_extra=extra, ge=ge, le=le)
    return info


def _check_model(value: str) -> str:
    """前後の空白を除いて空のモデルを断る。"""
    if not value.strip():
        raise PydanticCustomError(
            HAAS_MODEL_EMPTY_ERROR_TYPE, "モデルの名前かパスを入れてください。"
        )
    return value


def _check_device(value: str) -> str:
    """HAAS_DEVICE_PATTERN に合わない装置を断る。"""
    if HAAS_DEVICE_PATTERN.match(value) is None:
        raise PydanticCustomError(
            HAAS_DEVICE_FORM_ERROR_TYPE,
            "cuda・cuda:0 のような番号つきの cuda・cpu のどれかを入れてください。",
        )
    return value


def _check_separator(value: str) -> str:
    """HAAS_SEPARATOR_MAX_LENGTH 文字を超える区切りをつなぐ文字を断る。"""
    if len(value) > HAAS_SEPARATOR_MAX_LENGTH:
        raise PydanticCustomError(
            HAAS_SEPARATOR_TOO_LONG_ERROR_TYPE,
            "{max_length} 文字以内で入れてください。",
            {"max_length": HAAS_SEPARATOR_MAX_LENGTH},
        )
    return value


def _strip_focus_audio(value: str) -> str:
    """前後の空白と、パス全体を囲む引用符（"）を除く（エクスプローラーの「パスのコピー」は引用符を付ける）。"""
    stripped = value.strip()
    if len(stripped) >= len('""') and stripped.startswith('"') and stripped.endswith('"'):
        return stripped[1:-1].strip()
    return stripped


class HaasTimeouts(BaseModel):
    """Haas のサーバーの起動・接続・応答を待つ上限（秒）。"""

    model_config = ConfigDict(extra="forbid")

    start_sec: Annotated[float, timeout_field("サーバーを起動してから応答するまで待つ上限")] = 120.0
    connect_sec: Annotated[
        float, timeout_field("接続と、応答の確認・停止の要求の応答のそれぞれを待つ上限")
    ] = 10.0
    response_sec: Annotated[float, timeout_field("文字起こしの結果を待つ上限")] = 200.0


class HaasSettings(EngineSettingsBase):
    """Haas の文字起こしのサーバーを動かす WSL のディストリビューション・待ち受けのポートと、認識の調整の値。

    model・dtype・device はサーバーの起動で決まるため restart、ほかの調整の値は送信するたびに読むため immediate。
    範囲は Haas のサーバーの要求の制約と同じにする（サーバーは別のサブシステムで import できないため、値は両方に持つ）。
    """

    distribution: str = Field(
        default="",
        description="WSL のディストリビューション",
        json_schema_extra={"reload": RELOAD_RESTART, "note": HAAS_NOTE},
    )
    port: Annotated[
        int, _haas_field("サーバーのポート", None, reload=RELOAD_RESTART, ge=1024, le=65535)
    ] = 47824
    model: Annotated[
        str,
        _haas_field(
            "モデル",
            "Hugging Face Hub のモデルの名前か、WSL の中の .nemo ファイルのパス。",
            reload=RELOAD_RESTART,
        ),
    ] = "third-intelligence/Haas-ja-v1.5"
    dtype: Literal["auto", "bfloat16", "float16", "float32"] = Field(
        default="auto",
        description="計算の精度",
        json_schema_extra={
            "reload": RELOAD_RESTART,
            "choice_labels": {**HAAS_DTYPE_LABELS},
            "note": "自動は GPU では bfloat16、CPU では float32。公開された精度と速さは bfloat16 で測られている。",
        },
    )
    device: Annotated[
        str, _haas_field("装置", "cuda・cuda:{番号}・cpu のどれか。", reload=RELOAD_RESTART)
    ] = "cuda"
    mode: Literal["verbatim", "intended"] = Field(
        default="verbatim",
        description="フィラーの扱い",
        json_schema_extra={
            "reload": RELOAD_IMMEDIATE,
            "choice_labels": {**HAAS_MODE_LABELS},
            "note": (
                "フィラーは「えーと」「あのー」などの言葉。除く場合も、言い直しは残ることがある。"
                "モデルが Haas-ja-v1.0 のときは、残したまま起こす。"
            ),
        },
    )
    focus_audio: Annotated[
        str,
        _haas_field(
            "フォーカスモードの登録音声",
            "自分の声だけを録音した 0.5〜60 秒の音声ファイルのパスを入れると、"
            "この PC のマイクの録音で、その声を優先して起こす。"
            "話者分離を指定した録音・音声ファイル・ブラウザから送信した音声には使わない。"
            "空なら使わない。モデルが Haas-ja-v1.0 のときは使えない。",
            reload=RELOAD_IMMEDIATE,
        ),
    ] = ""
    alpha: Annotated[
        float,
        _haas_field(
            "手がかりの強さ",
            "表記のヒントの単語をどれだけ強く優先するか。"
            "上げると聞き逃した単語を検出しやすくなるが、話していない単語を出力することも増える。",
            reload=RELOAD_IMMEDIATE,
            ge=0.0,
            le=10.0,
        ),
    ] = 2.0
    guard: Annotated[
        bool,
        _haas_field(
            "手がかりの採否を確認する",
            "手がかりなしでも起こし、ヒントの単語が丸ごと入った変化だけを採用する。",
            reload=RELOAD_IMMEDIATE,
        ),
    ] = True
    short_audio_limit_sec: Annotated[
        float,
        _haas_field(
            "一度に起こす長さの上限（秒）",
            "これより長い音声は静かな箇所で区切って起こす。モデルが学習した発話は約 30 秒まで。",
            reload=RELOAD_IMMEDIATE,
            ge=1.0,
            le=60.0,
        ),
    ] = 30.0
    chunk_sec: Annotated[
        float,
        _haas_field(
            "区切る長さ（秒）",
            "区切る位置は、この長さの前後でいちばん静かな箇所にずらす。",
            reload=RELOAD_IMMEDIATE,
            ge=1.0,
            le=60.0,
        ),
    ] = 30.0
    search_sec: Annotated[
        float,
        _haas_field("静かな箇所を探す幅（秒）", None, reload=RELOAD_IMMEDIATE, ge=0.0, le=10.0),
    ] = 2.0
    window_sec: Annotated[
        float, _haas_field("静かさを測る窓（秒）", None, reload=RELOAD_IMMEDIATE, ge=0.01, le=1.0)
    ] = 0.1
    separator: Annotated[
        str,
        _haas_field(
            "区切りをつなぐ文字",
            "既定は空（日本語は単語の間を空けない）。",
            reload=RELOAD_IMMEDIATE,
        ),
    ] = ""
    # 既定は PoC で約 176 秒の音声を 0.18 秒で起こした値。変えると、確度の近い箇所の結果がまれに変わる
    batch_size: Annotated[
        int,
        _haas_field(
            "まとめて起こす数",
            "長い音声の区切りをいくつまとめて起こすか。変えると紙一重の箇所の結果がまれに変わる。",
            reload=RELOAD_IMMEDIATE,
            ge=1,
            le=256,
        ),
    ] = 64
    timeouts: HaasTimeouts = Field(
        default_factory=HaasTimeouts, description="タイムアウト（設定画面には欄を出さない）"
    )

    port_field: ClassVar[str | None] = "port"
    """Settings の確認が `api.port` との重なりを断る、待ち受けのポートの項目。"""

    @field_validator("model")
    @classmethod
    def _model_must_not_be_empty(cls, value: str) -> str:
        """前後の空白を除いて空のモデルを断る。"""
        return _check_model(value)

    @field_validator("device")
    @classmethod
    def _device_must_match_form(cls, value: str) -> str:
        """cuda・cuda:{番号}・cpu 以外の装置を断る。"""
        return _check_device(value)

    @field_validator("focus_audio")
    @classmethod
    def _focus_audio_must_be_stripped(cls, value: str) -> str:
        """前後の空白と、パス全体を囲む引用符を除く。"""
        return _strip_focus_audio(value)

    @field_validator("separator")
    @classmethod
    def _separator_must_be_short(cls, value: str) -> str:
        """HAAS_SEPARATOR_MAX_LENGTH 文字を超える区切りをつなぐ文字を断る。"""
        return _check_separator(value)

    @override
    def stop_wait_sec(self) -> float:
        """停止にかかる待ち（`/shutdown` の接続と応答のそれぞれ）の秒数を返却する。"""
        return self.timeouts.connect_sec * 2

    @override
    def list_file_errors(self, previous: EngineSettingsBase) -> list[tuple[str, str]]:
        """変えた登録音声のファイルを読み込み、使用できなければ項目の名前と理由を返却する。"""
        # 登録音声が無いか、保存の前と同じ: ファイルを読み込まない
        unchanged = isinstance(previous, HaasSettings) and previous.focus_audio == self.focus_audio
        if not self.focus_audio or unchanged:
            return []
        try:
            read_focus_audio(self.focus_audio)
        except FocusAudioError as error:
            return [("focus_audio", str(error))]
        return []
