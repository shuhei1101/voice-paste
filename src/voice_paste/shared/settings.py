"""設定のモデル（pydantic）と、既定値・環境の値・checkout の上書きの 3 レイヤーの読み込みと環境の値の書き戻し、settings.toml からの移行。"""

from __future__ import annotations

import copy
import logging
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import (
    TYPE_CHECKING,
    Annotated,
    ClassVar,
    Literal,
    LiteralString,
    NamedTuple,
    Protocol,
    cast,
)

import tomlkit
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializeAsAny,
    ValidationError,
    create_model,
    field_validator,
    model_validator,
)
from pydantic_core import InitErrorDetails, PydanticCustomError
from tomlkit.exceptions import TOMLKitError

from voice_paste.shared.errors import SettingsError
from voice_paste.shared.os_kind import CURRENT_OS, OsKind
from voice_paste.shared.timeouts import get_timeout, list_short_timeouts
from voice_paste.shared.yaml_document import (
    changed_keys,
    delete_key,
    diff_from_defaults,
    merge_layers,
    read_yaml_document,
    read_yaml_mapping,
    set_key,
    write_yaml_document,
)

if TYPE_CHECKING:
    from types import UnionType

    from pydantic import JsonValue
    from pydantic.config import JsonDict
    from pydantic.fields import FieldInfo

    from voice_paste.shared.constants import AppPaths

logger = logging.getLogger(__name__)

type ReloadMode = Literal["immediate", "restart"]
"""設定の項目の json_schema_extra の reload に入れる、変えた値をいつ反映するか。"""

type EdgePosition = Literal["start", "end", "both"]
"""文頭・文末から削除する文言を適用する位置（start は文頭、end は文末、both は両方）。"""

RELOAD_IMMEDIATE: ReloadMode = "immediate"
"""設定画面で保存すると、動いている常駐アプリに効く項目のマーカー。"""

RELOAD_RESTART: ReloadMode = "restart"
"""再起動してから効く項目のマーカー。"""

OUTPUTS_FIELD_NAME: str = "outputs"
"""出力先の一覧を持つ Settings の項目名。"""

PRESETS_FIELD_NAME: str = "presets"
"""カスタムプリセットの一覧を持つ Settings の項目名。"""

DISCRIMINATED_LIST_FIELD_NAMES: tuple[str, ...] = (OUTPUTS_FIELD_NAME, PRESETS_FIELD_NAME)
"""判別共用体の一覧を持つ Settings の項目名。失敗の場所に添字の次の判別子の値が入る。"""

OUTPUT_DISCRIMINATOR_INDEX: int = 2
"""判別共用体の一覧の失敗の場所（項目名・添字・判別子の値・…）で、判別子の値が入る位置。"""

HOTKEY_OVERLAP_ERROR_TYPE: LiteralString = "hotkey_overlap"
"""ホットキーが重なるときの ValidationError の種類。理由の文に先のキーを `other` として持つ。"""

GLOSSARY_NAME_OVERLAP_ERROR_TYPE: LiteralString = "glossary_name_overlap"
"""用語集の名前が重なるときの ValidationError の種類。理由の文に重なった名前を `name` として持つ。"""

GLOSSARIES_FIELD_NAME: str = "glossaries"
"""用語集の一覧を持つ Settings の項目名。"""

GLOSSARY_PRESET_NAME_OVERLAP_ERROR_TYPE: LiteralString = "glossary_preset_name_overlap"
"""用語集のプリセットの名前が重なるときの ValidationError の種類。理由の文に重なった名前を `name` として持つ。"""

GLOSSARY_PRESETS_FIELD_NAME: str = "glossary_presets"
"""用語集のプリセットの一覧を持つ Settings の項目名。"""

DEFAULT_GLOSSARY_PRESET_NAME: str = "既定"
"""`glossary_presets` のキーが無い・空の設定で、resolve_glossary_presets が作る 1 つだけのプリセットの名前。"""

GLOSSARY_PRESET_HOTKEYS_FIELD_NAME: str = "glossary_preset_hotkeys"
"""用語集のプリセットを切り替えるショートカットの一覧を持つ Settings の項目名。"""

GLOSSARY_PRESET_MISSING_ERROR_TYPE: LiteralString = "glossary_preset_missing"
"""ショートカットの行が用語集のプリセットの一覧に無い名前を指すときの ValidationError の種類。理由の文に名前を `name` として持つ。"""

HINT_PRESETS_FIELD_NAME: str = "hint_presets"
"""表記のヒントのプリセットの一覧を持つ Settings の項目名。"""

HINT_MAX_BYTES: int = 222
"""有効なプリセットの語をつないだ手がかりの UTF-8 のバイト数の上限。

faster-whisper が hotwords を先頭の 223 トークンに切ることから、頭に追加する空白の 1 バイトを引いた値。
Whisper のトークンは 1 バイト以上を表すため、バイト数で数えれば上限を守れる。
"""

HINT_SEPARATOR: str = "、"
"""手がかりの語の間に入れる区切り。"""

HINT_WORD_FORBIDDEN_CHARS: tuple[str, ...] = (HINT_SEPARATOR, "。", "\n", "\r")
"""語に含められない文字（区切り・句点・改行）。"""

HINT_TOO_LONG_ERROR_TYPE: LiteralString = "hint_too_long"
"""有効な手がかりが上限を超えるときの ValidationError の種類。今のバイト数を `length` として持つ。"""

HINT_WORD_EMPTY_ERROR_TYPE: LiteralString = "hint_word_empty"
"""手がかりの語が空のときの ValidationError の種類。"""

HINT_WORD_SEPARATOR_ERROR_TYPE: LiteralString = "hint_word_separator"
"""手がかりの語が読点・句点・改行を含むときの ValidationError の種類。"""

HINT_READING_NOT_KANA_ERROR_TYPE: LiteralString = "hint_reading_not_kana"
"""読みにひらがな・カタカナ・長音符以外の文字が入っているときの、失敗の種類。"""

HINT_READINGS_LENGTH_ERROR_TYPE: LiteralString = "hint_readings_length"
"""読みの数が語の数と合わないときの、失敗の種類。"""

HINT_READING_CONFLICT_ERROR_TYPE: LiteralString = "hint_reading_conflict"
"""同じプリセットの同じ語に違う読みがあるときの、失敗の種類。"""

HINT_READING_PATTERN: re.Pattern[str] = re.compile(r"[ぁ-ゖゝゞァ-ヺーヽヾ]*")
"""読みに使えるひらがな・カタカナ・長音符の並び。"""

ENGINE_PORT_OVERLAP_ERROR_TYPE: LiteralString = "engine_port_overlap"
"""エンジンの待ち受けのポートが API のポートと同じときの、失敗の種類。"""

HINT_PRESET_NAME_OVERLAP_ERROR_TYPE: LiteralString = "hint_preset_name_overlap"
"""表記のヒントのプリセットの名前が重なるときの ValidationError の種類。理由の文に重なった名前を `name` として持つ。"""

ORIGIN_PATTERN: re.Pattern[str] = re.compile(r"https?://[^/\s?#]+")
"""許す Origin の形式（`scheme://host[:port]`。末尾の `/` とパスは持たない）。"""

WEB_ORIGIN_FORM_ERROR_TYPE: LiteralString = "web_origin_form"
"""許す Origin に形式の違う行があるときの PydanticCustomError の種類。設定画面がエラーの文に変える。"""

EDGE_PHRASES_FIELD_NAME: str = "edge_phrases"
"""文頭・文末から削除する文言の一覧の設定のキー。"""

EDGE_PHRASE_WILDCARD_ONLY_ERROR_TYPE: LiteralString = "edge_phrase_wildcard_only"
"""文言が `*` だけのときの ValidationError の種類。設定画面がエラーの文に変える。"""

EDGE_PHRASE_WILDCARD: str = "*"
"""文頭・文末から削除する文言で、0 文字以上の任意の文字列を表す文字。"""

START_HOTKEY_KEY: str = "hotkeys.start"
"""録音の開始のホットキーのキー。貼り付けて送信と同じキーにしてよい（重なりにしない）。"""

PASTE_AND_SEND_ID: str = "paste_and_send"
"""録音の開始のホットキーと同じキーにしてよい出力先の ID。"""

URL_PATTERN: str = r"^https?://"
"""プリセットの URL の形式（http か https で始まる）。"""

ENDPOINT_TIMEOUT_MIN_SEC: float = 0.5
"""エンドポイントへ送信するときのタイムアウトの下限（秒）。"""

ENDPOINT_TIMEOUT_MAX_SEC: float = 600
"""エンドポイントへ送信するときのタイムアウトの上限（秒）。"""

NESTED_TIMEOUT_TOO_SHORT_ERROR_TYPE: LiteralString = "nested_timeout_too_short"
"""外側の待ちが内側の待ちより短いときの ValidationError の種類。理由の文に内側の待ちの秒数を `inner` として持つ。"""

AI_CHAT_ID: str = "ai_chat"
"""前のバージョンの AI チャットの出力先の ID。読み込むときにカスタムプリセットへ読み替える。"""

DEFAULT_AI_CHAT_TARGETS: tuple[dict[str, str], ...] = (
    {"name": "ChatGPT", "url": "https://chatgpt.com", "hotkey": "<ctrl>+<alt>+1"},
    {"name": "Google AI", "url": "https://gemini.google.com/app", "hotkey": "<ctrl>+<alt>+2"},
    {"name": "Claude", "url": "https://claude.ai/new", "hotkey": "<ctrl>+<alt>+3"},
)
"""前のバージョンの AI チャットの既定の送信先（targets が無いときの読み替えの元）。"""

DEFAULTS_OS_OVERRIDES_KEY: str = "os_overrides"
"""config/defaults.yaml の中で、OS ごとの既定値の上書きを持つ一番上のキー。中は OsKind の値 → 設定と同じ構造の上書き。"""

PRESET_OPTIONS_FIELD_NAME: str = "preset_options"
"""プリセットの種類ごとのオプションを持つ Settings の項目名。"""

type _Location = tuple[int | str, ...]


def _field(
    description: str,
    *,
    reload: ReloadMode,
    gt: float | None = None,
    ge: float | None = None,
    le: float | None = None,
    min_length: int | None = None,
    pattern: str | None = None,
) -> FieldInfo:
    """説明・再起動が要るかのマーカー・範囲を持つ設定の項目を作る（既定値は宣言の代入か config/defaults.yaml が持つ）。"""
    info: FieldInfo = Field(
        description=description,
        json_schema_extra={"reload": reload},
        gt=gt,
        ge=ge,
        le=le,
        min_length=min_length,
        pattern=pattern,
    )
    return info


def timeout_field(description: str) -> FieldInfo:
    """0 より大きい秒数で、再起動してから効くタイムアウトの項目を作る。"""
    return _field(f"{description}（0 より大きい秒数）", reload=RELOAD_RESTART, gt=0)


def _group(description: str) -> FieldInfo:
    """入れ子の設定のまとまりの項目を作る（既定値は持たない）。"""
    info: FieldInfo = Field(description=description)
    return info


class _SettingsModel(BaseModel):
    """知らないキー（書き間違い）を断る設定のモデルの共通の親。"""

    model_config = ConfigDict(extra="forbid")


# === 文字起こし ===


class EngineSettingsBase(_SettingsModel):
    """エンジンの設定のモデルが継ぐ基底。知らないキーを断り、待ち受けのポートを持つ項目の名前を示す。"""

    port_field: ClassVar[str | None] = None
    """待ち受けのポートを持つ項目の名前。Settings の確認が `api.port` との重なりを断る。ポートを持たないエンジンは None。"""

    model_field: ClassVar[str] = "model"
    """モデルの名前を持つ項目の名前。文字起こしの describe_engine がこの項目の値をエンジンの情報の model にする。"""

    def list_file_errors(self, previous: EngineSettingsBase) -> list[tuple[str, str]]:
        """保存の前の設定から変えた項目が指すファイルを確認し、使用できない（項目の名前, 画面に出す文）を返却する。

        基底はファイルを指す項目を持たないため、空の配列を返却する。
        """
        return []

    def stop_wait_sec(self) -> float:
        """エンジンを止める関数が戻るまでの、待ちの最大の秒数を返却する。

        基底は止めるものを持たないため 0。待つエンジンの設定が、自分のタイムアウトから計算して上書きする。
        """
        return 0.0


class TranscriptionSettings(_SettingsModel):
    """使用するエンジン。エンジンごとの設定は build_settings_model がエンジンの名前の項目として追加する。"""

    engine: str = Field(
        default="local_whisper",
        description="使用する文字起こしのエンジン",
        json_schema_extra={"reload": RELOAD_RESTART},
    )


# === 録音・ホットキー・キーボード ===


class RecordingTimeouts(_SettingsModel):
    """録音の終わりを待つ上限（秒）。"""

    fade_stop_sec: Annotated[
        float, timeout_field("進行中の音量のフェードを打ち切った後に、終わりを待つ上限")
    ]
    display_release_sec: Annotated[
        float,
        timeout_field(
            "画面の消灯の抑止の子プロセスを終わらせた後と、強制終了の後の、それぞれの終わりを待つ上限"
        ),
    ]
    segment_stop_sec: Annotated[
        float, timeout_field("連続録音を停止した後に、区切りのスレッドの終わりを待つ上限")
    ]


class RecordingSettings(_SettingsModel):
    """録音中のシステム音量・画面の消灯の抑止と、画面を出さない設定。"""

    keep_display_on: Annotated[
        bool,
        _field(
            "録音中に画面を暗くしない。録音の間、画面の消灯とアイドルによるスリープを抑止するか",
            reload=RELOAD_IMMEDIATE,
        ),
    ]
    lower_volume: Annotated[bool, _field("録音中にシステム音量を下げるか", reload=RELOAD_IMMEDIATE)]
    volume_percent: Annotated[
        float,
        _field(
            "録音中の音量の、録音前の音量に対する割合（0〜100）",
            reload=RELOAD_IMMEDIATE,
            ge=0,
            le=100,
        ),
    ]
    fade_sec: Annotated[
        float, _field("音量を下げる・戻すときにかける秒数", reload=RELOAD_IMMEDIATE, ge=0)
    ]
    cancel_grace_sec: Annotated[
        float,
        _field(
            "取り消しの猶予の秒数。録音を始めてからこの秒数の間に取り消すと、録音の画面をすぐ閉じ、録音はこの秒数が経ってから捨てる（0 は猶予を持たない）",
            reload=RELOAD_IMMEDIATE,
            ge=0,
        ),
    ]
    hide_window: Annotated[
        bool,
        _field(
            "録音の画面も文字起こし中の表示も表示せず、トレイとホットキーだけで操作するか",
            reload=RELOAD_IMMEDIATE,
        ),
    ]
    timeouts: Annotated[RecordingTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]


class HotkeyTimeouts(_SettingsModel):
    """ホットキーの受付の終わりを待つ上限（秒）。"""

    stop_sec: Annotated[
        float, timeout_field("ホットキーの受付を停止した後に、スレッドの終わりを待つ上限")
    ]
    gsettings_sec: Annotated[float, timeout_field("gsettings のコマンド 1 回の終わりを待つ上限")]


class HotkeySettings(_SettingsModel):
    """録音の開始・一時停止・取り消しのホットキー（pynput の GlobalHotKeys の書式）。"""

    start: Annotated[str, _field("録音開始", reload=RELOAD_IMMEDIATE)]
    pause: Annotated[str, _field("録音の一時停止・再開", reload=RELOAD_IMMEDIATE)]
    cancel: Annotated[str, _field("録音の取り消し", reload=RELOAD_IMMEDIATE)]
    timeouts: Annotated[HotkeyTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]


class KeyboardTimeouts(_SettingsModel):
    """キーの送信の前の確認を待つ上限（秒）。"""

    focused_window_sec: Annotated[
        float, timeout_field("貼り付け先のウィンドウを確認するコマンドの終わりを待つ上限")
    ]


class KeyboardSettings(_SettingsModel):
    """貼り付け先へ送信する貼り付けのキー。"""

    paste_key: Annotated[
        str, _field("貼り付けのキーの組み合わせ（pynput の書式）", reload=RELOAD_IMMEDIATE)
    ]
    timeouts: Annotated[KeyboardTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]


# === 出力先 ===


class OutputSettingsBase(_SettingsModel):
    """出力先ごとの設定のモデルが継ぐ、どの出力先も持つ ID・オン・オフ・確定のホットキー。"""

    id: Annotated[str, _field("出力先の ID（設定の outputs[] の判別子）", reload=RELOAD_IMMEDIATE)]
    enabled: Annotated[bool, _field("オンか", reload=RELOAD_IMMEDIATE)] = True
    hotkey: Annotated[str, _field("この出力先で確定するホットキー", reload=RELOAD_IMMEDIATE)]


# === カスタムプリセット ===


class PresetBase(_SettingsModel):
    """プリセットの種類ごとの設定のモデルが継ぐ、どの種類も持つ種類・名前・URL・確定のホットキー・有効か。

    録音セッションが確定したときのコピーとして持つため、変えられないようにする。
    """

    model_config = ConfigDict(frozen=True)

    kind: Annotated[
        str, _field("プリセットの種類（設定の presets[] の判別子）", reload=RELOAD_IMMEDIATE)
    ]
    title: Annotated[
        str,
        _field("録音の画面のボタンに出す名前（1 文字以上）", reload=RELOAD_IMMEDIATE, min_length=1),
    ]
    url: Annotated[
        str,
        _field(
            "種類ごとの宛先の URL（http か https）", reload=RELOAD_IMMEDIATE, pattern=URL_PATTERN
        ),
    ]
    hotkey: Annotated[
        str, _field("このプリセットで確定するホットキー。空なら登録しない", reload=RELOAD_IMMEDIATE)
    ] = ""
    enabled: Annotated[
        bool, _field("録音の画面にボタンを出し、ホットキーを登録するか", reload=RELOAD_IMMEDIATE)
    ] = True


# === 履歴・ログ・画面・API ===


class HistorySettings(_SettingsModel):
    """履歴を残すかと保持期間。"""

    enabled: Annotated[bool, _field("録音と起こした文字を履歴に残すか", reload=RELOAD_RESTART)]
    retention_days: Annotated[int, _field("保持する日数（1 以上）", reload=RELOAD_RESTART, ge=1)]


class LoggingSettings(_SettingsModel):
    """ログのレベルと保持期間。"""

    level: Annotated[
        Literal["DEBUG", "INFO", "WARNING", "ERROR"], _field("ログのレベル", reload=RELOAD_RESTART)
    ]
    retention_days: Annotated[
        int, _field("日付ごとのログを保持する日数（1 以上）", reload=RELOAD_RESTART, ge=1)
    ]


THEME_LABELS: dict[str, str] = {
    "system": "Windows の設定に従う",
    "light": "ライト",
    "dark": "ダーク",
}
"""画面の明暗の値 → 設定画面のラジオボタンの名前。"""


class UiSettings(_SettingsModel):
    """画面の明暗と、録音の画面・文字起こし中の表示の出し方。"""

    theme: Literal["system", "light", "dark"] = Field(
        description="画面の明暗。system は Windows の明暗に従う",
        json_schema_extra={"reload": RELOAD_IMMEDIATE, "choice_labels": {**THEME_LABELS}},
    )
    topmost: Annotated[bool, _field("常に最前面に表示するか", reload=RELOAD_IMMEDIATE)]
    position: Annotated[
        Literal["center", "top-left", "top-right", "bottom-left", "bottom-right"],
        _field("表示する位置", reload=RELOAD_IMMEDIATE),
    ]
    follow_cursor: Annotated[
        bool, _field("マウスカーソルのあるモニターに表示するか", reload=RELOAD_IMMEDIATE)
    ]
    wave_gain: Annotated[
        float, _field("波形の振れの大きさ（0 より大きい）", reload=RELOAD_IMMEDIATE, gt=0)
    ]
    show_hotkeys: Annotated[
        bool, _field("録音の画面のボタンにホットキーを表示するか", reload=RELOAD_IMMEDIATE)
    ]
    transcribing_show_hotkeys: Annotated[
        bool, _field("文字起こし中の表示のボタンにホットキーを表示するか", reload=RELOAD_IMMEDIATE)
    ]


class ContinuousSettings(_SettingsModel):
    """API で始めた連続録音の、区切りの無音の長さと録音セッションの上限時間。"""

    min_silence_sec: Annotated[
        float,
        _field(
            "連続録音を区切る無音の長さ（0.5〜10 秒）。話し声の後にこの秒数以上無音が続いたところで区間を区切る",
            reload=RELOAD_RESTART,
            ge=0.5,
            le=10,
        ),
    ]
    session_limit_sec: Annotated[
        int,
        _field(
            "連続録音の録音セッションの上限時間（60〜86400 秒）。完了が来ないまま開始からこの秒数が経ったところで打ち切る",
            reload=RELOAD_RESTART,
            ge=60,
            le=86400,
        ),
    ]


class DiarizationTimeouts(_SettingsModel):
    """話者分離ワーカーを待つ上限（秒）。"""

    ready_sec: Annotated[
        float, timeout_field("話者分離ワーカーが準備を終えるまで待つ上限。モデルの取得を含む")
    ]
    result_sec: Annotated[
        float, timeout_field("話者分離ワーカーへ音声を送信してから、結果を受け取るまで待つ上限")
    ]
    stop_sec: Annotated[
        float, timeout_field("標準入力を閉じた後と terminate の後の、それぞれの終わりを待つ上限")
    ]


class DiarizationSettings(_SettingsModel):
    """話者分離ワーカーを止める使用されない時間。"""

    idle_stop_minutes: Annotated[
        int,
        _field(
            "最後の話者分離を終えてからこの分数がたったら、話者分離ワーカーを止める（1〜1440 分）",
            reload=RELOAD_RESTART,
            ge=1,
            le=1440,
        ),
    ]
    timeouts: Annotated[DiarizationTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]


class LineBreaksSettings(_SettingsModel):
    """改行を指定した依頼で改行する無音の長さ。"""

    min_silence_sec: Annotated[
        float,
        _field(
            "改行を指定した依頼で、この秒数以上の無音の位置で改行する（0.3〜10 秒）",
            reload=RELOAD_RESTART,
            ge=0.3,
            le=10,
        ),
    ]


class ApiTimeouts(_SettingsModel):
    """API サーバーの開始・停止と、返送の応答を待つ上限（秒）。"""

    start_sec: Annotated[float, timeout_field("API サーバーが待ち受けを始めるまで待つ上限")]
    stop_grace_sec: Annotated[
        int,
        _field(
            "API サーバーを停止するときに、処理中の要求と開いたままの接続の終わりを待つ秒数（1 以上）",
            reload=RELOAD_RESTART,
            ge=1,
        ),
    ]
    stop_sec: Annotated[
        float, timeout_field("API サーバーのスレッドの終わりを待つ上限。停止の猶予以上にする")
    ]
    callback_sec: Annotated[float, timeout_field("コールバック先への 1 回の返送の応答を待つ上限")]


class WebTimeouts(_SettingsModel):
    """外の端末の画面が応答を待つ上限（秒）。"""

    request_sec: Annotated[float, timeout_field("情報を取得する要求の応答を待つ上限")]
    upload_sec: Annotated[
        float, timeout_field("音声の送信を始めてから、受け付けの応答を受け取るまで待つ上限")
    ]


class ApiWebSettings(_SettingsModel):
    """外の端末の画面へ引き渡す設定。"""

    timeouts: Annotated[WebTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]


class ApiSettings(_SettingsModel):
    """API の待ち受けのポートと、返送を許すホスト、連続録音の設定。"""

    port: Annotated[
        int,
        _field(
            "127.0.0.1 で待ち受けるポート（1024〜65535）", reload=RELOAD_RESTART, ge=1024, le=65535
        ),
    ]
    allowed_callback_hosts: list[str] = Field(
        description="loopback のほかに返送を許すホスト",
        json_schema_extra={"reload": RELOAD_RESTART},
    )
    continuous: Annotated[ContinuousSettings, _group("連続録音の区切りと上限時間")]
    timeouts: Annotated[ApiTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]
    web: Annotated[ApiWebSettings, _group("外の端末の画面へ引き渡す設定")]
    allowed_web_origins: list[str] = Field(
        description=(
            "外の端末に許す Origin。`/web/` の下へ要求を送ってよいブラウザのオリジン"
            "（`https://{ゲートウェイの公開のサブドメイン}` の形。1 行に 1 つ）"
        ),
        json_schema_extra={"reload": RELOAD_RESTART},
    )

    @field_validator("allowed_web_origins")
    @classmethod
    def _origins_must_be_origin_form(cls, origins: list[str]) -> list[str]:
        """許す Origin が `scheme://host[:port]` の形式（末尾の `/` とパスが無い）であることを確かめる。"""
        invalid = [origin for origin in origins if not ORIGIN_PATTERN.fullmatch(origin)]
        # 形式の合わない Origin があれば断る
        if invalid:
            raise PydanticCustomError(
                WEB_ORIGIN_FORM_ERROR_TYPE,
                "`scheme://host[:port]` の形式で、末尾の `/` とパスを付けない（{origins}）",
                {"origins": ", ".join(invalid), "invalid": tuple(invalid)},
            )
        return origins


class GlossarySettings(_SettingsModel):
    """用語集 1 つの名前と CSV の場所。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(
        min_length=1,
        description="用語集の名前（設定画面の一覧に出す。前後の空白を除いて 1 文字以上。ほかの用語集と重ならない）",
    )
    path: Path = Field(
        description="その用語集の CSV の場所（settings.yaml のフォルダからの相対パスか絶対パス）"
    )


class GlossaryPresetHotkeySettings(_SettingsModel):
    """用語集のプリセットを切り替えるショートカット 1 つのキーと、切り替える用語集のプリセットの名前。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    hotkey: str = Field(
        description="押すと用語集のプリセットを切り替えるキー（pynput の書式。空は Settings の確認が断る）",
    )
    preset: str = Field(
        description="切り替える用語集のプリセットの名前（`glossary_presets[].name`）",
    )


class GlossaryPresetSettings(_SettingsModel):
    """用語集のプリセット 1 つの名前と、補正に使う用語集の名前の並び。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(
        description="設定画面の用語集のプリセットの一覧と `POST /sessions` の `glossary_preset` で指す名前（前後の空白を除いて 1 文字以上。ほかのプリセットと重ならない。空は Settings の確かめが、重なりと同じ回で断る）",
    )
    glossaries: list[str] = Field(
        default_factory=list,
        description="補正に使う用語集の名前（`glossaries[].name`）の並び。補正はこの順に当てる。同じ名前を 2 回並べない。一覧に無い名前は検証では断らず、補正が外す",
    )

    @field_validator("glossaries")
    @classmethod
    def _reject_duplicated_glossaries(cls, names: list[str]) -> list[str]:
        """同じ用語集の名前を 2 回並べたプリセットを断る。"""
        duplicated = sorted({name for name in names if names.count(name) > 1})
        # 重なる名前があれば断る
        if duplicated:
            msg = f"同じ用語集を 2 回並べられない（{', '.join(duplicated)}）"
            raise ValueError(msg)
        return names


def _check_hint_word(word: str) -> str:
    """手がかりの語が空でなく、読点・句点・改行を含まないことを確かめる（前後の空白は除かれている）。"""
    # 空の語は断る
    if not word:
        raise PydanticCustomError(HINT_WORD_EMPTY_ERROR_TYPE, "語が空")
    # 区切りになる文字を含む語は断る
    if any(char in word for char in HINT_WORD_FORBIDDEN_CHARS):
        raise PydanticCustomError(
            HINT_WORD_SEPARATOR_ERROR_TYPE, "語に読点・句点・改行を含められない"
        )
    return word


type HintWord = Annotated[str, AfterValidator(_check_hint_word)]
"""手がかりの語 1 つ。前後の空白を除いたうえで _check_hint_word で確かめる。"""


def _check_hint_reading(reading: str) -> str:
    """読み 1 つの前後の空白を除き、空か、ひらがな・カタカナ・長音符だけであることを確かめる。"""
    stripped = reading.strip()
    # かな以外の文字を含む読みは断る
    if HINT_READING_PATTERN.fullmatch(stripped) is None:
        raise PydanticCustomError(HINT_READING_NOT_KANA_ERROR_TYPE, "読みにかな以外の文字がある")
    return stripped


type HintReading = Annotated[str, AfterValidator(_check_hint_reading)]
"""語の読み 1 つ。空文字は読みが無い語。_check_hint_reading で確かめる。"""


class HintPresetSettings(_SettingsModel):
    """表記のヒントのプリセット 1 つの名前・語の並び・有効か。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(
        min_length=1,
        description="設定画面の一覧に出す名前（前後の空白を除いて 1 文字以上。ほかのプリセットと重ならない）",
    )
    words: list[HintWord] = Field(
        default_factory=list,
        description="文字起こしに渡す語の並び（各語の前後の空白を除く。空の語・読点・句点・改行を含む語は断る。無効のプリセットの語も確かめる）",
    )
    enabled: bool = Field(default=True, description="このプリセットの語を文字起こしに渡すか")
    readings: list[HintReading] = Field(
        default_factory=list,
        description="words と同じ並びの読み（各読みの前後の空白を除く）。空の一覧か words と同じ長さ。空文字は読みが無い語",
    )

    @model_validator(mode="after")
    def _readings_must_match_words(self) -> HintPresetSettings:
        """読みの数が語の数と合い、同じ語に違う読みが無いことを確かめる。"""
        # 読みの数が語の数と違えば、読みの場所で断る
        if self.readings and len(self.readings) != len(self.words):
            raise ValidationError.from_exception_data(
                type(self).__name__,
                [
                    {
                        "type": PydanticCustomError(
                            HINT_READINGS_LENGTH_ERROR_TYPE, "読みの数が語の数と合わない"
                        ),
                        "loc": ("readings",),
                        "input": self.readings,
                    }
                ],
            )
        # 同じ語に違う読みがあれば、後ろの語の読みの場所で断る（空の読みは比べない）
        first_readings: dict[str, str] = {}
        line_errors: list[InitErrorDetails] = []
        for index, (word, reading) in enumerate(zip(self.words, self.readings, strict=False)):
            if not reading:
                continue
            first = first_readings.setdefault(word, reading)
            if first != reading:
                line_errors.append(
                    {
                        "type": PydanticCustomError(
                            HINT_READING_CONFLICT_ERROR_TYPE, "同じ語に違う読みがある"
                        ),
                        "loc": ("readings", index),
                        "input": reading,
                    }
                )
        if line_errors:
            raise ValidationError.from_exception_data(type(self).__name__, line_errors)
        return self


class HintVocabularyWord(NamedTuple):
    """Haas へ渡す語 1 つの表記と読み。"""

    written: str
    reading: str | None


class HintWordSource(Protocol):
    """join_hint_words が読む、有効かと語の並びだけを持つ型。確かめを通らない入力の途中の値も満たす。"""

    @property
    def enabled(self) -> bool:
        """語をつなぐか。"""
        ...

    @property
    def words(self) -> Sequence[str]:
        """語の並び。"""
        ...


class EdgePhraseSettings(_SettingsModel):
    """文頭・文末から削除する文言 1 行の文言と当てる位置。"""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(
        description="削除する文言（前後の空白を除く。`*` は 0 文字以上の任意の文字列。`*` だけは断る。空の行は Settings が一覧から除く）"
    )
    position: EdgePosition = Field(
        default="end", description="文言を当てる位置（start は文頭、end は文末、both は両方）"
    )

    @field_validator("text")
    @classmethod
    def _reject_wildcard_only(cls, text: str) -> str:
        """`*` だけの文言（行を丸ごと削除する）を断る。空の文言はここでは断らない。"""
        # `*` だけで書かれた文言は、文頭・文末の行を丸ごと削除するため断る
        if text and not text.strip(EDGE_PHRASE_WILDCARD):
            raise PydanticCustomError(
                EDGE_PHRASE_WILDCARD_ONLY_ERROR_TYPE, "文言が * だけで、行を丸ごと削除してしまう"
            )
        return text


class ServiceTimeouts(_SettingsModel):
    """常駐サービスの起動と終了で待つ上限（秒）。"""

    previous_exit_sec: Annotated[
        float,
        timeout_field(
            "起動したときに、前の常駐サービスの終わりを待つ上限。終了処理の待ちの最も長い 1 件以上にする"
        ),
    ]
    startup_cancel_sec: Annotated[
        float, timeout_field("起動の途中で終わるときに、配線のスレッドの終わりを待つ上限")
    ]
    timer_stop_sec: Annotated[float, timeout_field("実行中の定期の処理の終わりを待つ上限")]
    quit_listener_stop_sec: Annotated[
        float, timeout_field("終了の依頼を受け付けるスレッドの終わりを待つ上限")
    ]
    quit_request_read_sec: Annotated[
        float, timeout_field("終了の依頼の接続を受けてから、内容が届くまで待つ上限")
    ]


class ServiceSettings(_SettingsModel):
    """常駐サービスの起動と終了の設定。"""

    timeouts: Annotated[ServiceTimeouts, _group("タイムアウト（設定画面には欄を出さない）")]


class Settings(_SettingsModel):
    """3 レイヤーを重ねた設定の全体。項目ごとに範囲・説明・再起動が要るかのマーカーを持つ。"""

    transcription: Annotated[TranscriptionSettings, _group("使うエンジンと、エンジンごとの設定")]
    recording: Annotated[
        RecordingSettings, _group("録音中の音量・画面の消灯の抑止・画面を出さない設定")
    ]
    hotkeys: Annotated[HotkeySettings, _group("録音の開始・一時停止・取り消しのホットキー")]
    keyboard: Annotated[KeyboardSettings, _group("貼り付けのキー")]
    outputs: list[SerializeAsAny[OutputSettingsBase]] = Field(
        description="出力先ごとのオン・オフ・確定のホットキー・出力先ごとの設定。ID は重ならない",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    history: Annotated[HistorySettings, _group("履歴を残すか・保持期間")]
    logging: Annotated[LoggingSettings, _group("ログのレベル・保持期間")]
    ui: Annotated[UiSettings, _group("録音の画面の出し方")]
    glossary_path: Annotated[
        Path | None,
        _field(
            "今までの用語集の CSV。glossaries が空のときだけ使う。None は設定ファイルと同じフォルダの yogo.csv",
            reload=RELOAD_IMMEDIATE,
        ),
    ]
    glossaries: list[GlossarySettings] = Field(
        description="用語集の一覧。並びが設定画面の一覧の並びになる。空のときは glossary_path の CSV を 1 つ目の用語集として扱う",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    active_glossary: Annotated[
        str | None,
        _field(
            "補正に使う用語集の名前。glossary_presets が空のときだけ、「既定」のプリセットの用語集を決めるのに読む（非推奨。設定画面で保存すると削除する）",
            reload=RELOAD_IMMEDIATE,
        ),
    ]
    glossary_presets: list[GlossaryPresetSettings] = Field(
        description="用語集のプリセットの一覧。並びが設定画面の一覧の並びになる。空なら「既定」の 1 件として読む",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    active_glossary_preset: Annotated[
        str | None,
        _field(
            "補正に使う用語集のプリセットの名前。None か一覧に無い名前のときは 1 件目のプリセットを使う",
            reload=RELOAD_IMMEDIATE,
        ),
    ]
    glossary_preset_hotkeys: list[GlossaryPresetHotkeySettings] = Field(
        default_factory=list,
        description="用語集のプリセットを切り替えるショートカットの一覧。並びが設定画面の一覧の並びになる",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    hint_presets: list[HintPresetSettings] = Field(
        description="表記のヒント（文字起こしの手がかり）のプリセットの一覧。並びが設定画面の一覧と語をつなぐ順になる。有効な語をつないだ長さが HINT_MAX_BYTES を超える設定は断る",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    edge_phrases: list[EdgePhraseSettings] = Field(
        description="起こした文字の文頭・文末から削除する文言の一覧。並びが当てる順と設定画面の一覧の並びになる。空の一覧なら何も削除しない。文言が空の行は一覧から除く",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    api: Annotated[ApiSettings, _group("待ち受けのポート・返送を許すホスト")]
    diarization: Annotated[DiarizationSettings, _group("話者分離ワーカーを止める使用されない時間")]
    line_breaks: Annotated[LineBreaksSettings, _group("改行する無音の長さ")]
    service: Annotated[ServiceSettings, _group("常駐サービスの起動と終了のタイムアウト")]
    presets: list[SerializeAsAny[PresetBase]] = Field(
        description="カスタムプリセットの一覧。種類ごとの並びが、設定画面のタブと録音の画面のボタンの並びになる",
        json_schema_extra={"reload": RELOAD_IMMEDIATE},
    )
    preset_options: Annotated[BaseModel, _group("プリセットの種類ごとのオプション")]

    output_models: ClassVar[Mapping[str, type[OutputSettingsBase]]] = {}
    """出力先の ID → 設定のモデル。build_settings_model が組み立てたモデルに入る。"""

    preset_models: ClassVar[Mapping[str, type[PresetBase]]] = {}
    """プリセットの種類 → 設定のモデル。build_settings_model が組み立てたモデルに入る。"""

    def list_engine_settings(self) -> list[EngineSettingsBase]:
        """登録したエンジンの設定を、登録の順に返却する。"""
        return [engine for _name, engine in _engine_settings(self.transcription)]

    @field_validator(EDGE_PHRASES_FIELD_NAME)
    @classmethod
    def _drop_blank_edge_phrases(
        cls, phrases: list[EdgePhraseSettings]
    ) -> list[EdgePhraseSettings]:
        """文言が空の行を一覧から除く（各行の確かめを通った後のため、失敗の場所の番号は除く前の並びのまま）。"""
        return [phrase for phrase in phrases if phrase.text]

    @field_validator(OUTPUTS_FIELD_NAME)
    @classmethod
    def _output_ids_must_be_unique(
        cls, outputs: list[OutputSettingsBase]
    ) -> list[OutputSettingsBase]:
        """出力先の ID が一覧の中で重ならないことを確かめる。"""
        ids = [output.id for output in outputs]
        duplicated = sorted({output_id for output_id in ids if ids.count(output_id) > 1})
        # 重なる ID があれば断る
        if duplicated:
            msg = f"出力先の ID が重なる（{', '.join(duplicated)}）"
            raise ValueError(msg)
        return outputs

    @model_validator(mode="after")
    def _outer_timeouts_must_cover_inner(self) -> Settings:
        """外側の待ちが内側の待ちより短くないことを確かめる（外側が先に時間切れになると、内側の上限が効かない）。"""
        line_errors: list[InitErrorDetails] = [
            {
                "type": PydanticCustomError(
                    NESTED_TIMEOUT_TOO_SHORT_ERROR_TYPE,
                    "内側の待ち（{inner} 秒）以上にしてください",
                    {"inner": f"{inner_sec:g}"},
                ),
                "loc": tuple(key.split(".")),
                "input": get_timeout(self, key).sec,
            }
            for key, inner_sec in list_short_timeouts(self)
        ]
        if line_errors:
            raise ValidationError.from_exception_data(type(self).__name__, line_errors)
        return self

    @model_validator(mode="after")
    def _names_and_hotkeys_must_not_overlap(self) -> Settings:
        """受け付けるホットキーと用語集の名前が重ならないことを確かめる（重なったものごとに欄のエラーにし、1 回の ValidationError にまとめる）。"""
        # 重なったホットキーは、重なったキーの場所で、先のキーを理由にする
        line_errors: list[InitErrorDetails] = [
            {
                "type": PydanticCustomError(
                    HOTKEY_OVERLAP_ERROR_TYPE,
                    "{other}と同じホットキー",
                    {"other": format_error_location(first_location)},
                ),
                "loc": location,
                "input": None,
            }
            for location, first_location in _find_hotkey_overlap_locations(self)
        ]
        # 重なった用語集の名前は、後ろにある側の名前の場所で、重なった名前を添える
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError(
                        GLOSSARY_NAME_OVERLAP_ERROR_TYPE,
                        "用語集「{name}」と同じ名前",
                        {"name": name},
                    ),
                    "loc": location,
                    "input": name,
                }
                for location, name in _find_glossary_name_overlap_locations(self)
            ]
        )
        # 名前が空の用語集のプリセットは、名前の場所で断る（重なりと同じ回に、欄ごとのエラーとして出すため、欄の確かめでなくここで断る）
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError("string_too_short", "名前が空"),
                    "loc": (GLOSSARY_PRESETS_FIELD_NAME, index, "name"),
                    "input": preset.name,
                }
                for index, preset in enumerate(self.glossary_presets)
                if not preset.name
            ]
        )
        # 重なった用語集のプリセットの名前は、後ろにある側の名前の場所で、重なった名前を添える
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError(
                        GLOSSARY_PRESET_NAME_OVERLAP_ERROR_TYPE,
                        "用語集のプリセット「{name}」と同じ名前",
                        {"name": name},
                    ),
                    "loc": location,
                    "input": name,
                }
                for location, name in _find_glossary_preset_name_overlap_locations(self)
            ]
        )
        # キーが空のショートカットの行は、キーの場所で断る（重なりと同じ回に、欄ごとのエラーとして出す）
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError("string_too_short", "キーが空"),
                    "loc": (GLOSSARY_PRESET_HOTKEYS_FIELD_NAME, index, "hotkey"),
                    "input": row.hotkey,
                }
                for index, row in enumerate(self.glossary_preset_hotkeys)
                if not row.hotkey
            ]
        )
        # 用語集のプリセットの一覧に無い名前を指すショートカットの行は、プリセットの場所で断る
        preset_names = {preset.name for preset in self.glossary_presets} or {
            DEFAULT_GLOSSARY_PRESET_NAME
        }
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError(
                        GLOSSARY_PRESET_MISSING_ERROR_TYPE,
                        "用語集のプリセット「{name}」が無い",
                        {"name": row.preset},
                    ),
                    "loc": (GLOSSARY_PRESET_HOTKEYS_FIELD_NAME, index, "preset"),
                    "input": row.preset,
                }
                for index, row in enumerate(self.glossary_preset_hotkeys)
                if row.preset not in preset_names
            ]
        )
        # 重なった表記のヒントのプリセットの名前は、後ろにある側の名前の場所で、重なった名前を添える
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError(
                        HINT_PRESET_NAME_OVERLAP_ERROR_TYPE,
                        "表記のヒントのプリセット「{name}」と同じ名前",
                        {"name": name},
                    ),
                    "loc": location,
                    "input": name,
                }
                for location, name in _find_hint_preset_name_overlap_locations(self)
            ]
        )
        # エンジンの待ち受けのポートが API のポートと同じなら、そのエンジンのポートの場所で断る
        line_errors.extend(
            [
                {
                    "type": PydanticCustomError(
                        ENGINE_PORT_OVERLAP_ERROR_TYPE,
                        "API を待ち受けるポートと同じ番号です。別の番号を入れてください。",
                    ),
                    "loc": ("transcription", name, port_field),
                    "input": self.api.port,
                }
                for name, port_field in _engine_port_fields(self.transcription)
                if getattr(getattr(self.transcription, name), port_field) == self.api.port
            ]
        )
        # 有効な語をつないだ長さが上限を超えたら、一覧の場所で、今のバイト数を添える
        hint_length = len(join_hint_words(self.hint_presets).encode("utf-8"))
        if hint_length > HINT_MAX_BYTES:
            line_errors.append(
                {
                    "type": PydanticCustomError(
                        HINT_TOO_LONG_ERROR_TYPE,
                        "有効なヒントが長すぎる（{length} バイト）",
                        {"length": hint_length},
                    ),
                    "loc": (HINT_PRESETS_FIELD_NAME,),
                    "input": None,
                }
            )
        # 重なりや超過があれば断る
        if line_errors:
            raise ValidationError.from_exception_data(type(self).__name__, line_errors)
        return self


# === 設定のモデルの組み立て ===


def _engine_port_fields(transcription: TranscriptionSettings) -> list[tuple[str, str]]:
    """transcription のエンジンの項目のうち、待ち受けのポートを持つものの（エンジンの名前, ポートの項目名）を返却する。"""
    return [
        (name, engine.port_field)
        for name, engine in _engine_settings(transcription)
        if engine.port_field is not None
    ]


def list_engine_file_errors(settings: Settings, previous: Settings) -> list[tuple[str, str]]:
    """全てのエンジンの設定が指すファイルを確認し、使用できない（設定のキー, 画面に出す文）をエンジンの登録の順に返却する。"""
    before = dict(_engine_settings(previous.transcription))
    return [
        (f"transcription.{name}.{field}", message)
        for name, engine in _engine_settings(settings.transcription)
        for field, message in engine.list_file_errors(before[name])
    ]


def _engine_settings(
    transcription: TranscriptionSettings,
) -> Iterator[tuple[str, EngineSettingsBase]]:
    """transcription のエンジンの項目を、（エンジンの名前, 設定）でエンジンの登録の順に返却する。"""
    for name in type(transcription).model_fields:
        value = cast("object", getattr(transcription, name))
        if isinstance(value, EngineSettingsBase):
            yield name, value


@dataclass(frozen=True, slots=True)
class EngineChoice:
    """build_settings_model が transcription を組み立てる、エンジンの名前・画面の名前・設定のモデルの組。"""

    name: str
    """エンジンの名前（EngineSpec.name）。"""

    title: str
    """画面に出す名前（EngineSpec.title）。"""

    settings_model: type[EngineSettingsBase]
    """エンジンの設定のモデル（EngineSpec.settings_model）。"""


def _default_of(model: type[BaseModel], field_name: str) -> str:
    """モデルの項目の既定値（出力先の ID・プリセットの種類）を返却する。"""
    return model.model_fields[field_name].default


def _duplicates(values: Sequence[str]) -> list[str]:
    """2 回以上出る値を並べて返却する。"""
    return sorted({value for value in values if values.count(value) > 1})


_create_model_with_fields = cast("Callable[..., type[BaseModel]]", create_model)
"""項目名を引数名にして項目の定義（型と FieldInfo の組）を渡す create_model。

pydantic の create_model は、展開して渡す項目の定義の型を __config__ などの決まった引数の型とまとめて検査するため、この型で呼ぶ。
"""


def _union_of(models: Sequence[type[BaseModel]]) -> object:
    """モデルの型の和（型の注釈に使う値）を作る。"""
    union: object = models[0]
    for model in models[1:]:
        union = cast("type[BaseModel] | UnionType", union) | model
    return union


def _discriminated_list(
    models: Sequence[type[BaseModel]], discriminator: str
) -> type[list[BaseModel]]:
    """モデルの判別共用体の一覧の型を返却する（モデルが 1 つでも判別共用体にし、失敗の場所に添字の次の判別子の値を入れる）。"""
    union = _union_of(models)
    # 実行時に組み立てる型の式のため、型検査には要素の基底のモデルの一覧として見せる
    return cast(
        "type[list[BaseModel]]",
        list[Annotated[union, Field(discriminator=discriminator)]],
    )


def _inherited_field(
    name: str, *, default_factory: Callable[[], object] | None = None
) -> FieldInfo:
    """Settings の項目の説明・反映のマーカーを引き継いだ項目を作る。"""
    base_field = Settings.model_fields[name]
    # 既定値を作る関数があれば引き継いだ項目に持たせる
    if default_factory is None:
        info: FieldInfo = Field(
            description=base_field.description, json_schema_extra=base_field.json_schema_extra
        )
    else:
        info = cast(
            "FieldInfo",
            Field(
                description=base_field.description,
                json_schema_extra=base_field.json_schema_extra,
                default_factory=default_factory,
            ),
        )
    return info


def _build_preset_options_model(
    preset_option_models: Mapping[str, type[BaseModel]], kinds: Sequence[str]
) -> type[BaseModel]:
    """種類の名前を項目名に、オプションのモデルを型と既定値に持つ PresetOptions を作る。"""
    unknown = sorted(set(preset_option_models) - set(kinds))
    # 登録していない種類のオプションは登録の誤り
    if unknown:
        msg = f"オプションの種類がプリセットの種類に無い（{', '.join(unknown)}）"
        raise ValueError(msg)
    # create_model の項目の定義（型と FieldInfo の組）
    fields: dict[str, tuple[type[BaseModel], FieldInfo]] = {
        kind: (
            option_model,
            cast(
                "FieldInfo", Field(default_factory=option_model, description=option_model.__doc__)
            ),
        )
        for kind, option_model in preset_option_models.items()
    }
    return _create_model_with_fields("PresetOptions", __base__=_SettingsModel, **fields)


def _build_transcription_model(engines: Sequence[EngineChoice]) -> type[TranscriptionSettings]:
    """engine を登録したエンジンの名前に絞り、エンジンの名前の項目を追加した TranscriptionSettings の子を作る。"""
    names = [engine.name for engine in engines]
    reserved = sorted(set(names) & set(TranscriptionSettings.model_fields))
    if not names:
        msg = "エンジンが 1 つも無い"
        raise ValueError(msg)
    if _duplicates(names):
        msg = f"エンジンの名前が重なる（{', '.join(_duplicates(names))}）"
        raise ValueError(msg)
    if reserved:
        msg = f"エンジンの名前が TranscriptionSettings の項目と重なる（{', '.join(reserved)}）"
        raise ValueError(msg)

    base_field = TranscriptionSettings.model_fields["engine"]
    base_extra = field_extra(base_field)
    engine_field: FieldInfo = Field(
        base_field.default,
        description=base_field.description,
        json_schema_extra={
            **base_extra,
            "choice_labels": {engine.name: engine.title for engine in engines},
        },
    )
    # create_model の項目の定義（型と FieldInfo の組）
    fields: dict[str, tuple[type[BaseModel], FieldInfo]] = {
        engine.name: (
            engine.settings_model,
            cast(
                "FieldInfo",
                Field(default_factory=engine.settings_model, description=engine.title),
            ),
        )
        for engine in engines
    }
    model = _create_model_with_fields(
        "AppTranscriptionSettings",
        __base__=TranscriptionSettings,
        # 登録したエンジンの名前を値に持つ Literal を実行時に組み立てる
        engine=(Literal[tuple(names)], engine_field),
        **fields,
    )
    return cast("type[TranscriptionSettings]", model)


def build_settings_model(
    output_models: Sequence[type[OutputSettingsBase]],
    *,
    preset_models: Sequence[type[PresetBase]],
    preset_option_models: Mapping[str, type[BaseModel]],
    engines: Sequence[EngineChoice],
) -> type[Settings]:
    """登録した出力先・プリセットの種類・エンジンから、Settings の子のモデルを組み立てて返却する。"""
    # 1. 出力先の各モデルの id の既定値を集める（空か重なるなら登録の誤りなので断る）
    ids = [_default_of(model, "id") for model in output_models]
    if not ids:
        msg = "出力先の設定のモデルが 1 つも無い"
        raise ValueError(msg)
    if _duplicates(ids):
        msg = f"出力先の設定のモデルの ID が重なる（{', '.join(_duplicates(ids))}）"
        raise ValueError(msg)

    # 2. プリセットの種類の各モデルの kind の既定値を集める（空か重なるなら断る）
    kinds = [_default_of(model, "kind") for model in preset_models]
    if not kinds:
        msg = "プリセットの種類の設定のモデルが 1 つも無い"
        raise ValueError(msg)
    if _duplicates(kinds):
        msg = f"プリセットの種類が重なる（{', '.join(_duplicates(kinds))}）"
        raise ValueError(msg)

    # 3. outputs・presets を判別共用体の一覧にし、preset_options・transcription を登録したものから組み立てる
    settings_model = create_model(
        "AppSettings",
        __base__=Settings,
        outputs=(_discriminated_list(output_models, "id"), _inherited_field(OUTPUTS_FIELD_NAME)),
        presets=(
            _discriminated_list(preset_models, "kind"),
            _inherited_field(PRESETS_FIELD_NAME, default_factory=list),
        ),
        preset_options=(
            (options_model := _build_preset_options_model(preset_option_models, kinds)),
            Field(default_factory=options_model, description="プリセットの種類ごとのオプション"),
        ),
        transcription=(
            _build_transcription_model(engines),
            Field(description="使用するエンジンと、エンジンごとの設定"),
        ),
    )

    # 4. ID → モデル、種類 → モデルを入れる
    settings_model.output_models = dict(zip(ids, output_models, strict=True))
    settings_model.preset_models = dict(zip(kinds, preset_models, strict=True))
    return settings_model


# === ホットキーの重なり ===


def _accepted_hotkeys(settings: Settings) -> list[tuple[_Location, str, bool]]:
    """受け付けるホットキーを（場所, 小文字の値, 貼り付けて送信のホットキーか）で、重なりを見る順に並べる。"""
    accepted: list[tuple[_Location, str, bool]] = [
        (("hotkeys", "start"), settings.hotkeys.start.lower(), False),
        (("hotkeys", "pause"), settings.hotkeys.pause.lower(), False),
        (("hotkeys", "cancel"), settings.hotkeys.cancel.lower(), False),
    ]
    # オンの出力先のホットキー（出力先の判別子の値が場所の 3 つ目に入る）
    for index, output in enumerate(settings.outputs):
        if output.enabled:
            location = (OUTPUTS_FIELD_NAME, index, output.id, "hotkey")
            accepted.append((location, output.hotkey.lower(), output.id == PASTE_AND_SEND_ID))
    # 有効なプリセットのホットキー（種類をまたいで 1 つの並び。判別子の値が場所の 3 つ目に入る）
    for index, preset in enumerate(settings.presets):
        if preset.enabled:
            location = (PRESETS_FIELD_NAME, index, preset.kind, "hotkey")
            accepted.append((location, preset.hotkey.lower(), False))
    # 用語集のプリセットを切り替えるショートカットのキー
    for index, row in enumerate(settings.glossary_preset_hotkeys):
        location = (GLOSSARY_PRESET_HOTKEYS_FIELD_NAME, index, "hotkey")
        accepted.append((location, row.hotkey.lower(), False))
    # 空のホットキーは受け付けないので、重なりを見ない
    return [item for item in accepted if item[1]]


def _find_hotkey_overlap_locations(settings: Settings) -> list[tuple[_Location, _Location]]:
    """前に並んだものと重なるホットキーの（場所, 先に並んだ同じホットキーの場所）を返す。"""
    first_location_by_value: dict[str, _Location] = {}
    overlaps: list[tuple[_Location, _Location]] = []
    for location, value, is_paste_and_send in _accepted_hotkeys(settings):
        first_location = first_location_by_value.get(value)
        # 初めてのホットキーは控える
        if first_location is None:
            first_location_by_value[value] = location
        # 録音の開始と貼り付けて送信が同じキーなのは、録音中に押すとその出力先で確定する既定なので重なりにしない
        elif is_paste_and_send and format_error_location(first_location) == START_HOTKEY_KEY:
            continue
        else:
            overlaps.append((location, first_location))
    return overlaps


def find_hotkey_overlaps(settings: Settings) -> list[tuple[str, str]]:
    """前に並んだホットキーと重なるキーを（重なったキー, 先に並んだ同じホットキーのキー）で返す。"""
    return [
        (format_error_location(location), format_error_location(first_location))
        for location, first_location in _find_hotkey_overlap_locations(settings)
    ]


# === 用語集の名前の重なり ===


def _find_glossary_name_overlap_locations(settings: Settings) -> list[tuple[_Location, str]]:
    """前に並んだ用語集と名前が同じ用語集の（名前の場所, 名前）を返す。大文字と小文字は区別する。"""
    seen: set[str] = set()
    overlaps: list[tuple[_Location, str]] = []
    for index, glossary in enumerate(settings.glossaries):
        # 初めての名前は控え、先に並んだ名前と同じなら重なりとして集める
        if glossary.name in seen:
            overlaps.append(((GLOSSARIES_FIELD_NAME, index, "name"), glossary.name))
        else:
            seen.add(glossary.name)
    return overlaps


def find_glossary_name_overlaps(settings: Settings) -> list[tuple[str, str]]:
    """前に並んだ用語集と名前が同じものを（重なったキー, 重なった名前）で返す。"""
    return [
        (format_error_location(location), name)
        for location, name in _find_glossary_name_overlap_locations(settings)
    ]


# === 用語集のプリセットの名前の重なり ===


def _find_glossary_preset_name_overlap_locations(
    settings: Settings,
) -> list[tuple[_Location, str]]:
    """前に並んだプリセットと名前が同じ用語集のプリセットの（名前の場所, 名前）を返す。大文字と小文字は区別する。"""
    seen: set[str] = set()
    overlaps: list[tuple[_Location, str]] = []
    for index, preset in enumerate(settings.glossary_presets):
        # 初めての名前は控え、先に並んだ名前と同じなら重なりとして集める
        if preset.name in seen:
            overlaps.append(((GLOSSARY_PRESETS_FIELD_NAME, index, "name"), preset.name))
        else:
            seen.add(preset.name)
    return overlaps


def find_glossary_preset_name_overlaps(settings: Settings) -> list[tuple[str, str]]:
    """前に並んだプリセットと名前が同じ用語集のプリセットを（重なったキー, 重なった名前）で返す。"""
    return [
        (format_error_location(location), name)
        for location, name in _find_glossary_preset_name_overlap_locations(settings)
    ]


# === 表記のヒント ===


def join_hint_words(presets: Sequence[HintWordSource]) -> str:
    """有効なプリセットの語を、一覧の上から順に読点でつなぐ。有効な語が無ければ空文字を返す。"""
    words = [word for preset in presets if preset.enabled for word in preset.words]
    return HINT_SEPARATOR.join(words)


def collect_hint_vocabulary(presets: Sequence[HintPresetSettings]) -> list[HintVocabularyWord]:
    """有効なプリセットの語を、一覧の上から順に表記と読みの組で返す。同じ表記は 1 つにまとめる。"""
    readings_by_word: dict[str, str | None] = {}
    for preset in presets:
        if not preset.enabled:
            continue
        for index, word in enumerate(preset.words):
            reading = (preset.readings[index] if preset.readings else "") or None
            # 同じ表記は最初の位置に残し、読みが無ければ後の語の読みを使う
            if readings_by_word.get(word) is None:
                readings_by_word[word] = reading
    return [HintVocabularyWord(word, reading) for word, reading in readings_by_word.items()]


def _find_hint_preset_name_overlap_locations(settings: Settings) -> list[tuple[_Location, str]]:
    """前に並んだプリセットと名前が同じ表記のヒントのプリセットの（名前の場所, 名前）を返す。大文字と小文字は区別する。"""
    seen: set[str] = set()
    overlaps: list[tuple[_Location, str]] = []
    for index, preset in enumerate(settings.hint_presets):
        # 初めての名前は控え、先に並んだ名前と同じなら重なりとして集める
        if preset.name in seen:
            overlaps.append(((HINT_PRESETS_FIELD_NAME, index, "name"), preset.name))
        else:
            seen.add(preset.name)
    return overlaps


def find_hint_preset_name_overlaps(settings: Settings) -> list[tuple[str, str]]:
    """前に並んだプリセットと名前が同じ表記のヒントのプリセットを（重なったキー, 重なった名前）で返す。"""
    return [
        (format_error_location(location), name)
        for location, name in _find_hint_preset_name_overlap_locations(settings)
    ]


# === 検証の失敗の整形 ===


def format_error_location(location: tuple[int | str, ...]) -> str:
    """pydantic の失敗の場所をドット区切り（添字は `[0]`）のキーにする。"""
    parts = list(location)
    # 出力先・プリセットの判別共用体は、添字の次に判別子の値（paste_only・browser など）が入るので外す
    if (
        len(parts) > OUTPUT_DISCRIMINATOR_INDEX
        and parts[0] in DISCRIMINATED_LIST_FIELD_NAMES
        and isinstance(parts[1], int)
    ):
        del parts[OUTPUT_DISCRIMINATOR_INDEX]

    key = ""
    for part in parts:
        if isinstance(part, int):
            key += f"[{part}]"
        elif key:
            key += f".{part}"
        else:
            key = part
    return key


def list_validation_failures(error: ValidationError) -> list[tuple[str, str]]:
    """検証の失敗を（キー, 理由）の一覧にする。"""
    return [(format_error_location(failure["loc"]), failure["msg"]) for failure in error.errors()]


# === 古い AI チャットの設定の読み替え ===
# この節から後ろは、検証の前の YAML の生の文書（キーごとに値の型が違う）を dict[str, JsonValue] で扱う


def migrate_ai_chat(document: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """`id = "ai_chat"` の出力先を外し、送信先をブラウザ添付のプリセットへ読み替えた dict を返す。"""
    # 1. outputs の中の ai_chat の項目を探す
    outputs = document.get(OUTPUTS_FIELD_NAME)
    # outputs が無い・配列でないときは、検証を Settings に任せる
    if not isinstance(outputs, list):
        return document
    ai_chats = [
        output for output in outputs if isinstance(output, dict) and output.get("id") == AI_CHAT_ID
    ]
    # ai_chat が無ければ変えない
    if not ai_chats:
        return document

    migrated = copy.deepcopy(document)
    current_presets = migrated.get(PRESETS_FIELD_NAME, [])
    presets: list[JsonValue] = list(current_presets) if isinstance(current_presets, list) else []
    for ai_chat in copy.deepcopy(ai_chats):
        # 2. 送信先（無ければ前の既定の 3 件）を並びのまま、ブラウザ添付のプリセットにして追加する
        raw_targets = ai_chat.get("targets")
        if raw_targets is None:
            targets: list[JsonValue] = [
                {**target, "enabled": True} for target in DEFAULT_AI_CHAT_TARGETS
            ]
        else:
            targets = raw_targets if isinstance(raw_targets, list) else []
        output_enabled = ai_chat.get("enabled", True)
        presets.extend(
            {
                "kind": "browser",
                "title": target.get("name"),
                "url": target.get("url"),
                "hotkey": target.get("hotkey", ""),
                "enabled": bool(output_enabled and target.get("enabled", True)),
                "send_enter": True,
            }
            for target in targets
            if isinstance(target, dict)
        )

        # 3. 開くまでの間を、ブラウザ添付のオプションへ移す（既にあればそちらを使う）
        if "open_delay_sec" in ai_chat:
            preset_options = migrated.setdefault("preset_options", {})
            browser_options = (
                preset_options.setdefault("browser", {})
                if isinstance(preset_options, dict)
                else None
            )
            if isinstance(browser_options, dict):
                browser_options.setdefault("open_delay_sec", ai_chat["open_delay_sec"])

    # 4. ai_chat の項目を外す
    migrated[PRESETS_FIELD_NAME] = presets
    migrated[OUTPUTS_FIELD_NAME] = [
        output
        for output in outputs
        if not (isinstance(output, dict) and output.get("id") == AI_CHAT_ID)
    ]
    logger.info("古い AI チャットの設定をプリセットへ読み替えた（%s 件）", len(presets))
    return migrated


# === 読み込み ===


def _validate(
    model: type[Settings], data: dict[str, JsonValue], *, paths: tuple[Path, ...]
) -> Settings:
    """model で検証する。合わなければ、合わないキーを並べ、paths を持つ SettingsError を送出する。"""
    try:
        return model.model_validate(data)
    except ValidationError as error:
        failures = "、".join(f"{key}: {reason}" for key, reason in list_validation_failures(error))
        msg = f"設定の値が合わない（{failures}）"
        raise SettingsError(msg, paths=paths) from error


def read_defaults(defaults_file: Path, *, os_kind: OsKind = CURRENT_OS) -> dict[str, JsonValue]:
    """既定値のファイルを読み、os_overrides のうち os_kind の分を重ねて、os_overrides を外した dict を返す。"""
    # 1. 既定値のファイルが無ければ断る
    if not defaults_file.exists():
        msg = f"設定ファイルを読めない（{defaults_file}: ファイルが無い）"
        raise SettingsError(msg, paths=(defaults_file,))

    # 2. 読む
    defaults = read_yaml_mapping(defaults_file)

    # 3. OS ごとの上書きを取り外し、os_kind の分があれば重ねる
    overrides = defaults.pop(DEFAULTS_OS_OVERRIDES_KEY, None)
    override = overrides.get(os_kind.value) if isinstance(overrides, dict) else None
    if isinstance(override, dict) and override:
        return merge_layers(defaults, override)
    return defaults


def load_default_settings(
    defaults_file: Path, model: type[Settings], *, os_kind: OsKind = CURRENT_OS
) -> Settings:
    """既定値のファイルに、os_kind の上書きを重ねて検証した既定の設定を返す。"""
    return _validate(model, read_defaults(defaults_file, os_kind=os_kind), paths=(defaults_file,))


def load_settings(paths: AppPaths, model: type[Settings], *, migrate: bool = True) -> Settings:
    """既定値 → 環境の値 → checkout の上書きの順に重ねて model で検証する。

    環境の値が無く settings.toml があれば、先に移す。migrate が偽なら移さず、どのファイルも書き込まない。
    """
    # 1. 既定値を読む
    defaults = read_defaults(paths.defaults_file)

    # 2. 環境の値が無く settings.toml があれば、先に移す
    if migrate and not paths.settings_file.exists() and paths.legacy_settings_file.exists():
        migrate_settings_toml(paths.legacy_settings_file, paths.settings_file, defaults)

    # 3. 環境の値と checkout の上書きを読む（無いファイルは空。checkout の上書きを読まない起動は飛ばす）
    read_files = [paths.defaults_file]
    layers = [defaults]
    for layer_file in (paths.settings_file, paths.local_settings_file):
        if layer_file is None or not layer_file.exists():
            continue
        read_files.append(layer_file)
        # 古い AI チャットの設定はレイヤーごとに読み替える（重ねた後では既定値の preset_options が先にあり、移す値が負けるため）
        layers.append(migrate_ai_chat(read_yaml_mapping(layer_file)))

    # 4. 重ねて検証する（合わないときは、読んだ環境の値・checkout の上書きのファイルを示す。どちらも読んでいなければ既定値のファイル）
    layer_files = tuple(read_files[1:]) or (paths.defaults_file,)
    settings = _validate(model, merge_layers(*layers), paths=layer_files)
    logger.info("設定を読んだ（%s）", "・".join(str(path) for path in read_files))
    return settings


# === 書き戻し ===


def _dump_settings(settings: Settings, settings_dir: Path) -> dict[str, JsonValue]:
    """設定を JSON の値にする。用語集の場所は、設定のフォルダの下なら相対パス（区切りは `/`）にする。"""
    data: dict[str, JsonValue] = settings.model_dump(mode="json")
    glossaries = data.get(GLOSSARIES_FIELD_NAME, [])
    for glossary in glossaries if isinstance(glossaries, list) else []:
        path = glossary.get("path") if isinstance(glossary, dict) else None
        if not isinstance(glossary, dict) or not isinstance(path, str):
            continue
        glossary_path = Path(path)
        if glossary_path.is_relative_to(settings_dir):
            glossary["path"] = glossary_path.relative_to(settings_dir).as_posix()
    return data


def _value_at(data: Mapping[str, JsonValue], key: tuple[str, ...]) -> JsonValue:
    """入れ子の dict から key の値を返す。途中に無ければ None。"""
    current: Mapping[str, JsonValue] = data
    for name in key[:-1]:
        child = current.get(name)
        if not isinstance(child, dict):
            return None
        current = child
    return current.get(key[-1])


def _has_ai_chat(document: Mapping[object, object]) -> bool:
    """文書の outputs に古い AI チャットの項目があるか。"""
    outputs = document.get(OUTPUTS_FIELD_NAME)
    return isinstance(outputs, list) and any(
        isinstance(output, Mapping)
        and cast("Mapping[object, object]", output).get("id") == AI_CHAT_ID
        for output in cast("list[object]", outputs)
    )


def save_settings(paths: AppPaths, previous: Settings, settings: Settings) -> bool:
    """前の設定から変わったキーだけを環境の値に書き、既定値と同じ値にしたキーは外す。再起動が要る項目が変わったかを返す。"""
    # 1. 前の設定・新しい設定・既定の設定を JSON の値にする
    settings_dir = paths.settings_file.parent
    before = _dump_settings(previous, settings_dir)
    after = _dump_settings(settings, settings_dir)
    defaults = _dump_settings(
        load_default_settings(paths.defaults_file, type(settings)), settings_dir
    )

    # 2. 値が変わったキーを集める
    keys = changed_keys(before, after)

    # 3. 環境の値を読む（読めなければ書き換えずに断る）
    document = read_yaml_document(paths.settings_file)
    # 古い AI チャットの項目が残っていれば、読み替えた値を書いて古い項目を残さない
    if _has_ai_chat(cast("Mapping[object, object]", document)):
        keys += [(OUTPUTS_FIELD_NAME,), (PRESETS_FIELD_NAME,)]
        preset_options = after[PRESET_OPTIONS_FIELD_NAME]
        keys += [
            (PRESET_OPTIONS_FIELD_NAME, *key)
            for key in changed_keys({}, preset_options if isinstance(preset_options, dict) else {})
        ]

    # 4. 既定値と同じか None にしたキーは外し、違えば書く
    for key in dict.fromkeys(keys):
        value = _value_at(after, key)
        if value is None or value == _value_at(defaults, key):
            delete_key(document, key)
        else:
            set_key(document, key, value)

    # 5. 同じフォルダの一時ファイルへ書いて置き換える
    write_yaml_document(paths.settings_file, cast("Mapping[str, JsonValue]", document))

    # 6. 再起動が要る項目が変わったか
    return has_restart_change(previous, settings)


def field_extra(info: FieldInfo) -> JsonDict:
    """項目の json_schema_extra（反映のマーカー・選択肢の名前・補助文）を返す。持たなければ空。"""
    extra = info.json_schema_extra
    return cast("JsonDict", extra) if isinstance(extra, dict) else {}


def has_restart_change(previous: BaseModel, settings: BaseModel) -> bool:
    """再起動が要るマーカーの項目のうち、値が違うものがあるか。"""
    for name, field in type(settings).model_fields.items():
        before = getattr(previous, name)
        after = getattr(settings, name)
        # 入れ子のまとまり: 中の項目を見る
        if isinstance(after, BaseModel):
            if has_restart_change(before, after):
                return True
            continue
        # 再起動が要るマーカーの項目の値が変わったか
        if field_extra(field).get("reload") == RELOAD_RESTART and before != after:
            return True
    return False


def reset_settings(settings_file: Path) -> None:
    """環境の値から全てのキーを外す。無ければ何もしない。"""
    # 1. 環境の値が無ければ作らない
    if not settings_file.exists():
        return

    # 2. 読み、一番上のキーを全て外して書く（読めなければ空の文書で置き換える）
    try:
        document = read_yaml_document(settings_file)
    except SettingsError:
        write_yaml_document(settings_file, {})
        return
    for name in [str(key) for key in cast("Mapping[object, object]", document)]:
        delete_key(document, (name,))
    write_yaml_document(settings_file, cast("Mapping[str, JsonValue]", document))


# === settings.toml からの移行 ===


def inherit_transcribing_show_hotkeys(layer: dict[str, JsonValue]) -> dict[str, JsonValue]:
    """show_hotkeys を持ち transcribing_show_hotkeys を持たない ui へ、show_hotkeys の値を入れたコピーを返す。"""
    ui = layer.get("ui")
    # ui が表でない・文字起こし中の表示の項目がある・録音の画面の項目が無い: そのまま返す（どちらも無ければ既定値に任せる）
    if not isinstance(ui, dict) or "transcribing_show_hotkeys" in ui or "show_hotkeys" not in ui:
        return layer
    # 項目が無い: 録音の画面の値を入れたコピーを返す（layer は書き換えない）
    return {**layer, "ui": {**ui, "transcribing_show_hotkeys": ui["show_hotkeys"]}}


def migrate_settings_toml(
    legacy_settings_file: Path, settings_file: Path, defaults: dict[str, JsonValue]
) -> None:
    """settings.toml を読み、既定値と違うキーだけを settings.yaml に書く。settings.toml は残す。"""
    # 1. settings.toml を読んで素の dict にする（読めなければ settings.yaml を作らずに断る）
    try:
        legacy: dict[str, JsonValue] = tomlkit.parse(
            legacy_settings_file.read_text(encoding="utf-8")
        ).unwrap()
    except TOMLKitError as error:
        msg = f"設定ファイルを読めない（{legacy_settings_file}: {error}）"
        raise SettingsError(
            msg,
            paths=(legacy_settings_file,),
        ) from error

    # 2. 古い AI チャットの設定を読み替え、文字起こし中の表示のホットキーを引き継ぐ
    migrated = inherit_transcribing_show_hotkeys(migrate_ai_chat(legacy))

    # 3. 既定値と違うキーだけを書く
    diff = diff_from_defaults(migrated, defaults)
    write_yaml_document(settings_file, diff)
    logger.info(
        "settings.toml から settings.yaml へ移した（%s → %s・%s キー）",
        legacy_settings_file,
        settings_file,
        len(diff),
    )
