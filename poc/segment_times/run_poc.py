"""PoC: faster-whisper・OpenAI API・区切った音声が、区間の始まりの時刻を返却するかと、そのずれを測る。

使い方: python run_poc.py {作業フォルダ}
作業フォルダには make_dialogue.py が書き出した audio1.wav・audio1_truth.json を置く。
結果は作業フォルダの result.json に書き出す。
"""

from __future__ import annotations

import json
import sys
import time
import wave
from pathlib import Path

import httpx
import numpy as np

from voice_paste.features.transcription.splitter import find_silences, plan_pieces
from voice_paste.integrations.vad.adapter import VAD_WINDOW, StreamingVad, load_vad_session

RATE = 16000
LONG_REPEAT = 3
"""長い音声で音声 1 をつなぐ回数。"""
LONG_GAP_SEC = 0.5
"""長い音声でつなぐ間の無音。"""
MIN_SILENCE_SEC = 1.0
"""改行する無音の長さ（config/defaults.yaml の line_breaks.min_silence_sec の既定）。"""
TOLERANCE_SEC = 1.0
"""成功条件の、正解の発話の始まりとの差の上限。"""
OPENAI_URL = "https://api.openai.com/v1/audio/transcriptions"
WHISPER_OPTIONS = {
    "language": "ja",
    "beam_size": 10,
    "best_of": 5,
    "temperature": 0.0,
    "vad_filter": True,
    "vad_parameters": {"threshold": 0.5, "min_speech_duration_ms": 250, "min_silence_duration_ms": 2000},
    "condition_on_previous_text": False,
    "no_speech_threshold": 0.6,
}
"""本番の既定（LocalWhisperSettings の既定値）と同じ faster-whisper の引数。"""


def read_wave(path: Path) -> np.ndarray:
    """16 bit の WAV のサンプルを読む。"""
    with wave.open(str(path), "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def write_wave(path: Path, data: np.ndarray) -> None:
    """16 kHz・モノラル・16 bit の WAV を書く。"""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.astype(np.int16).tobytes())


def make_long(work: Path) -> None:
    """音声 1 を 0.5 秒の無音を挟んで 3 回つなぎ、正解の時刻をつないだ位置の分ずらす。"""
    data = read_wave(work / "audio1.wav")
    truth = json.loads((work / "audio1_truth.json").read_text(encoding="utf-8"))
    gap = np.zeros(int(LONG_GAP_SEC * RATE), dtype=np.int16)
    parts: list[np.ndarray] = []
    utterances: list[dict] = []
    for i in range(LONG_REPEAT):
        offset = i * (len(data) + len(gap)) / RATE
        utterances += [
            {**u, "start": round(u["start"] + offset, 3), "end": round(u["end"] + offset, 3)}
            for u in truth["utterances"]
        ]
        parts += [data, gap] if i + 1 < LONG_REPEAT else [data]
    write_wave(work / "long.wav", np.concatenate(parts))
    (work / "long_truth.json").write_text(
        json.dumps({"utterances": utterances}, ensure_ascii=False, indent=1), encoding="utf-8"
    )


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


def run_whisper(model, path: Path) -> tuple[list[dict], float]:
    """本番の既定の引数で起こし、区間の始まりと文字を返す。"""
    started = time.perf_counter()
    segments, _ = model.transcribe(str(path), **WHISPER_OPTIONS)
    result = [{"start": round(s.start, 3), "text": s.text.strip()} for s in segments]
    return result, round(time.perf_counter() - started, 1)


def run_openai(key: str, path: Path, model: str, response_format: str) -> dict:
    """OpenAI API へ 1 回送信し、文字と、返却されれば区間の始まりを返す。"""
    form: dict = {"model": model, "response_format": response_format}
    # 本番の build_form と同じ言語の指定（gpt-transcribe は languages[]、それ以外は language）
    if model.startswith("gpt-transcribe"):
        form["languages[]"] = "ja"
    else:
        form["language"] = "ja"
    # verbose_json のとき: 区間の時刻を求める
    if response_format == "verbose_json":
        form["timestamp_granularities[]"] = "segment"
    started = time.perf_counter()
    response = httpx.post(
        OPENAI_URL,
        headers={"Authorization": f"Bearer {key}"},
        data=form,
        files={"file": (path.name, path.read_bytes())},
        timeout=600,
    )
    elapsed = round(time.perf_counter() - started, 1)
    # 断られた: 状態と理由を記録する（形式に対応していないモデルの確認に使う）
    if response.status_code != 200:
        return {"status": response.status_code, "error": response.text[:500], "elapsed": elapsed}
    body = response.json()
    segments = [
        {"start": round(s["start"], 3), "text": s["text"].strip()} for s in body.get("segments") or []
    ]
    return {
        "status": 200,
        "text": body["text"].strip(),
        "segments": segments,
        "keys": sorted(body),
        "usage": body.get("usage"),
        "elapsed": elapsed,
    }


def run_split(model, path: Path, work: Path) -> list[dict]:
    """本番の splitter（改行の経路）で区切り、区切った音声ごとに faster-whisper で起こす。

    行の始まりの候補を 2 つ記録する: 区切った位置そのまま / 区切った位置 + 音声の中の最初の区間の始まり。
    """
    # 1. 本番と同じ Silero VAD で窓ごとの確率を求め、改行する長さ以上の無音から区切りを決める
    samples = read_wave(path).astype(np.float32) / 32768
    detect = StreamingVad(load_vad_session())
    probabilities = [
        detect(samples[offset : offset + VAD_WINDOW])
        for offset in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW)
    ]
    silences = find_silences(probabilities, MIN_SILENCE_SEC)
    plans = plan_pieces(samples.size / RATE, None, silences)

    # 2. 区切った音声ごとに起こし、2 つの候補の時刻を記録する
    pieces_dir = work / f"{path.stem}_pieces"
    pieces_dir.mkdir(exist_ok=True)
    lines = []
    for index, plan in enumerate(plans):
        piece = pieces_dir / f"piece_{index:03d}.wav"
        write_wave(piece, samples[round(plan.start * RATE) : round(plan.end * RATE)] * 32767)
        segments, _ = model.transcribe(str(piece), **WHISPER_OPTIONS)
        segments = list(segments)
        text = "".join(s.text.strip() for s in segments)
        inner = segments[0].start if segments else 0.0
        lines.append(
            {
                "cut_start": round(plan.start, 3),
                "cut_plus_inner": round(plan.start + inner, 3),
                "starts_line": plan.starts_line,
                "text": text,
            }
        )
    return lines


def rerun_whisper(work: Path) -> None:
    """result.json の faster-whisper と区切った音声の結果だけを測り直す（OpenAI API は送信し直さない）。"""
    from faster_whisper import WhisperModel

    model = WhisperModel("large-v3", device="cuda", compute_type="float16")
    result = json.loads((work / "result.json").read_text(encoding="utf-8"))
    for name in ("audio1", "long"):
        path = work / f"{name}.wav"
        segments, elapsed = run_whisper(model, path)
        result[name]["local_whisper"] = {"elapsed": elapsed, "segments": segments}
        result[name]["split"] = {"lines": run_split(model, path, work)}
        (work / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(name, "done", flush=True)


def main() -> None:
    """音声 1 と長い音声で、3 つの方式の区間の時刻を測って result.json に書き出す。"""
    from faster_whisper import WhisperModel

    work = Path(sys.argv[1])
    make_long(work)
    key = (Path.home() / ".config/voice-paste/secrets/openai_api_key").read_text().strip()
    model = WhisperModel("large-v3", device="cuda", compute_type="float16")
    result: dict = {}
    for name in ("audio1", "long"):
        path = work / f"{name}.wav"
        truth = json.loads((work / f"{name}_truth.json").read_text(encoding="utf-8"))["utterances"]
        entry: dict = {"duration": round(read_wave(path).size / RATE, 3)}

        # 1. faster-whisper（ローカルの Whisper のエンジン）
        segments, elapsed = run_whisper(model, path)
        entry["local_whisper"] = {
            "elapsed": elapsed,
            "segments": segments,
            "eval": evaluate(segments, truth),
        }

        # 2. OpenAI API: 既定のモデル gpt-transcribe と whisper-1 を、json（揺れを見るため 2 回）と verbose_json で送信する
        for openai_model in ("gpt-transcribe", "whisper-1"):
            runs = {
                "json_1": run_openai(key, path, openai_model, "json"),
                "json_2": run_openai(key, path, openai_model, "json"),
                "verbose_json": run_openai(key, path, openai_model, "verbose_json"),
            }
            verbose = runs["verbose_json"]
            summary = {
                "json_stable": runs["json_1"].get("text") == runs["json_2"].get("text"),
                "verbose_matches_json": verbose.get("text")
                in (runs["json_1"].get("text"), runs["json_2"].get("text")),
                "returns_segments": bool(verbose.get("segments")),
            }
            # 区間を返却した: 時刻のずれを測る
            if verbose.get("segments"):
                summary["eval"] = evaluate(verbose["segments"], truth)
            entry[f"openai_{openai_model}"] = {"runs": runs, "summary": summary}

        # 3. 区切った音声（話者分離・改行の経路）
        lines = run_split(model, path, work)
        entry["split"] = {
            "lines": lines,
            "eval_cut_start": evaluate(
                [{"start": line["cut_start"], "text": line["text"]} for line in lines], truth
            ),
            "eval_cut_plus_inner": evaluate(
                [{"start": line["cut_plus_inner"], "text": line["text"]} for line in lines], truth
            ),
        }
        result[name] = entry
        (work / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        print(name, "done", flush=True)


if __name__ == "__main__":
    # --whisper-only: faster-whisper と区切った音声だけを測り直す
    if "--whisper-only" in sys.argv:
        rerun_whisper(Path(sys.argv[1]))
    else:
        main()
