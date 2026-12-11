"""integrations/diarization/worker.py（run_worker）の単体テスト。

話者分離のモデルの読み込み（load_model）は、決まった話者の時間の範囲を返す偽物に差し替える。
"""

from __future__ import annotations

import io
import json
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest

if TYPE_CHECKING:
    from pathlib import Path

    from pydantic import JsonValue

AUDIO_PATH = "C:/tmp/whole.wav"
MODEL_ID = "nvidia/Nemotron-3-Diarization"


@pytest.fixture(autouse=True)
def isolated_faulthandler(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """ワーカーが入口で有効にする faulthandler を、テストのプロセスに効かせない。"""
    enable = MagicMock()
    monkeypatch.setattr("faulthandler.enable", enable)
    return enable


def _message_line(message_type: str, payload: dict[str, object]) -> str:
    """種類と中身から標準入力の 1 行を作る。"""
    return json.dumps({"type": message_type, "payload": payload}, ensure_ascii=False) + "\n"


def _config_line(log_dir: Path) -> str:
    """config の 1 行（常駐 → ワーカー）を作る。"""
    return _message_line("config", {"model": MODEL_ID, "log_dir": str(log_dir)})


def _diarize_line() -> str:
    """diarize の 1 行（常駐 → ワーカー）を作る。"""
    return _message_line("diarize", {"audio_path": AUDIO_PATH})


def _turn(start: float, end: float, speaker: int) -> object:
    """話者の時間の範囲を作る。"""
    from voice_paste.shared.types import SpeakerTurn

    return SpeakerTurn(start=start, end=end, speaker=speaker)


def _run(stdin_lines: list[str], load_model: MagicMock) -> tuple[int, list[dict[str, JsonValue]]]:
    """標準入力の行を渡して run_worker を動かし、終了コードと出力のメッセージを返す。"""
    from voice_paste.integrations.diarization.worker import run_worker

    stdout = io.StringIO()
    exit_code = run_worker(io.StringIO("".join(stdin_lines)), stdout, load_model)
    messages: list[dict[str, JsonValue]] = [
        json.loads(line) for line in stdout.getvalue().splitlines()
    ]
    return exit_code, messages


# === run_worker ===


def test_run_worker(tmp_path: Path) -> None:
    """ready の後に話者の時間の範囲を返却する（正常系）。"""
    # 準備
    diarize_wav = MagicMock(return_value=[_turn(0.0, 1.5, 0), _turn(1.5, 3.0, 1)])
    load_model = MagicMock(return_value=diarize_wav)

    # 実行
    exit_code, messages = _run([_config_line(tmp_path), _diarize_line()], load_model)

    # 検証
    assert [message["type"] for message in messages] == ["ready", "result"]
    assert messages[1]["payload"] == {
        "turns": [
            {"start": 0.0, "end": 1.5, "speaker": 0},
            {"start": 1.5, "end": 3.0, "speaker": 1},
        ]
    }
    assert exit_code == 0
    load_model.assert_called_once_with(MODEL_ID)


def test_run_worker_when_model_load_failed(tmp_path: Path) -> None:
    """モデルを読み込めなければ error で終わる（正常系）。"""
    # 準備
    load_model = MagicMock(side_effect=RuntimeError("モデルを取得できない"))

    # 実行
    exit_code, messages = _run([_config_line(tmp_path), _diarize_line()], load_model)

    # 検証
    assert [message["type"] for message in messages] == ["error"]
    assert exit_code == 1


def test_run_worker_when_diarize_failed(tmp_path: Path) -> None:
    """1 件の失敗では終わらず次の行を処理する（正常系）。"""
    # 準備
    diarize_wav = MagicMock(side_effect=[RuntimeError("分けられない"), [_turn(0.0, 2.0, 0)]])
    load_model = MagicMock(return_value=diarize_wav)

    # 実行
    exit_code, messages = _run(
        [_config_line(tmp_path), _diarize_line(), _diarize_line()], load_model
    )

    # 検証
    assert [message["type"] for message in messages] == ["ready", "error", "result"]
    assert exit_code == 0


def test_run_worker_when_unknown_message(tmp_path: Path) -> None:
    """知らない種類の行には error を返却して次の行を待つ（正常系）。"""
    # 準備
    diarize_wav = MagicMock(return_value=[_turn(0.0, 2.0, 0)])
    load_model = MagicMock(return_value=diarize_wav)

    # 実行
    exit_code, messages = _run(
        [
            _config_line(tmp_path),
            _message_line("transcribe", {"audio_path": AUDIO_PATH}),
            _diarize_line(),
        ],
        load_model,
    )

    # 検証
    assert [message["type"] for message in messages] == ["ready", "error", "result"]
    assert exit_code == 0
