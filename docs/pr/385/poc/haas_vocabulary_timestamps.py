"""PoC: Vocabulary・guard を当てた今の文字と、文字ごとの時刻から組んだ文の始まりを比べる。

使い方: Haas のサーバーの環境の python で python measure.py {PoC の作業フォルダ} {結果の JSON}
"""

from __future__ import annotations

import copy
import difflib
import json
import sys
import time
import wave
from pathlib import Path

import haas_asr
import numpy as np

MODEL = "third-intelligence/Haas-ja-v1.0"
RATE = 16000
SHORT_SEC = 25.0
"""短い音声として音声 1 の先頭から切り出す長さ（short_audio_limit_sec の 30 秒以下）。"""
TOLERANCE_SEC = 1.0
SENTENCE_ENDS = ("。", "?", "？", "!", "！")
WORDS = {
    "展示会": ["てんじかい"],
    "議事録": ["ぎじろく"],
    "ノートパソコン": ["のーとぱそこん"],
    "田中": ["たなか"],
    "佐藤": ["さとう"],
    "Haas": ["ハース"],
    "入口": ["入り口", "いりぐち"],
    "二番目": ["2番目"],
    "四つ": ["4つ"],
}
"""音声 1 に出る語と、出ない語（Haas）を混ぜた手がかり。"""


def read_audio(path: Path) -> np.ndarray:
    """16 bit の WAV を float32 で読む。"""
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768


def char_times(hypothesis) -> tuple[str, list[float]]:
    """Vocabulary 無しで起こした文字と、1 文字ごとの始まりの時刻。"""
    text, times = [], []
    for item in hypothesis.timestamp["char"]:
        for ch in "".join(item["char"]):
            text.append(ch)
            times.append(float(item["start"]))
    return "".join(text), times


def sentences(final: str, plain: str, times: list[float], offset: float) -> list[dict]:
    """final を文に区切り、文の最初の文字に対応する plain の文字の時刻を文の始まりにする。"""
    mapping: list[int | None] = [None] * len(final)
    for tag, i1, _i2, j1, j2 in difflib.SequenceMatcher(None, plain, final, autojunk=False).get_opcodes():
        for j in range(j1, j2):
            # 一致: 同じ位置の文字 / 置換・挿入: 置き換わった範囲の先頭の文字
            if tag == "equal":
                mapping[j] = i1 + (j - j1)
            elif i1 < len(plain):
                mapping[j] = i1
    out, start = [], 0
    for j, ch in enumerate(final):
        # 文の終わりの文字か末尾: 1 文として確定する
        if ch in SENTENCE_ENDS or j == len(final) - 1:
            text = final[start : j + 1]
            first = next((k for k in range(start, j + 1) if final[k].strip()), start)
            index = mapping[first] if mapping[first] is not None else len(times) - 1
            if text.strip():
                out.append({"start": round(offset + times[index], 3) if times else None, "text": text})
            start = j + 1
    return out


def evaluate(items: list[dict], truth: list[dict], limit: float) -> dict:
    """正解の発話の始まりごとに、最も近い文の始まりとの差を求める（発話は文を複数持つため発話の側から測る）。"""
    starts = np.array([s["start"] for s in items if s["start"] is not None])
    diffs = [float(np.min(np.abs(starts - u["start"]))) for u in truth if u["start"] < limit - 1.0]
    return {
        "utterances": len(diffs),
        "within": sum(d <= TOLERANCE_SEC for d in diffs),
        "max_diff": round(max(diffs), 3) if diffs else None,
    }


def reset_timestamps(model) -> None:
    """モデルの復号の設定の compute_timestamps を偽へ戻す。"""
    from omegaconf import open_dict

    decoding = copy.deepcopy(model.cfg.decoding)
    with open_dict(decoding):
        decoding.compute_timestamps = False
    model.change_decoding_strategy(decoding, verbose=False)


def main() -> None:
    """短い音声・音声 1・長い音声で、今の文字と時刻つきの文を比べる。"""
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    model = haas_asr.load_model(MODEL)
    vocabulary = haas_asr.Vocabulary(WORDS, alpha=2.0)
    result: dict = {}
    for name in ("short", "audio1", "long"):
        source = "audio1" if name == "short" else name
        samples = read_audio(work / f"{source}.wav")
        truth = json.loads((work / f"{source}_truth.json").read_text(encoding="utf-8"))["utterances"]
        if name == "short":
            samples = samples[: int(SHORT_SEC * RATE)]
        bounds = [(0, len(samples))] if name == "short" else haas_asr.split_at_quiet_points(samples)
        chunks = [samples[s:e] for s, e in bounds]
        entry: dict = {"seconds": round(len(samples) / RATE, 1), "chunks": len(chunks)}

        # 1. 今の呼び出し（本番のサーバーと同じ Vocabulary・guard）
        started = time.perf_counter()
        if name == "short":
            current = haas_asr.transcribe(model, chunks, vocabulary=vocabulary, guard=True)[0]
        else:
            current = haas_asr.transcribe_longform(model, samples, vocabulary=vocabulary, guard=True)
        entry["current_sec"] = round(time.perf_counter() - started, 2)

        # 2. 区切りごとに Vocabulary・guard で起こした文字
        texts = haas_asr.transcribe(model, chunks, vocabulary=vocabulary, guard=True)
        entry["chunk_texts_match_current"] = "".join(texts) == current

        # 3. 同じ区切りを Vocabulary 無しの timestamps=True で起こし、文字ごとの時刻を得る
        started = time.perf_counter()
        hypotheses = model.transcribe(chunks, batch_size=64, verbose=False, timestamps=True)
        entry["timestamps_sec"] = round(time.perf_counter() - started, 2)
        # timestamps=True はモデルの復号の設定に残り、次の Vocabulary つきの復号が時刻を組めず落ちるため戻す
        reset_timestamps(model)

        found: list[dict] = []
        changed = 0
        for (s, _), text, hypothesis in zip(bounds, texts, hypotheses, strict=True):
            plain, times = char_times(hypothesis)
            changed += plain != text
            found += sentences(text, plain, times, s / RATE)
        entry["chunks_changed_by_vocabulary"] = changed
        entry["sentences_text_match_current"] = "".join(x["text"] for x in found) == current
        entry["eval"] = evaluate(found, truth, len(samples) / RATE)
        entry["current"] = current
        entry["sentences"] = found
        result[name] = entry
        out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, "done", flush=True)


if __name__ == "__main__":
    main()
