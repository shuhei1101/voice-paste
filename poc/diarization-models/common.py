"""3 つの候補の話者分離ワーカーで共通の、音声の読み込みと結果の書き出し。"""

from __future__ import annotations

import json
import sys
import time
import wave
from pathlib import Path

import numpy as np

RATE = 16000
AUDIOS = {
    "audio1": r"C:\Users\shuhe\tmp\vp-poc-376\audio1.wav",
    "audio2": r"C:\Users\shuhe\Documents\voice-paste-poc\kLz_6HKjS18_0000-0100.wav",
}


def read_wave(path: str) -> np.ndarray:
    """16 kHz・モノラル・16 bit の WAV を float32 の配列にする。"""
    with wave.open(path, "rb") as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def run(name: str, load, configs: dict) -> None:
    """モデルを読み込み、構成ごとに音声ごとの区間を 2 回（2 回目を所要時間に使う）出して JSON に書く。"""
    import torch

    began = time.perf_counter()
    model = load()
    report = {"candidate": name, "load_sec": round(time.perf_counter() - began, 2), "configs": {}}
    for config, fn in configs.items():
        entry = {}
        for audio, path in AUDIOS.items():
            data = read_wave(path)
            fn(model, data)
            torch.cuda.reset_peak_memory_stats()
            begun = time.perf_counter()
            segments = fn(model, data)
            entry[audio] = {
                "elapsed_sec": round(time.perf_counter() - begun, 2),
                "vram_peak_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
                "segments": [[round(s, 3), round(e, 3), str(spk)] for s, e, spk in sorted(segments)],
            }
            print(config, audio, entry[audio]["elapsed_sec"], len(segments), flush=True)
        report["configs"][config] = entry
    Path(sys.argv[1]).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
