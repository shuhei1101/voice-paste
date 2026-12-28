"""文字起こしワーカーの偽物。WhisperWorkerClient が子プロセスとして `python -m` で起動する。

本物と同じ 1 行の JSON（config → ready → transcribe → result）でやり取りし、モデルを読まずに環境変数で決めた文を返す。
最初のプロセスは、transcribe を受けた後に何も出力しない。起動し直した後のプロセスは結果を返す。

起動・依頼を `start {pid}`・`transcribe {pid}` の 1 行ずつ、VOICE_PASTE_FAKE_WHISPER_EVENTS のファイルへ書き足す。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from voice_paste.integrations.whisper.protocol import WorkerMessage

POLL_SEC = 0.05
"""応答しない間の待ちの間隔。止められるまで続ける。"""


def _record(event: str) -> None:
    """出来事とプロセス ID を記録のファイルへ書き足す。"""
    with Path(os.environ["VOICE_PASTE_FAKE_WHISPER_EVENTS"]).open("a", encoding="utf-8") as file:
        file.write(f"{event} {os.getpid()}\n")


def _send(message_type: str, **payload: object) -> None:
    """標準出力へメッセージを 1 行書く。"""
    sys.stdout.write(
        WorkerMessage.model_validate({"type": message_type, "payload": payload}).to_line()
    )
    sys.stdout.flush()


def main() -> int:
    """config を受けて ready を返し、transcribe を 1 件ずつ処理する。"""
    _record("start")
    sys.stdin.readline()
    _send("ready")

    hung_marker = Path(os.environ["VOICE_PASTE_FAKE_WHISPER_EVENTS"]).with_suffix(".hung")
    for _line in iter(sys.stdin.readline, ""):
        _record("transcribe")
        # 最初の依頼か
        if not hung_marker.exists():
            # はい: 止められるまで何も出力しない
            hung_marker.touch()
            while True:
                time.sleep(POLL_SEC)
        _send(
            "result", segments=[{"text": os.environ["VOICE_PASTE_FAKE_WHISPER_TEXT"], "start": 0.0}]
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
