"""features/transcription/engines/haas.py（start_haas）の単体テスト。

Haas のサーバー（HaasServer）と文字起こし（HaasTranscriber）は偽物に差し替える。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

import pytest

from tests.unit.voice_paste.features.transcription.helpers import make_engine_deps
from voice_paste.shared.errors import EngineError

if TYPE_CHECKING:
    from pathlib import Path


def _install_haas(monkeypatch: pytest.MonkeyPatch) -> tuple[MagicMock, MagicMock]:
    """haas が使用する HaasServer・HaasTranscriber を偽物に差し替えて返却する。"""
    import voice_paste.features.transcription.engines.haas as module

    server_class = MagicMock()
    transcriber_class = MagicMock()
    monkeypatch.setattr(module, "HaasServer", server_class)
    monkeypatch.setattr(module, "HaasTranscriber", transcriber_class)
    return server_class, transcriber_class


def test_start_haas(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """サーバーが応答すれば Haas で起こす（正常系）。"""
    from voice_paste.features.transcription.engines.haas import start_haas

    # 準備
    server_class, transcriber_class = _install_haas(monkeypatch)
    server_class.return_value.ensure_started.return_value = ()
    notify = MagicMock()
    deps = make_engine_deps(tmp_path, notify=notify)

    # 実行
    engine, stop = start_haas(deps)

    # 検証
    assert callable(engine)
    assert stop == server_class.return_value.stop
    assert transcriber_class.call_args.kwargs["port"] == 47824
    ensure_started = cast("object", server_class.return_value.ensure_started)  # pyright: ignore[reportAny] Mock の属性
    assert transcriber_class.call_args.kwargs["ensure_server"] == ensure_started
    deps.on_engine_created.assert_called_once_with(server_class.return_value.stop)  # pyright: ignore[reportFunctionMemberAccess] Mock の関数
    notify.assert_not_called()


def test_start_haas_engine_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """サーバーの text と文を EngineOutput にする（正常系）。"""
    from voice_paste.features.transcription.engines.haas import start_haas
    from voice_paste.features.transcription.types import EngineOutput
    from voice_paste.shared.types import Transcript, TranscriptLine

    # 準備
    server_class, transcriber_class = _install_haas(monkeypatch)
    server_class.return_value.ensure_started.return_value = ()
    transcriber_class.return_value.transcribe.return_value = Transcript(
        text="今日は晴れ。帰ろう。",
        lines=[
            TranscriptLine(text="今日は晴れ。", start_sec=0.4),
            TranscriptLine(text="帰ろう。", start_sec=2.1),
        ],
    )
    engine, _stop = start_haas(make_engine_deps(tmp_path, notify=MagicMock()))

    # 実行
    result = engine(tmp_path / "recording.wav")

    # 検証
    assert result == EngineOutput(
        segments=["今日は晴れ。帰ろう。"],
        timed=[
            TranscriptLine(text="今日は晴れ。", start_sec=0.4),
            TranscriptLine(text="帰ろう。", start_sec=2.1),
        ],
    )


def test_start_haas_engine_output_when_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """サーバーの text が空なら区間を持たない（正常系）。"""
    from voice_paste.features.transcription.engines.haas import start_haas
    from voice_paste.features.transcription.types import EngineOutput
    from voice_paste.shared.types import Transcript

    # 準備
    server_class, transcriber_class = _install_haas(monkeypatch)
    server_class.return_value.ensure_started.return_value = ()
    transcriber_class.return_value.transcribe.return_value = Transcript(text="", lines=[])
    engine, _stop = start_haas(make_engine_deps(tmp_path, notify=MagicMock()))

    # 実行
    result = engine(tmp_path / "recording.wav")

    # 検証
    assert result == EngineOutput(segments=[], timed=[])


def test_start_haas_when_unavailable(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """サーバーへ接続できなければ EngineError を送出する（異常系）。"""
    from voice_paste.features.transcription.engines.haas import start_haas

    # 準備
    server_class, _transcriber_class = _install_haas(monkeypatch)
    server_class.return_value.ensure_started.side_effect = EngineError("接続できない")
    notify = MagicMock()
    deps = make_engine_deps(tmp_path, notify=notify)

    # 実行・検証
    with pytest.raises(EngineError, match="接続できない"):
        start_haas(deps)
    notify.assert_not_called()


def test_start_haas_when_settings_mismatch(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """動いているサーバーが設定と違えば通知する（正常系）。"""
    from voice_paste.features.transcription.engines.haas import start_haas

    # 準備
    server_class, _transcriber_class = _install_haas(monkeypatch)
    server_class.return_value.ensure_started.return_value = ("dtype", "device")
    notify = MagicMock()
    deps = make_engine_deps(tmp_path, notify=notify)

    # 実行
    _engine, stop = start_haas(deps)

    # 検証
    notify.assert_called_once_with("engine_settings_mismatch", "計算の精度・装置")
    assert stop == server_class.return_value.stop


def test_start_haas_when_allow_focus(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """フォーカスモードの適用可否を引き渡す（正常系）。"""
    from voice_paste.features.transcription.engines.haas import start_haas
    from voice_paste.shared.types import Transcript

    # 準備
    server_class, transcriber_class = _install_haas(monkeypatch)
    server_class.return_value.ensure_started.return_value = ()
    transcribe = transcriber_class.return_value.transcribe
    transcribe.return_value = Transcript(text="", lines=[])
    engine, _stop = start_haas(make_engine_deps(tmp_path, notify=MagicMock()))

    # 実行
    engine(tmp_path / "recording.wav", allow_focus=True)

    # 検証
    transcribe.assert_called_once()
    assert transcribe.call_args.kwargs["allow_focus"] is True
