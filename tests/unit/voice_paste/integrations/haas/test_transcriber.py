"""integrations/haas/transcriber.py（HaasTranscriber.transcribe）の単体テスト。

送信先は httpx.MockTransport に差し替える。
"""

from __future__ import annotations

import json
import logging
import re
from typing import TYPE_CHECKING

import httpx
import pytest

from tests.support.audio import write_silent_wav
from voice_paste.shared.errors import EngineError

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.integrations.haas.settings import HaasSettings
    from voice_paste.shared.settings import HintVocabularyWord
    from voice_paste.shared.types import Transcript

PORT = 47824
TRANSCRIPTIONS_URL = f"http://127.0.0.1:{PORT}/transcriptions"
WAV_BYTES = b"RIFF0000WAVEfmt "


def _form_fields(request: httpx.Request) -> dict[str, bytes]:
    """multipart の本文を（欄の名前 → 値）に分ける。"""
    boundary = request.headers["content-type"].split("boundary=")[1].encode()
    fields: dict[str, bytes] = {}
    for part in request.content.split(b"--" + boundary):
        head, separator, body = part.partition(b"\r\n\r\n")
        name = re.search(rb'name="([^"]+)"', head)
        if separator and name is not None:
            fields[name.group(1).decode()] = body.removesuffix(b"\r\n")
    return fields


def _haas_settings(**overrides: object) -> HaasSettings:
    """既定値の Haas の設定に、渡した項目を重ねて返す。"""
    from voice_paste.integrations.haas.settings import HaasSettings

    values: dict[str, object] = {
        "distribution": "",
        "port": PORT,
        "model": "third-intelligence/Haas-ja-v1.5",
        "dtype": "auto",
        "device": "cuda",
        "mode": "verbatim",
        "focus_audio": "",
        "short_audio_limit_sec": 30.0,
        "batch_size": 64,
        "alpha": 2.0,
        "guard": True,
        "chunk_sec": 30.0,
        "search_sec": 2.0,
        "window_sec": 0.1,
        "separator": "",
    }
    return HaasSettings.model_validate(values | overrides)


def _transcribe(
    tmp_path: Path,
    handler: Callable[[httpx.Request], httpx.Response],
    vocabulary: list[HintVocabularyWord] | None = None,
    settings: HaasSettings | None = None,
    *,
    allow_focus: bool = False,
) -> Transcript:
    """録音のファイルを作り、差し替えた送信先で transcribe を呼ぶ。"""
    from voice_paste.integrations.haas.transcriber import HaasTranscriber

    haas_settings = settings or _haas_settings()

    audio_path = tmp_path / "recording.wav"
    audio_path.write_bytes(WAV_BYTES)
    transcriber = HaasTranscriber(
        port=PORT,
        get_vocabulary=lambda: vocabulary or [],
        get_settings=lambda: haas_settings,
        transport=httpx.MockTransport(handler),
    )
    return transcriber.transcribe(audio_path, allow_focus=allow_focus)


def test_transcribe(tmp_path: Path) -> None:
    """録音と語を送信して起こした文字を返す（正常系）。"""
    from voice_paste.shared.settings import HintVocabularyWord
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返す。"""
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "text": " 今日は晴れ。帰ろう。 ",
                "sentences": [
                    {"text": "今日は晴れ。", "start_sec": 0.4},
                    {"text": "帰ろう。", "start_sec": 2.1},
                ],
            },
        )

    # 実行
    result = _transcribe(
        tmp_path,
        handler,
        [HintVocabularyWord("突合", "とつごう"), HintVocabularyWord("voice-paste", None)],
    )

    # 検証
    assert result == Transcript(
        text="今日は晴れ。帰ろう。",
        lines=[
            TranscriptLine(text="今日は晴れ。", start_sec=0.4),
            TranscriptLine(text="帰ろう。", start_sec=2.1),
        ],
    )
    assert str(requests[0].url) == TRANSCRIPTIONS_URL
    fields = _form_fields(requests[0])
    assert fields["audio"] == WAV_BYTES
    assert json.loads(fields["vocabulary"]) == [
        {"written": "突合", "reading": "とつごう"},
        {"written": "voice-paste", "reading": None},
    ]


def test_transcribe_when_no_vocabulary(tmp_path: Path) -> None:
    """語が無ければ vocabulary を送信しない（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返す。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    # 実行
    _transcribe(tmp_path, handler)

    # 検証
    assert "vocabulary" not in _form_fields(requests[0])


def test_transcribe_when_empty_text(tmp_path: Path) -> None:
    """起こした文字が空なら空の並び（正常系）。"""
    from voice_paste.shared.types import Transcript

    # 実行
    result = _transcribe(
        tmp_path, lambda _request: httpx.Response(200, json={"text": "", "sentences": []})
    )

    # 検証
    assert result == Transcript(text="", lines=[])


def test_transcribe_when_server_error(tmp_path: Path) -> None:
    """サーバーが失敗を返したら EngineError を送出する（異常系）。"""
    # 準備
    response = httpx.Response(500, json={"detail": "GPU のメモリが足りない"})

    # 実行・検証
    with pytest.raises(EngineError) as exc_info:
        _transcribe(tmp_path, lambda _request: response)
    assert "500" in str(exc_info.value)
    assert "GPU のメモリが足りない" in str(exc_info.value)


def test_transcribe_when_invalid_body(tmp_path: Path) -> None:
    """応答の構造が違えば EngineError を送出する（異常系）。"""
    # 準備（起動の前から動いていた更新前のサーバーは sentences を返却しない）
    response = httpx.Response(200, json={"text": "今日は晴れ。"})

    # 実行・検証
    with pytest.raises(EngineError) as exc_info:
        _transcribe(tmp_path, lambda _request: response)
    assert "sentences" in str(exc_info.value)


def _raise_connect_error(_request: httpx.Request) -> httpx.Response:
    """接続できない。"""
    msg = "refused"
    raise httpx.ConnectError(msg)


def _raise_read_timeout(_request: httpx.Request) -> httpx.Response:
    """応答がタイムアウトする。"""
    msg = "timeout"
    raise httpx.ReadTimeout(msg)


def test_transcribe_when_unreachable(tmp_path: Path) -> None:
    """接続できなければ EngineError を送出する（異常系）。"""
    # 実行・検証
    with pytest.raises(EngineError):
        _transcribe(tmp_path, _raise_connect_error)


def test_transcribe_when_timeout(tmp_path: Path) -> None:
    """応答がタイムアウトすれば EngineError を送出する（異常系）。"""
    # 実行・検証
    with pytest.raises(EngineError):
        _transcribe(tmp_path, _raise_read_timeout)


def test_transcribe_when_tuning(tmp_path: Path) -> None:
    """調整の値を送信する（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返す。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    settings = _haas_settings(
        short_audio_limit_sec=20.0,
        batch_size=8,
        alpha=3.0,
        guard=False,
        chunk_sec=15.0,
        search_sec=1.0,
        window_sec=0.05,
        separator="。",
        mode="intended",
    )

    # 実行
    _transcribe(tmp_path, handler, settings=settings)

    # 検証
    fields = _form_fields(requests[0])
    assert {name: value for name, value in fields.items() if name != "audio"} == {
        "short_audio_limit_sec": b"20.0",
        "batch_size": b"8",
        "alpha": b"3.0",
        "guard": b"false",
        "chunk_sec": b"15.0",
        "search_sec": b"1.0",
        "window_sec": b"0.05",
        "separator": "。".encode(),
        "mode": b"intended",
    }


def test_transcribe_when_focus_audio(tmp_path: Path) -> None:
    """登録音声を送信する（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返却する。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    focus_audio = write_silent_wav(tmp_path / "me.wav", 1.0)
    settings = _haas_settings(focus_audio=str(focus_audio))

    # 実行
    _transcribe(tmp_path, handler, settings=settings, allow_focus=True)

    # 検証
    assert _form_fields(requests[0])["speaker_audio"] == focus_audio.read_bytes()


def test_transcribe_when_focus_not_allowed(tmp_path: Path) -> None:
    """適用しない録音では登録音声を送信しない（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返却する。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    focus_audio = write_silent_wav(tmp_path / "me.wav", 1.0)
    settings = _haas_settings(focus_audio=str(focus_audio))

    # 実行
    result = _transcribe(tmp_path, handler, settings=settings)

    # 検証
    assert "speaker_audio" not in _form_fields(requests[0])
    assert result.text == "文字"


def test_transcribe_when_focus_audio_unreadable(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """登録音声を読み込めなければ警告して送信しない（正常系）。"""
    # 準備
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        """要求を覚えて、起こした文字を返却する。"""
        requests.append(request)
        return httpx.Response(
            200, json={"text": "文字", "sentences": [{"text": "文字", "start_sec": 0.0}]}
        )

    caplog.set_level(logging.WARNING)
    settings = _haas_settings(focus_audio=str(tmp_path / "missing.wav"))

    # 実行
    result = _transcribe(tmp_path, handler, settings=settings, allow_focus=True)

    # 検証
    assert "speaker_audio" not in _form_fields(requests[0])
    assert result.text == "文字"
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert "登録音声" in caplog.text
