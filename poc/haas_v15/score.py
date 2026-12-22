"""PoC: 起こした文字と文の始まりを採点する。

使い方: python score.py {作業フォルダ} （voice_paste の環境で実行する。文の始まりは常駐アプリの補正を適用する）
"""

from __future__ import annotations

import difflib
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

from voice_paste.features.transcription.line_start import list_speech_spans, snap_line_starts
from voice_paste.integrations.vad.adapter import VAD_WINDOW, StreamingVad, load_vad_session
from voice_paste.shared.types import TranscriptLine

IGNORED = re.compile(r"[\s、。,.?？!！「」]")
FILLER = re.compile(r"え[えー]*っ?と[ー]*|え[えー]+|あの[ーう]+|う[うー]*ー*ん[ー]*(?=、|。|$|と)|うーん+|んー+|(?:あの|え|うん)(?=、)")
RECENT_SEC = 0.5
"""補正の案で、この秒以内に始まった話し声を文の始まりとして残す幅。"""
FILLER_SKIP_SEC = 0.3
"""intended の正解で、発話の先頭のフィラーの話し声を飛ばす幅。"""
DIGITS = str.maketrans("0123456789", "〇一二三四五六七八九")
TENS = {"10": "十", "20": "二十", "30": "三十", "42": "四十二", "50": "五十", "300": "三百", "500": "五百"}


def normalize(text: str) -> str:
    """表記の違い（算用数字・句読点）を除く。"""
    text = re.sub(r"\d+", lambda m: TENS.get(m[0], m[0].translate(DIGITS)), text)
    return IGNORED.sub("", text)


def distance(a: str, b: str) -> int:
    """編集距離。"""
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (x != y))
    return row[-1]


def cer(reference: str, hypothesis: str) -> float:
    """句読点を除いた CER（%）。"""
    r = normalize(reference)
    return round(100 * distance(r, normalize(hypothesis)) / len(r), 2)


def spans_of(path: Path) -> list[tuple[float, float]]:
    """常駐アプリと同じ VAD で話し声の範囲を求める。"""
    with wave.open(str(path), "rb") as r:
        samples = np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    detect = StreamingVad(load_vad_session())
    return list_speech_spans(
        [detect(samples[o : o + VAD_WINDOW]) for o in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW)]
    )


def snap_proposed(lines: list[TranscriptLine], spans: list) -> list[TranscriptLine]:
    """補正の案: 直前 RECENT_SEC 以内に話し声が始まっていれば、文の始まりをその話し声の始まりへ合わせる。"""
    return [
        next(
            (TranscriptLine(text=x.text, start_sec=b) for b, _ in reversed(spans) if 0 <= x.start_sec - b <= RECENT_SEC),
            fallback,
        )
        for x, fallback in zip(lines, snap_line_starts(lines, spans), strict=True)
    ]


def starts(sentences: list[dict], truth: list[dict], key: str, spans: list) -> dict:
    """発話の先頭の文字から始まる文の始まりを、補正の前後で正解と比べる。"""
    # intended は先頭のフィラーを除くため、フィラーの後の話し声の始まりを正解にする
    begins = [
        next(b for b, _ in spans if b >= r["start"] + FILLER_SKIP_SEC)
        if key == "intended" and FILLER.match(r["text"])
        else r["start"]
        for r in truth
    ]
    lines = [TranscriptLine(text=s["text"], start_sec=s["start_sec"]) for s in sentences]
    reference, owner = "", []
    for i, row in enumerate(truth):
        body = normalize(FILLER.sub("", row[key]))
        reference += body
        owner += [(i, p) for p in range(len(body))]
    hypothesis, heads = "", []
    for index, s in enumerate(sentences):
        body = normalize(FILLER.sub("", s["text"]))
        if body:
            heads.append((len(hypothesis), index))
            hypothesis += body
    mapped = {
        b.b + k: b.a + k
        for b in difflib.SequenceMatcher(None, reference, hypothesis, autojunk=False).get_matching_blocks()
        for k in range(b.size)
    }
    out = {}
    for label, rows in (("raw", lines), ("snapped", snap_line_starts(lines, spans)), ("proposed", snap_proposed(lines, spans))):
        diffs = []
        for head, index in heads:
            following = min((p for p in mapped if p >= head), default=None)
            if following is None:
                continue
            i, position = owner[mapped[following]]
            # 発話の先頭（先頭の文字の誤認識を含む）から始まる文だけを比べる
            if position <= following - head:
                diffs.append((round(abs(rows[index].start_sec - begins[i]), 2), i))
        over = [d for d in diffs if d[0] > 1.0]
        out[label] = {"n": len(diffs), "within": len(diffs) - len(over), "max": max(diffs)[0] if diffs else None, "over": over}
    return out


def main() -> None:
    """全ての結果を採点して表示し、score.json に書き出す。"""
    work = Path(sys.argv[1])
    scores = []
    for version in ("v1.0", "v1.5"):
        data = json.loads((work / f"haas_{version}.json").read_text(encoding="utf-8"))
        print(version, {k: v for k, v in data.items() if k != "runs"})
        by_key = {(r["audio"], r["label"]): r for r in data["runs"]}
        for (audio, label), run in by_key.items():
            truth = json.loads((work / f"{audio}_truth.json").read_text(encoding="utf-8"))["utterances"]
            key = "intended" if label.startswith("intended") else "text"
            reference = "".join(FILLER.sub("", r[key]) for r in truth)
            row = {
                "version": version, "audio": audio, "label": label,
                "cer": cer(reference, FILLER.sub("", run["text"])),
                "timed_cer": cer(reference, FILLER.sub("", run["timed_text"])),
                # フィラーのみを除いた台本（言い直しを残す）との CER
                "cer_script": cer("".join(FILLER.sub("", r["text"]) for r in truth), FILLER.sub("", run["text"])),
                "starts": starts(run["sentences"], truth, key, spans_of(work / f"{audio}.wav")),
                "punctuation": sum(run["text"].count(c) for c in "、。？"),
                "punctuation_truth": sum("".join(r[key] for r in truth).count(c) for c in "、。？"),
                "sec": (run["seconds"], run["boosted_sec"], run["timed_sec"]),
            }
            if audio == "filler":
                row["fillers"] = {
                    "script": sum(len(FILLER.findall(r["text"])) for r in truth),
                    "text": len(FILLER.findall(run["text"])), "timed": len(FILLER.findall(run["timed_text"])),
                }
            base = by_key.get((audio, label.removesuffix("_after")))
            if label.endswith("_after") and base:
                row["same_as_before"] = run["text"] == base["text"] and run["timed_text"] == base["timed_text"]
            scores.append(row)
            print(json.dumps(row, ensure_ascii=False))
    (work / "score.json").write_text(json.dumps(scores, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
