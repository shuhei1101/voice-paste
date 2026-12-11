"""候補の区間を、前回の PoC と同じ区切り方で話者の入れ替わりを採点し、相づちの検出と誤検出を数える。

使用方法: python3 evaluate.py {result_*.json} ...
正解は audio{1,2}_truth.json、無音は前回の PoC の VAD の結果（vad_silences.json）を使用する。
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).parent
MIN_SEGMENT_SEC = 0.3
MIN_CHUNK_SEC = 0.5
CHUNK_PAD_SEC = 0.2
TURN_TOLERANCE_SEC = 0.6
BACKCHANNEL_SEC = 1.0
"""これより短い正解の発話を相づちとする。"""
HIT_RATIO = 0.5
"""相づちの長さのうち、正しい話者の区間と重なっていれば検出とする割合。"""


@dataclass
class Chunk:
    start: float
    end: float
    speaker: str


def split(duration: float, segments: list, silences: list, min_segment: float = MIN_SEGMENT_SEC, min_chunk: float = MIN_CHUNK_SEC) -> list[Chunk]:
    """前回の PoC（run_poc.py の split）と同じ区切り方。min_* を 0 にすると、短い区間も区切りに使う。"""
    cuts: list[float] = []
    turns = [s for s in segments if s[1] - s[0] >= min_segment]
    for prev, nxt in zip(turns, turns[1:]):
        if prev[2] != nxt[2]:
            cuts.append((prev[1] + nxt[0]) / 2)
    for s, e in silences:
        mid = (s + e) / 2
        if all(abs(mid - c) > 0.5 for c in cuts):
            cuts.append(mid)
    bounds = [0.0, *sorted(cuts), duration]
    chunks: list[Chunk] = []
    for s, e in zip(bounds, bounds[1:]):
        overlap: dict[str, float] = {}
        first, last = None, None
        for seg_s, seg_e, spk in segments:
            o = min(e, seg_e) - max(s, seg_s)
            if o > 0:
                overlap[spk] = overlap.get(spk, 0.0) + o
                first = max(s, seg_s) if first is None else min(first, max(s, seg_s))
                last = min(e, seg_e) if last is None else max(last, min(e, seg_e))
        if not overlap:
            continue
        if chunks and last - first < min_chunk:
            chunks[-1].end = min(e, last + CHUNK_PAD_SEC)
            continue
        chunks.append(Chunk(max(s, first - CHUNK_PAD_SEC), min(e, last + CHUNK_PAD_SEC), max(overlap, key=overlap.__getitem__)))
    return chunks


def turn_hits(chunks: list[Chunk], truth: dict) -> int:
    """前回の PoC（evaluate_structure）と同じ入れ替わりの採点。"""
    hits = 0
    for t in truth["turns"]:
        before = [c for c in chunks if c.end <= t + TURN_TOLERANCE_SEC]
        after = [c for c in chunks if c.start >= t - TURN_TOLERANCE_SEC]
        if before and after and before[-1] is not after[0] and before[-1].speaker != after[0].speaker:
            hits += 1
    return hits


def boundary_hits(chunks: list[Chunk], truth: dict) -> int:
    """隣り合う区切りの話者が違い、その間（前の終わり〜次の始まり、±TURN_TOLERANCE_SEC）に正解の入れ替わりの時刻があれば当たりとする。

    前回の採点（turn_hits）は、許容の幅より短い区切り（0.24 秒の「はい。」など）が挟まると、
    正しく区切れていても当たりにならないため、話者分離の出力そのものはこちらで比べる。
    """
    hits = 0
    for t in truth["turns"]:
        if any(
            prev.end - TURN_TOLERANCE_SEC <= t <= nxt.start + TURN_TOLERANCE_SEC and prev.speaker != nxt.speaker
            for prev, nxt in zip(chunks, chunks[1:])
        ):
            hits += 1
    return hits


def overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def speaker_map(segments: list, truth: dict) -> dict[str, str]:
    """出力の話者ごとに、正解の発話と重なる長さが最大の正解の話者を対応させる。"""
    result = {}
    for label in {s[2] for s in segments}:
        totals: dict[str, float] = {}
        for s, e, spk in segments:
            if spk == label:
                for u in truth["utterances"]:
                    totals[u["speaker"]] = totals.get(u["speaker"], 0.0) + overlap(s, e, u["start"], u["end"])
        result[label] = max(totals, key=totals.__getitem__) if totals and max(totals.values()) > 0 else "?"
    return result


def backchannels(segments: list, truth: dict) -> dict:
    """相づちの検出の割合と、相づちの無い位置の 1 秒未満の区間の数。"""
    mapping = speaker_map(segments, truth)
    targets = [u for u in truth["utterances"] if u["end"] - u["start"] < BACKCHANNEL_SEC]
    detail = []
    for u in targets:
        covered = sum(overlap(s, e, u["start"], u["end"]) for s, e, spk in segments if mapping[spk] == u["speaker"])
        detail.append({"text": u["text"], "start": u["start"], "covered_ratio": round(covered / (u["end"] - u["start"]), 2), "hit": covered >= HIT_RATIO * (u["end"] - u["start"])})
    false_short = [
        [s, e, spk] for s, e, spk in segments
        if e - s < BACKCHANNEL_SEC and not any(overlap(s, e, u["start"], u["end"]) > 0 for u in targets)
    ]
    hits = sum(d["hit"] for d in detail)
    return {"targets": len(targets), "hits": hits, "rate": round(hits / len(targets), 3) if targets else None, "detail": detail, "false_short": len(false_short), "false_short_segments": false_short}


def score(segments: list, truth: dict, silences: list) -> dict:
    chunks = split(truth["duration"], segments, silences)
    hits = turn_hits(chunks, truth)
    return {
        # 話者分離の出力そのもの: 短い区間を捨てずに区切り、境界で採点する
        "boundary_hits": boundary_hits(split(truth["duration"], segments, silences, 0.0, 0.0), truth),
        "speakers": len({s[2] for s in segments}),
        "turn_hits": hits,
        "turns": len(truth["turns"]),
        "turn_recall": round(hits / len(truth["turns"]), 3),
        "backchannel": backchannels(segments, truth),
    }


def main() -> None:
    silences = json.loads((HERE / "vad_silences.json").read_text(encoding="utf-8"))
    truths = {a: json.loads((HERE / f"{a}_truth.json").read_text(encoding="utf-8")) for a in silences}
    out = {}
    # 対照: 正解の発話そのものは相づちを全て検出し、相づちを除いた正解は 1 つも検出しないこと
    t2 = truths["audio2"]
    truth_segments = [[u["start"], u["end"], u["speaker"]] for u in t2["utterances"]]
    out["control"] = {
        "truth_as_output": score(truth_segments, t2, silences["audio2"]),
        "truth_without_backchannels": score([s for s in truth_segments if s[1] - s[0] >= BACKCHANNEL_SEC], t2, silences["audio2"]),
    }
    for path in sys.argv[1:]:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        for config, entry in report["configs"].items():
            out[f"{report['candidate']}/{config}"] = {
                audio: {**score(e["segments"], truths[audio], silences[audio]), "elapsed_sec": e["elapsed_sec"], "vram_peak_mb": e["vram_peak_mb"]}
                for audio, e in entry.items()
            } | {"load_sec": report["load_sec"]}
    (HERE / "evaluation.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for name, v in out.items():
        if name == "control":
            for c, s in v.items():
                print(f"{c}: turns {s['turn_hits']}/{s['turns']} boundary {s['boundary_hits']} backchannel {s['backchannel']['hits']}/{s['backchannel']['targets']} false {s['backchannel']['false_short']}")
            continue
        for audio in ("audio1", "audio2"):
            s = v[audio]
            print(f"{name} {audio}: speakers {s['speakers']} turns {s['turn_hits']}/{s['turns']} boundary {s['boundary_hits']} backchannel {s['backchannel']['hits']}/{s['backchannel']['targets']} false {s['backchannel']['false_short']} {s['elapsed_sec']}s {s['vram_peak_mb']}MB")


if __name__ == "__main__":
    main()
