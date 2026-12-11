"""話者分離ワーカーの最小の子プロセス: 起動でモデルを読み込み、標準入力の JSON Lines で音声のパスを受けて話者ごとの区間を返す。

torch・pyannote.audio は、この子プロセスの環境（diar-venv）にだけ入れる。
"""

from __future__ import annotations

import json
import os
import sys
import time
import wave
from pathlib import Path

import numpy as np

MODEL = "pyannote/speaker-diarization-community-1"
TOKEN_FILE = Path(os.environ["APPDATA"]) / "voice-paste" / "secrets" / "hf_token"
RATE = 16000


def emit(message: dict) -> None:
    """1 行の JSON を標準出力へ書いて流す。"""
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def load_wave(path: str):
    """16 kHz・モノラル・16 bit の WAV を (1, N) の float32 のテンソルにする（torchcodec を通さない）。"""
    import torch

    with wave.open(path, "rb") as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return torch.from_numpy(data).unsqueeze(0)


def main() -> None:
    """モデルを読み込んで ready を返し、要求ごとに話者分離の区間を返す。"""
    started = time.perf_counter()
    import torch
    from pyannote.audio import Pipeline

    import_sec = time.perf_counter() - started

    # 1. モデルを読み込んで GPU へ載せる
    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    loaded = time.perf_counter()
    pipeline = Pipeline.from_pretrained(MODEL, token=token)
    pipeline.to(torch.device("cuda"))
    load_sec = time.perf_counter() - loaded
    emit({
        "type": "ready",
        "import_sec": round(import_sec, 2),
        "load_sec": round(load_sec, 2),
        "vram_allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
    })

    # 2. 要求ごとに話者分離する
    for line in sys.stdin:
        request = json.loads(line)
        begun = time.perf_counter()
        waveform = load_wave(request["audio"])
        output = pipeline({"waveform": waveform, "sample_rate": RATE})
        # 区間が重ならない方の結果を使用する（区切りに重なりは要らない）
        annotation = output.exclusive_speaker_diarization
        segments = [
            [round(turn.start, 3), round(turn.end, 3), speaker]
            for turn, _, speaker in annotation.itertracks(yield_label=True)
        ]
        emit({
            "type": "result",
            "segments": segments,
            "elapsed_sec": round(time.perf_counter() - begun, 2),
            "vram_peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
        })


if __name__ == "__main__":
    main()
