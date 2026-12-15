"""features/transcription/engines/local_whisper.py（start_local_whisper）の単体テスト。

依存の確認（ensure_local_whisper_installed）と文字起こしワーカー（WhisperWorkerClient）は偽物に差し替える。
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, call

import pytest

from tests.unit.voice_paste.features.transcription.helpers import make_engine_deps
from tests.unit.voice_paste.settings_helpers import field_as
from voice_paste.integrations.whisper.settings import LocalWhisperSettings
from voice_paste.shared.errors import EngineError

AUDIO_PATH = Path("recording.wav")


def _install_worker(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """local_whisper が使用する依存の確認と WhisperWorkerClient を偽物に差し替え、呼ばれた順を記録する Mock を返却する。"""
    import voice_paste.features.transcription.engines.local_whisper as module

    parent = MagicMock()
    monkeypatch.setattr(module, "ensure_local_whisper_installed", parent.ensure_installed)
    monkeypatch.setattr(module, "WhisperWorkerClient", parent.worker_class)
    return parent


def test_start_local_whisper(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """止める関数を引き渡してからワーカーを起動する（正常系）。"""
    from voice_paste.features.transcription.engines.local_whisper import start_local_whisper

    # 準備
    parent = _install_worker(monkeypatch)
    worker = parent.worker_class.return_value
    deps = make_engine_deps(tmp_path, on_engine_created=parent.on_engine_created)

    # 実行
    engine, stop = start_local_whisper(deps)

    # 検証
    assert parent.mock_calls.index(call.on_engine_created(worker.stop)) < parent.mock_calls.index(
        call.worker_class().start()
    )
    parent.ensure_installed.assert_called_once_with()
    assert parent.worker_class.call_args.kwargs["settings"] == field_as(
        deps.settings.transcription, "local_whisper", LocalWhisperSettings
    )
    assert parent.worker_class.call_args.kwargs["log_dir"] == deps.paths.log_dir
    assert callable(engine)
    assert stop == worker.stop


def test_start_local_whisper_engine_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """ワーカーの行を EngineOutput にする（正常系）。"""
    from voice_paste.features.transcription.engines.local_whisper import start_local_whisper
    from voice_paste.features.transcription.types import EngineOutput
    from voice_paste.shared.types import TranscriptLine

    # 準備
    parent = _install_worker(monkeypatch)
    worker = parent.worker_class.return_value
    worker.transcribe.return_value = [
        TranscriptLine(text="今日は", start_sec=0.0),
        TranscriptLine(text="晴れ", start_sec=1.2),
    ]
    on_progress = MagicMock()
    engine, _stop = start_local_whisper(make_engine_deps(tmp_path))

    # 実行
    result = engine(AUDIO_PATH, on_progress=on_progress, hint="voice-paste")

    # 検証
    assert result == EngineOutput(
        segments=["今日は", "晴れ"],
        timed=[
            TranscriptLine(text="今日は", start_sec=0.0),
            TranscriptLine(text="晴れ", start_sec=1.2),
        ],
    )
    worker.transcribe.assert_called_once_with(
        AUDIO_PATH, on_progress=on_progress, hint="voice-paste"
    )


def test_start_local_whisper_when_worker_failed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """ワーカーが立たなければ EngineError を送出する（異常系）。"""
    from voice_paste.features.transcription.engines.local_whisper import start_local_whisper

    # 準備
    parent = _install_worker(monkeypatch)
    parent.worker_class.return_value.start.side_effect = EngineError("ready にならない")
    deps = make_engine_deps(tmp_path)

    # 実行・検証
    with pytest.raises(EngineError, match="ready にならない"):
        start_local_whisper(deps)
