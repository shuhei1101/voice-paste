"""features/transcription/engines/haas.py（start_haas）の単体テスト。

Haas のサーバー（HaasServer）と文字起こし（HaasTranscriber）は偽物に差し替える。
"""

from __future__ import annotations

from typing import TYPE_CHECKING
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
    assert engine == transcriber_class.return_value.transcribe
    assert stop == server_class.return_value.stop
    assert transcriber_class.call_args.kwargs["port"] == 47824
    deps.on_engine_created.assert_called_once_with(server_class.return_value.stop)  # type: ignore[attr-defined] Mock の関数
    notify.assert_not_called()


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
