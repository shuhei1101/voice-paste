"""PoC: サーバーと同じ順（Vocabulary・guard つき → 時刻つき → 復号の設定を戻す）で起こす。

使い方: python run_haas.py {作業フォルダ} {v1.0 か v1.5} （haas_server/src を PYTHONPATH に含める）
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
import time
import wave
from dataclasses import asdict
from pathlib import Path

import haas_asr
import numpy as np
import torch
from haas_asr.modes import use_mode
from haas_asr.speaker import use_speaker
from haas_server.main import _char_times
from haas_server.sentences import list_sentences

RATE = 16000
WORDS = {
    "展示会": ["てんじかい"], "議事録": ["ぎじろく"], "ノートパソコン": ["のーとぱそこん"],
    "田中": ["たなか"], "佐藤": ["さとう"], "Haas": ["ハース"],
}


def read(path: Path) -> np.ndarray:
    """16 bit の WAV を float32 で読む。"""
    with wave.open(str(path), "rb") as r:
        return np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def gpu_used() -> int:
    """GPU 全体の使用量（MiB）。"""
    return int(subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True, text=True, check=True).stdout)


def main() -> None:
    """音声・表記・話者の組み合わせごとに起こし、文字・時刻側の文字・文の始まりを書き出す。"""
    work, version = Path(sys.argv[1]), sys.argv[2]
    before = gpu_used()
    started = time.perf_counter()
    model = haas_asr.load_model(f"third-intelligence/Haas-ja-{version}")
    result: dict = {"load_sec": round(time.perf_counter() - started, 1), "runs": []}
    vocabulary = haas_asr.Vocabulary(WORDS, alpha=2.0)

    def run(name: str, label: str, mode: str | None = None, speaker=None) -> None:
        """1 つの音声を起こして記録する。"""
        samples = read(work / f"{name}.wav")
        bounds = haas_asr.split_at_quiet_points(samples)
        chunks = [samples[s:e] for s, e in bounds]
        begun = time.perf_counter()
        # mode・speaker の無い呼び出しは、今のサーバーと同じ引数にする
        extra = {k: v for k, v in (("mode", mode), ("speaker", speaker)) if v is not None}
        texts = haas_asr.transcribe(
            model, chunks, batch_size=64, vocabulary=vocabulary, guard=True, **extra
        )
        boosted = time.perf_counter()
        try:
            with use_mode(model, mode), use_speaker(model, speaker):
                hypotheses = model.transcribe(chunks, batch_size=64, verbose=False, timestamps=True)
        finally:
            decoding = copy.deepcopy(model.cfg.decoding)
            decoding.compute_timestamps = False
            model.change_decoding_strategy(decoding, verbose=False)
        times = [_char_times(h) for h in hypotheses]
        sentences = [
            asdict(x)
            for (s, _), text, t in zip(bounds, texts, times, strict=True)
            for x in list_sentences(text, t, s / RATE)
        ]
        result["runs"].append({
            "audio": name, "label": label, "text": "".join(texts), "timed_text": "".join(t.text for t in times),
            "sentences": sentences, "seconds": round(len(samples) / RATE, 1),
            "boosted_sec": round(boosted - begun, 2), "timed_sec": round(time.perf_counter() - boosted, 2),
        })
        print(version, name, label, "done", flush=True)

    run("dialogue", "verbatim")
    if version == "v1.5":
        run("filler", "verbatim")
        run("filler", "intended", mode="intended")
        run("filler", "verbatim_after")
        begun = time.perf_counter()
        voice = haas_asr.embed_speaker(model, read(work / "enroll.wav"))
        result["embed_sec"] = round(time.perf_counter() - begun, 2)
        for name in ("clean", "mix_5", "mix_0", "mix_-5"):
            run(name, "plain")
            run(name, "focus", speaker=voice)
            run(name, "plain_after")
        run("filler", "intended_focus_off_after", mode="intended")
    else:
        for label, call in (
            ("mode", lambda c: haas_asr.transcribe(model, c, mode="intended")),
            ("speaker", lambda c: haas_asr.embed_speaker(model, c[0])),
        ):
            try:
                call([read(work / "enroll.wav")])
                result[f"{label}_error"] = None
            except ValueError as error:
                result[f"{label}_error"] = str(error)
    result["torch_peak_mib"] = round(torch.cuda.max_memory_reserved() / 2**20)
    result["gpu_delta_mib"] = gpu_used() - before
    (work / f"haas_{version}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
