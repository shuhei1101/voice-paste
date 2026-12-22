"""フォーカスモードの登録音声のファイルを読み込み、使用できるかを確認する。"""

from __future__ import annotations

from pathlib import Path

from voice_paste.integrations.audio.decode import TARGET_SAMPLE_RATE, load_mono_16k
from voice_paste.shared.errors import AudioUnreadableError

FOCUS_AUDIO_MIN_SEC: float = 0.5
"""登録音声の長さの下限（秒）。Haas のサーバーの要求の制約と同じ。"""

FOCUS_AUDIO_MAX_SEC: float = 60.0
"""登録音声の長さの上限（秒）。Haas のサーバーの要求の制約と同じ。"""


class FocusAudioError(Exception):
    """登録音声のファイルを使用できない。文は設定画面の欄の下にそのまま出す。"""


def read_focus_audio(path_text: str) -> bytes:
    """登録音声のファイルを確認し、使用できれば中身のバイト列（復号する前の形式のまま）を返却する。"""
    # 1. パスとファイルの有無を確認する
    path = Path(path_text)
    if not path.is_absolute():
        msg = "ファイルの場所を、ドライブの名前から始まるパスで入れてください。"
        raise FocusAudioError(msg)
    if not path.is_file():
        msg = "ファイルが見つかりません。パスを確認してください。"
        raise FocusAudioError(msg)

    # 2. 復号して長さを確認する（長い音声は上限を超えた時点で復号を止める）
    try:
        samples = load_mono_16k(path, max_sec=FOCUS_AUDIO_MAX_SEC)
        data = path.read_bytes()
    except (AudioUnreadableError, OSError) as error:
        msg = "音声として読み込めませんでした。別の音声ファイルを入れてください。"
        raise FocusAudioError(msg) from error
    if not FOCUS_AUDIO_MIN_SEC <= samples.size / TARGET_SAMPLE_RATE <= FOCUS_AUDIO_MAX_SEC:
        msg = "0.5〜60 秒の音声ファイルを入れてください。"
        raise FocusAudioError(msg)
    return data
