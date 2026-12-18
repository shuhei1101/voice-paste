"""features/transcription/engines/openai.py（start_openai）の単体テスト。

OpenAI API の文字起こし（OpenAITranscriber）は偽物に差し替える。
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from pydantic import SecretStr

from tests.unit.voice_paste.features.transcription.helpers import make_engine_deps
from tests.unit.voice_paste.settings_helpers import field_as
from voice_paste.integrations.openai.settings import OpenAISettings

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

API_KEY = "sk-test"


def test_start_openai(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """API キーで文字起こしを作る（正常系）。"""
    import voice_paste.features.transcription.engines.openai as module
    from voice_paste.features.transcription.engines.openai import start_openai
    from voice_paste.features.transcription.types import EngineOutput
    from voice_paste.shared.types import TranscriptLine

    # 準備
    transcriber_class = MagicMock()
    transcriber_class.return_value.transcribe.return_value = ["今日は晴れ"]
    monkeypatch.setattr(module, "OpenAITranscriber", transcriber_class)
    deps = make_engine_deps(tmp_path, environ={"OPENAI_API_KEY": API_KEY})

    # 実行
    engine, stop = start_openai(deps)

    # 検証
    kwargs = transcriber_class.call_args.kwargs
    assert kwargs["settings"] == field_as(deps.settings.transcription, "openai", OpenAISettings)
    assert kwargs["api_key"] == SecretStr(API_KEY)
    assert engine(tmp_path / "recording.wav") == EngineOutput(
        segments=["今日は晴れ"], timed=[TranscriptLine(text="今日は晴れ", start_sec=None)]
    )
    deps.on_engine_created.assert_called_once_with(stop)  # pyright: ignore[reportFunctionMemberAccess] Mock の関数
