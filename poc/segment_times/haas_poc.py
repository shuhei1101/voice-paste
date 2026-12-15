"""PoC: Haas（haas_asr）が区間の始まりの時刻を返却するかと、そのずれを測る。

使い方: Haas のサーバーの環境の python で python haas_poc.py {作業フォルダ}
run_poc.py が作った audio1.wav・long.wav と正解の JSON を読み、haas_result.json に書き出す。

測るもの:
- haas_asr.transcribe / transcribe_longform の戻り値（本番のサーバーが返却するもの）
- transcribe_longform の区切り（split_at_quiet_points）の始まり
- NeMo の model.transcribe(timestamps=True) が返却する区間の時刻（区切りの始まりを足す）
"""

from __future__ import annotations

import json
import sys
import time
import wave
from pathlib import Path

import haas_asr
import numpy as np

MODEL = "third-intelligence/Haas-ja-v1.0"
RATE = 16000
TOLERANCE_SEC = 1.0
"""成功条件の、正解の発話の始まりとの差の上限。"""
SENTENCE_ENDS = ("。", "?", "？", "!", "！")
"""文の終わりとみなす文字（NeMo の segment は日本語の句点で区切らないため、char の時刻から文を組む）。"""


def read_audio(path: Path) -> np.ndarray:
    """16 bit の WAV を float32（-1.0〜1.0）で読む。"""
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def evaluate(segments: list[dict], truth: list[dict]) -> dict:
    """文字のある区間ごとに、始まりに最も近い正解の発話の始まりとの差を求める。"""
    starts = np.array([u["start"] for u in truth])
    diffs = [float(np.min(np.abs(starts - s["start"]))) for s in segments if s["text"]]
    return {
        "segments": len(diffs),
        "within": sum(d <= TOLERANCE_SEC for d in diffs),
        "max_diff": round(max(diffs), 3) if diffs else None,
        "mean_diff": round(float(np.mean(diffs)), 3) if diffs else None,
    }


def describe_timestamp(hypothesis) -> dict:
    """仮説が持つ時刻の項目の名前と、区間（segment）の一覧を返す。"""
    stamp = getattr(hypothesis, "timestamp", None)
    keys = sorted(stamp) if isinstance(stamp, dict) else None
    segments = stamp.get("segment") if isinstance(stamp, dict) else None
    return {"keys": keys, "segment": segments}


def sentences_from_chars(chars: list[dict], offset: float) -> list[dict]:
    """char の時刻を文の終わりの文字で区切り、文ごとの始まり（区切りの始まりを追加した秒）と文字を返す。"""
    sentences: list[dict] = []
    current: list[str] = []
    start: float | None = None
    for item in chars:
        token = "".join(item["char"])
        # 文の最初の文字: 始まりの時刻を控える
        if start is None:
            start = float(item["start"])
        current.append(token)
        # 文の終わりの文字: 1 文として確定する
        if token.endswith(SENTENCE_ENDS):
            sentences.append({"start": round(offset + start, 3), "text": "".join(current)})
            current, start = [], None
    # 文の終わりの文字を持たない末尾: 1 文として残す
    if current and start is not None:
        sentences.append({"start": round(offset + start, 3), "text": "".join(current)})
    return sentences


def main() -> None:
    """音声 1 と長い音声で、Haas の戻り値と区間の時刻を測る。"""
    work = Path(sys.argv[1])
    started = time.perf_counter()
    model = haas_asr.load_model(MODEL)
    result: dict = {"load_sec": round(time.perf_counter() - started, 1)}
    for name in ("audio1", "long"):
        samples = read_audio(work / f"{name}.wav")
        truth = json.loads((work / f"{name}_truth.json").read_text(encoding="utf-8"))["utterances"]
        entry: dict = {}

        # 1. 本番のサーバーと同じ呼び出し（30 秒を超えるので transcribe_longform）の戻り値
        started = time.perf_counter()
        text = haas_asr.transcribe_longform(model, samples)
        entry["longform"] = {
            "type": type(text).__name__,
            "text": text,
            "elapsed": round(time.perf_counter() - started, 1),
        }

        # 2. transcribe_longform の区切りの始まりを時刻にしたとき
        bounds = haas_asr.split_at_quiet_points(samples)
        chunks = [samples[start:end] for start, end in bounds]
        chunk_texts = haas_asr.transcribe(model, chunks)
        chunk_segments = [
            {"start": round(start / RATE, 3), "text": chunk_text}
            for (start, _), chunk_text in zip(bounds, chunk_texts, strict=True)
        ]
        entry["chunks"] = {
            "segments": chunk_segments,
            "joined_matches_longform": "".join(chunk_texts) == text,
            "eval": evaluate(chunk_segments, truth),
        }

        # 3. NeMo の timestamps=True で区間の時刻を受け取れるか（区切りの始まりを足す）
        try:
            hypotheses = model.transcribe(chunks, batch_size=64, verbose=False, timestamps=True)
        except Exception as error:  # 受け付けない引数なら理由を記録する
            entry["nemo_timestamps"] = {"error": f"{type(error).__name__}: {error}"[:500]}
        else:
            stamped: list[dict] = []
            sentences: list[dict] = []
            texts: list[str] = []
            for (start, _), hypothesis in zip(bounds, hypotheses, strict=True):
                described = describe_timestamp(hypothesis)
                texts.append(hypothesis.text.strip())
                sentences += sentences_from_chars(hypothesis.timestamp["char"], start / RATE)
                for segment in described["segment"] or []:
                    stamped.append(
                        {
                            "start": round(start / RATE + float(segment["start"]), 3),
                            "text": str(segment.get("segment", "")).strip(),
                        }
                    )
            entry["nemo_timestamps"] = {
                "keys": describe_timestamp(hypotheses[0])["keys"],
                "segments": stamped,
                "text_matches_longform": "".join(texts) == text,
                "eval": evaluate(stamped, truth),
                "sentences": sentences,
                "sentences_text_matches_longform": "".join(x["text"] for x in sentences) == text,
                "sentences_eval": evaluate(sentences, truth),
            }
        result[name] = entry
        (work / "haas_result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
        )
        print(name, "done", flush=True)


if __name__ == "__main__":
    main()
