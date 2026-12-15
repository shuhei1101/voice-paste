"""PoC: run_poc.py・haas_poc.py の結果の区間を、正解の台本と文字で突き合わせて評価する。

使い方: python analyze.py {作業フォルダ}
区間の最初の文字が正解のどの発話のどこにあたるかを文字の突き合わせで求め、次の 2 つを数える。
- 発話の始まりから始まる区間: 区間の始まりと発話の始まりの差が 1.0 秒以内か
- 発話の途中から始まる区間: 区間の始まりが発話の範囲（始まり - 1.0 秒〜終わり + 1.0 秒）に入るか
結果は作業フォルダの analysis.json に書き出し、表を標準出力へ出す。
"""

from __future__ import annotations

import difflib
import json
import re
import sys
import wave
from pathlib import Path

import numpy as np

from voice_paste.integrations.vad.adapter import (
    SPEECH_THRESHOLD,
    VAD_WINDOW,
    StreamingVad,
    load_vad_session,
)

TOLERANCE_SEC = 1.0
"""成功条件の、正解の発話の始まりとの差の上限。"""
RATE = 16000
SNAP_LIMIT_SEC = 2.0
"""補正で、区間の始まりから後ろへ話し声の始まりを探す長さ。"""
TAIL_SEC = 0.5
"""補正で、話し声の範囲の末尾のこの長さの中で始まる区間も次の話し声の始まりへ寄せる。"""
IGNORED = re.compile(r"[\s、。,.?？!！「」]")
"""突き合わせで除く文字（空白と句読点）。"""


def normalize(text: str) -> str:
    """突き合わせで除く文字を除く。"""
    return IGNORED.sub("", text)


def speech_spans(path: Path) -> list[tuple[float, float]]:
    """本番と同じ Silero VAD で、話し声の範囲（始まり, 終わり）の秒を並べて返す。"""
    with wave.open(str(path), "rb") as reader:
        samples = np.frombuffer(reader.readframes(reader.getnframes()), dtype=np.int16)
    samples = samples.astype(np.float32) / 32768
    detect = StreamingVad(load_vad_session())
    spans: list[tuple[float, float]] = []
    start: float | None = None
    for offset in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW):
        speech = detect(samples[offset : offset + VAD_WINDOW]) >= SPEECH_THRESHOLD
        # 無音から話し声に入った窓: 範囲を始める
        if speech and start is None:
            start = offset / RATE
        # 話し声から無音に出た窓: 範囲を閉じる
        elif not speech and start is not None:
            spans.append((start, offset / RATE))
            start = None
    if start is not None:
        spans.append((start, samples.size / RATE))
    return spans


def snap(
    segments: list[dict], spans: list[tuple[float, float]], tail_sec: float = 0.0
) -> list[dict]:
    """無音の中か話し声の末尾 tail_sec の中で始まる区間の始まりを、SNAP_LIMIT_SEC 以内の次の話し声の始まりへ寄せる。"""
    snapped = []
    for segment in segments:
        start = segment["start"]
        # 話し声の中（末尾 TAIL_SEC より前）で始まる区間: そのままにする
        if any(begin <= start < end - tail_sec for begin, end in spans):
            snapped.append(segment)
            continue
        # 無音の中で始まる区間: 次の話し声の始まりが近ければ寄せる
        following = next((b for b, _ in spans if start <= b <= start + SNAP_LIMIT_SEC), None)
        snapped.append({**segment, "start": following if following is not None else start})
    return snapped


def evaluate(segments: list[dict], truth: list[dict]) -> dict:
    """区間の最初の文字にあたる正解の発話を求め、始まりの差と範囲に入るかを数える。"""
    # 1. 正解の文字を 1 列にし、文字ごとに発話の番号と発話の中の位置を記録する
    reference = ""
    owner: list[tuple[int, int]] = []
    for index, utterance in enumerate(truth):
        text = normalize(utterance["text"])
        reference += text
        owner += [(index, position) for position in range(len(text))]

    # 2. 区間の文字を 1 列にし、区間の最初の文字の位置を記録する（文字の無い区間は除く）
    hypothesis = ""
    heads: list[tuple[int, float]] = []
    for segment in segments:
        text = normalize(segment["text"])
        if not text:
            continue
        heads.append((len(hypothesis), segment["start"]))
        hypothesis += text

    # 3. 区間の文字の位置から、一致した正解の文字の位置への対応を作る
    matcher = difflib.SequenceMatcher(None, reference, hypothesis, autojunk=False)
    mapped: dict[int, int] = {}
    for block in matcher.get_matching_blocks():
        for k in range(block.size):
            mapped[block.b + k] = block.a + k
    matched_positions = sorted(mapped)

    # 4. 区間ごとに、最初の文字（一致しなければ後ろで最初に一致した文字）にあたる発話で判定する
    head_rows: list[dict] = []
    for head, start in heads:
        following = next((p for p in matched_positions if p >= head), None)
        # 一致する文字が後ろに無い: 判定できない区間として数える
        if following is None:
            head_rows.append({"start": start, "kind": "unmatched"})
            continue
        utterance_index, position = owner[mapped[following]]
        utterance = truth[utterance_index]
        # 発話の始まりから始まる区間: 同じ文字の発話のうち最も近い始まりとの差を測る
        if position == 0:
            diff = min(
                abs(start - other["start"]) for other in truth if other["text"] == utterance["text"]
            )
            head_rows.append({"start": start, "kind": "head", "diff": round(diff, 3)})
        # 発話の途中から始まる区間: 同じ文字の発話（長い音声はくり返した回の発話を含む）の範囲に入るかを確認する
        else:
            inside = any(
                other["start"] - TOLERANCE_SEC <= start <= other["end"] + TOLERANCE_SEC
                for other in truth
                if other["text"] == utterance["text"]
            )
            head_rows.append({"start": start, "kind": "middle", "inside": inside})

    heads_only = [row for row in head_rows if row["kind"] == "head"]
    middles = [row for row in head_rows if row["kind"] == "middle"]
    return {
        "segments": len(head_rows),
        "head": len(heads_only),
        "head_within": sum(row["diff"] <= TOLERANCE_SEC for row in heads_only),
        "head_max_diff": max((row["diff"] for row in heads_only), default=None),
        "middle": len(middles),
        "middle_inside": sum(row["inside"] for row in middles),
        "unmatched": sum(row["kind"] == "unmatched" for row in head_rows),
        "rows": head_rows,
    }


def main() -> None:
    """2 つの結果の区間を音声ごとに評価して書き出す。"""
    work = Path(sys.argv[1])
    result = json.loads((work / "result.json").read_text(encoding="utf-8"))
    haas = json.loads((work / "haas_result.json").read_text(encoding="utf-8"))
    analysis: dict = {}
    for name in ("audio1", "long"):
        truth = json.loads((work / f"{name}_truth.json").read_text(encoding="utf-8"))["utterances"]
        entry = result[name]
        lines = entry["split"]["lines"]
        methods: dict[str, list[dict]] = {
            "local_whisper": entry["local_whisper"]["segments"],
            "split_cut_start": [{"start": x["cut_start"], "text": x["text"]} for x in lines],
            "split_cut_plus_inner": [{"start": x["cut_plus_inner"], "text": x["text"]} for x in lines],
            "haas_chunks": haas[name]["chunks"]["segments"],
            "haas_sentences": haas[name]["nemo_timestamps"]["sentences"],
        }
        # OpenAI API: verbose_json が区間を返却したモデルだけ評価する
        for model in ("gpt-transcribe", "whisper-1"):
            segments = entry[f"openai_{model}"]["runs"]["verbose_json"].get("segments")
            if segments:
                methods[f"openai_{model}"] = segments
        # 各方式の始まりを話し声の始まりへ寄せた補正も評価する
        spans = speech_spans(work / f"{name}.wav")
        originals = list(methods.items())
        methods |= {f"{method}+snap": snap(segments, spans) for method, segments in originals}
        methods |= {
            f"{method}+snap_tail": snap(segments, spans, TAIL_SEC) for method, segments in originals
        }
        analysis[name] = {method: evaluate(segments, truth) for method, segments in methods.items()}
        for method, row in analysis[name].items():
            summary = {k: v for k, v in row.items() if k != "rows"}
            print(name, method, json.dumps(summary, ensure_ascii=False))
    (work / "analysis.json").write_text(
        json.dumps(analysis, ensure_ascii=False, indent=1), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
