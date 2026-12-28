"""話者分離ワーカーの偽物。DiarizationWorkerClient が子プロセスとして `python -m` で起動する。

本物と同じ 1 行の JSON（config → ready → diarize → result）でやり取りし、モデルを読まずに環境変数で決めた話者の範囲を返す。
動き方は環境変数 VOICE_PASTE_FAKE_DIARIZATION_MODE で決める。

- normal: 決めた話者の範囲を返す
- load_fail: config に error を返して終わる（モデルを読み込めない）
- crash_once: 最初のプロセスの最初の diarize で異常終了し、起動し直した後は normal
- crash_always: diarize のたびに異常終了する
- hang_once: 最初のプロセスの最初の diarize で応答しなくなり、起動し直した後は normal
- hold_result: diarize を受けてから、合図のファイルが在るまで結果を返さない
- ignore_stop: 標準入力が閉じても終わらない
- hold_stop: 標準入力が閉じてから、合図のファイルが在るまで終わらない

起動・依頼・終了を `start {pid}`・`diarize {pid}`・`exit {pid}` の 1 行ずつ、VOICE_PASTE_FAKE_DIARIZATION_EVENTS のファイルへ書き足す。
"""

from __future__ import annotations

import json
import os
import sys
import time
import wave
from pathlib import Path

from voice_paste.integrations.diarization.protocol import DiarizationMessage

CRASH_EXIT_CODE = 3
"""異常終了の終了コード。"""

POLL_SEC = 0.05
"""合図のファイルを確かめる間隔。"""


def _record(event: str) -> None:
    """出来事とプロセス ID を記録のファイルへ書き足す。"""
    with Path(os.environ["VOICE_PASTE_FAKE_DIARIZATION_EVENTS"]).open(
        "a", encoding="utf-8"
    ) as file:
        file.write(f"{event} {os.getpid()}\n")


def _send(message_type: str, **payload: object) -> None:
    """標準出力へメッセージを 1 行書く。"""
    sys.stdout.write(
        DiarizationMessage.model_validate({"type": message_type, "payload": payload}).to_line()
    )
    sys.stdout.flush()


def _wait_gate() -> None:
    """合図のファイルが在るまで待つ。"""
    gate = Path(os.environ["VOICE_PASTE_FAKE_DIARIZATION_GATE"])
    while not gate.exists():
        time.sleep(POLL_SEC)


def _turns(audio_path: Path) -> list[dict[str, float]]:
    """WAV の長さに、環境変数の割合を掛けた話者の範囲を返す。"""
    with wave.open(str(audio_path), "rb") as reader:
        duration = reader.getnframes() / reader.getframerate()
    ratios = json.loads(os.environ["VOICE_PASTE_FAKE_DIARIZATION_TURNS"])
    return [
        {"start": start * duration, "end": end * duration, "speaker": speaker}
        for start, end, speaker in ratios
    ]


def main() -> int:
    """config を受けて ready を返し、diarize を 1 件ずつ処理する。"""
    mode = os.environ["VOICE_PASTE_FAKE_DIARIZATION_MODE"]
    _record("start")
    sys.stdin.readline()
    if mode == "load_fail":
        _send("error", message="RuntimeError: 偽のモデルを読み込めない")
        _record("exit")
        return 1
    _send("ready")

    events_file = Path(os.environ["VOICE_PASTE_FAKE_DIARIZATION_EVENTS"])
    crash_marker = events_file.with_suffix(".crashed")
    hung_marker = events_file.with_suffix(".hung")
    for line in iter(sys.stdin.readline, ""):
        message = DiarizationMessage.from_line(line)
        _record("diarize")
        if mode == "crash_always" or (mode == "crash_once" and not crash_marker.exists()):
            crash_marker.touch()
            os._exit(CRASH_EXIT_CODE)
        if mode == "hang_once" and not hung_marker.exists():
            hung_marker.touch()
            while True:
                time.sleep(POLL_SEC)
        if mode == "hold_result":
            _wait_gate()
        _send("result", turns=_turns(Path(str(message.payload["audio_path"]))))

    # 標準入力が閉じた（終了の指示）
    if mode == "ignore_stop":
        while True:
            time.sleep(POLL_SEC)
    if mode == "hold_stop":
        _wait_gate()
    _record("exit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
