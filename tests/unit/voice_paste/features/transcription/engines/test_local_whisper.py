"""features/transcription/engines/local_whisper.py（start_local_whisper）の単体テスト。

依存の確認（ensure_local_whisper_installed）と文字起こしワーカー（WhisperWorkerClient）は偽物に差し替える。
"""

from __future__ import annotations

from pathlib import Path
from typing import cast
from unittest.mock import MagicMock, call

import pytest

from tests.support.timeouts import make_limit
from tests.unit.voice_paste.features.transcription.helpers import make_engine_deps
from tests.unit.voice_paste.settings_helpers import field_as, make_test_settings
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


def test_start_local_whisper_timeouts(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """設定のタイムアウトを窓口へ引き渡す（正常系）。"""
    from voice_paste.features.transcription.engines.local_whisper import start_local_whisper

    # 準備
    parent = _install_worker(monkeypatch)
    timeouts = {"first_ready_sec": 11, "ready_sec": 12, "output_idle_sec": 13, "stop_sec": 14}
    settings = make_test_settings({"transcription": {"local_whisper": {"timeouts": timeouts}}})

    # 実行
    start_local_whisper(make_engine_deps(tmp_path, settings=settings))

    # 検証
    kwargs = cast("dict[str, object]", parent.worker_class.call_args.kwargs)  # pyright: ignore[reportAny] Mock の属性
    prefix = "transcription.local_whisper.timeouts"
    assert kwargs["first_ready_timeout"] == make_limit(11, f"{prefix}.first_ready_sec")
    assert kwargs["ready_timeout"] == make_limit(12, f"{prefix}.ready_sec")
    assert kwargs["output_idle_timeout"] == make_limit(13, f"{prefix}.output_idle_sec")
    assert kwargs["stop_timeout"] == make_limit(14, f"{prefix}.stop_sec")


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
