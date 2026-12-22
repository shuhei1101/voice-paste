"""ローカルの Whisper と OpenAI の whisper-1 で、行の始まりの今の補正と修正案を比べる。

使い方: python line_start_engines.py {作業フォルダ} {transcribe か score}
作業フォルダには #376 の会話の audio1.wav・audio1_truth.json を配置する。
transcribe は区間を engines_segments.json に、score は比較を line_start_engines_result.json に書き出す。
score は、PoC PR #399 の make_audio.py・run_haas.py（tail.wav も起こす）の出力も同じ作業フォルダから読む。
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

RATE = 16000
LONG_REPEAT = 3
LONG_GAP_SEC = 0.5
TOLERANCE_SEC = 1.0
RECENT_SEC = 0.5
JOIN_GAP_SEC = 0.1
"""改良案で、この秒以内の途切れを 1 つの話し声として扱う幅。"""
TAIL_CLIPS = ((35, "はい。"), (2, "はい。"))
TAIL_CASES = 30
FILLER_HEAD = re.compile(r"えーと|えー|あのー|うーん")
IGNORED = re.compile(r"[\s、。,.?？!！「」]")
WHISPER_OPTIONS = {
    "language": "ja", "beam_size": 10, "best_of": 5, "temperature": 0.0, "vad_filter": True,
    "vad_parameters": {"threshold": 0.5, "min_speech_duration_ms": 250, "min_silence_duration_ms": 2000},
    "condition_on_previous_text": False, "no_speech_threshold": 0.6,
}


def read(path: Path) -> np.ndarray:
    """16 bit の WAV のサンプルを読む。"""
    with wave.open(str(path), "rb") as r:
        return np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)


def make_long(work: Path) -> None:
    """音声 1 を 0.5 秒の無音を挟んで 3 回つなぐ（#385 の長い音声と同じ作り方）。"""
    data = read(work / "audio1.wav")
    truth = json.loads((work / "audio1_truth.json").read_text(encoding="utf-8"))["utterances"]
    gap = np.zeros(int(LONG_GAP_SEC * RATE), dtype=np.int16)
    rows = []
    for i in range(LONG_REPEAT):
        offset = i * (data.size + gap.size) / RATE
        rows += [{**u, "start": u["start"] + offset, "end": u["end"] + offset} for u in truth]
    samples = np.concatenate([data, gap] * LONG_REPEAT)
    with wave.open(str(work / "long.wav"), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(samples.tobytes())
    (work / "long_truth.json").write_text(json.dumps({"utterances": rows}, ensure_ascii=False), encoding="utf-8")


def make_tail(work: Path) -> None:
    """発話の後に短い話し声（「はい。」か「分かりました。」）と 1.1 秒の無音を挟んで、次の発話を並べる。"""
    data = read(work / "audio1.wav")
    truth = json.loads((work / "audio1_truth.json").read_text(encoding="utf-8"))["utterances"]
    cut = [data[int(u["start"] * RATE) : int(u["end"] * RATE)] for u in truth]
    spans = spans_of(work / "audio1.wav")
    # 短い話し声: 発話の先頭の文だけを切り出す（TAIL_CLIPS の発話の、先頭の話し声の範囲）
    clips = []
    for index, text in TAIL_CLIPS:
        begin, end = next((b, e) for b, e in spans if b >= truth[index]["start"] - 0.1)
        clips.append((data[int(begin * RATE) : int(end * RATE)], text))
    parts, rows, position = [], [], 0

    def add(samples: np.ndarray) -> None:
        nonlocal position
        parts.append(samples)
        position += samples.size

    add(np.zeros(int(0.5 * RATE), dtype=np.int16))
    for k, u in enumerate(truth[: TAIL_CASES + 1]):
        start = position / RATE
        add(cut[k])
        clip, text = clips[k % len(clips)]
        add(np.zeros(int(0.5 * RATE), dtype=np.int16))
        add(clip)
        rows.append({"text": u["text"] + text, "start": start, "end": position / RATE, "clip_sec": clip.size / RATE})
        add(np.zeros(int(1.1 * RATE), dtype=np.int16))
    with wave.open(str(work / "tail.wav"), "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(np.concatenate(parts).tobytes())
    (work / "tail_truth.json").write_text(json.dumps({"utterances": rows}, ensure_ascii=False), encoding="utf-8")


def transcribe(work: Path) -> None:
    """本番の既定の引数で起こし、区間の始まりと文字を記録する。"""
    import httpx
    from faster_whisper import WhisperModel

    make_long(work)
    make_tail(work)
    key = (Path.home() / ".config/voice-paste/secrets/openai_api_key").read_text().strip()
    model = WhisperModel("large-v3", device="cuda", compute_type="float16")
    output = work / "engines_segments.json"
    result: dict = json.loads(output.read_text(encoding="utf-8")) if output.exists() else {}
    for name in ("audio1", "long", "tail"):
        if name in result:
            continue
        path = work / f"{name}.wav"
        segments, _ = model.transcribe(str(path), **WHISPER_OPTIONS)
        result[name] = {"local_whisper": [{"start": s.start, "text": s.text.strip()} for s in segments]}
        print(name, "local_whisper", flush=True)
        response = httpx.post(
            "https://api.openai.com/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            data={"model": "whisper-1", "response_format": "verbose_json", "language": "ja",
                  "timestamp_granularities[]": "segment"},
            files={"file": (path.name, path.read_bytes())}, timeout=600,
        )
        response.raise_for_status()
        result[name]["whisper-1"] = [
            {"start": s["start"], "text": s["text"].strip()} for s in response.json()["segments"]
        ]
        print(name, "whisper-1", flush=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


def spans_of(path: Path) -> list[tuple[float, float]]:
    """常駐アプリと同じ VAD で話し声の範囲を求める。"""
    samples = read(path).astype(np.float32) / 32768
    detect = StreamingVad(load_vad_session())
    return list_speech_spans(
        [detect(samples[o : o + VAD_WINDOW]) for o in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW)]
    )


def snap_proposed(lines: list[TranscriptLine], spans: list) -> list[TranscriptLine]:
    """修正案: 直前 RECENT_SEC 以内に話し声が始まっていれば、その話し声の始まりへ合わせる。"""
    return [
        next(
            (TranscriptLine(text=x.text, start_sec=b) for b, _ in reversed(spans) if 0 <= x.start_sec - b <= RECENT_SEC),
            fallback,
        )
        for x, fallback in zip(lines, snap_line_starts(lines, spans), strict=True)
    ]


def snap_refined(lines: list[TranscriptLine], spans: list) -> list[TranscriptLine]:
    """改良案: 途切れをつないだ話し声のうち、前の行が始まりに使用していないものだけを、直前の話し声として優先する。"""
    joined: list[tuple[float, float]] = []
    for begin, end in spans:
        if joined and begin - joined[-1][1] <= JOIN_GAP_SEC:
            joined[-1] = (joined[-1][0], end)
        else:
            joined.append((begin, end))
    out: list[TranscriptLine] = []
    for line, fallback in zip(lines, snap_line_starts(lines, joined), strict=True):
        previous = out[-1].start_sec if out else -1.0
        recent = next((b for b, _ in reversed(joined) if 0 <= line.start_sec - b <= RECENT_SEC), None)
        use_recent = recent is not None and recent > previous
        out.append(TranscriptLine(text=line.text, start_sec=recent) if use_recent else fallback)
    return out


def heads_of(segments: list[dict], truth: list[dict]) -> list[tuple[int, int]]:
    """発話の先頭の文字から始まる区間の（区間の番号, 発話の番号）を並べる。"""
    normalize = lambda text: IGNORED.sub("", text)  # noqa: E731
    owner = [(i, p) for i, u in enumerate(truth) for p in range(len(normalize(u["text"])))]
    reference = "".join(normalize(u["text"]) for u in truth)
    hypothesis, heads = "", []
    for index, s in enumerate(segments):
        if body := normalize(s["text"]):
            heads.append((len(hypothesis), index))
            hypothesis += body
    mapped = {
        b.b + k: b.a + k
        for b in difflib.SequenceMatcher(None, reference, hypothesis, autojunk=False).get_matching_blocks()
        for k in range(b.size)
    }
    pairs = []
    for head, index in heads:
        following = min((p for p in mapped if p >= head), default=None)
        if following is not None and owner[mapped[following]][1] <= following - head:
            pairs.append((index, owner[mapped[following]][0]))
    return pairs


def load_haas(work: Path) -> dict:
    """run_haas.py（PoC PR #399）の結果の文を、音声の名前ごとに並べる。intended のフィラーの音声は正解を分ける。"""
    data: dict = {}
    for version in ("v1.0", "v1.5"):
        for run in json.loads((work / f"haas_{version}.json").read_text(encoding="utf-8"))["runs"]:
            # 直後の確認の実行と、話者を重ねて指定なしで起こした実行（正解と対応しない）は除く
            if run["label"].endswith("_after") or (run["audio"].startswith("mix") and run["label"] == "plain"):
                continue
            name = {"dialogue": "audio1"}.get(run["audio"], run["audio"])
            name += "_intended" if run["label"].startswith("intended") else ""
            data.setdefault(name, {})[f"haas_{version}_{run['label']}"] = [
                {"start": s["start_sec"], "text": s["text"]} for s in run["sentences"]
            ]
    return data


def make_intended_truth(work: Path) -> None:
    """意図表記の正解: フィラーを除いた文字と、先頭のフィラーの話し声の後に始まる話し声の始まり。"""
    rows = json.loads((work / "filler_truth.json").read_text(encoding="utf-8"))["utterances"]
    spans = spans_of(work / "filler.wav")
    truth = [
        {"text": r["intended"], "end": r["end"],
         "start": next(b for b, _ in spans if b >= r["start"] + 0.3) if FILLER_HEAD.match(r["text"]) else r["start"]}
        for r in rows
    ]
    (work / "filler_intended_truth.json").write_text(json.dumps({"utterances": truth}, ensure_ascii=False), encoding="utf-8")


def score(work: Path) -> None:
    """補正ごとの 1.0 秒以内の数と、今の補正と修正案で結果が変わる区間を書き出す。"""
    data = json.loads((work / "engines_segments.json").read_text(encoding="utf-8"))
    make_intended_truth(work)
    for name, engines in load_haas(work).items():
        data.setdefault(name, {}).update(engines)
    out: dict = {}
    for name, engines in data.items():
        truth = json.loads((work / f"{name}_truth.json").read_text(encoding="utf-8"))["utterances"]
        spans = spans_of(work / f"{name.removesuffix('_intended')}.wav")
        for engine, segments in engines.items():
            raw = [TranscriptLine(text=s["text"], start_sec=s["start"]) for s in segments]
            versions = {"raw": raw, "current": snap_line_starts(raw, spans), "proposed": snap_proposed(raw, spans), "refined": snap_refined(raw, spans)}
            heads = dict(heads_of(segments, truth))
            row: dict = {"segments": len(raw)}
            for label, lines in versions.items():
                diffs = [round(min(abs(lines[i].start_sec - o["start"]) for o in truth if o["text"] == truth[u]["text"]), 2) for i, u in heads.items()]
                row[label] = {"n": len(diffs), "within": sum(d <= TOLERANCE_SEC for d in diffs), "max": max(diffs)}
            row["changed"] = [
                {
                    "text": raw[i].text, "raw": round(raw[i].start_sec, 2),
                    "current": round(versions["current"][i].start_sec, 2),
                    "proposed": round(versions["proposed"][i].start_sec, 2),
                    "refined": round(versions["refined"][i].start_sec, 2),
                    "truth": round(truth[heads[i]]["start"], 2) if i in heads else None,
                    "spans": [[round(b, 2), round(e, 2)] for b, e in spans if b - 2.5 <= raw[i].start_sec <= e + 1],
                }
                for i in range(len(raw)) if max(v[i].start_sec for v in versions.values()) - min(v[i].start_sec for k, v in versions.items() if k != "raw") > 0.2
            ]
            out[f"{name}/{engine}"] = row
            print(name, engine, *(f"{k} {row[k]['within']}/{row[k]['n']} 最大 {row[k]['max']}" for k in versions), sep=" | ")
    (work / "line_start_engines_result.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"transcribe": transcribe, "score": score}[sys.argv[2]](Path(sys.argv[1]))
