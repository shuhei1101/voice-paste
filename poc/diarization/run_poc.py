"""PoC の本体: 話者分離ワーカー（子プロセス）と Silero VAD で音声を区切り、3 つのエンジンで全体と区切りの両方を変換して比べる。

常駐アプリの venv（faster-whisper 入り）の Python で、作業ブランチの src を PYTHONPATH に入れて実行する。
使用方法: python run_poc.py {作業フォルダ} {音声の名前=WAV のパス} ...
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import tempfile
import time
import unicodedata
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from voice_paste.integrations.haas.settings import HaasSettings
from voice_paste.integrations.haas.transcriber import HaasTranscriber
from voice_paste.integrations.openai.credentials import read_openai_api_key
from voice_paste.integrations.openai.settings import OpenAISettings
from voice_paste.integrations.openai.transcriber import OpenAITranscriber
from voice_paste.integrations.vad.adapter import StreamingVad, load_vad_session
from voice_paste.integrations.whisper.client import WhisperWorkerClient
from voice_paste.integrations.whisper.settings import LocalWhisperSettings

RATE = 16000
VAD_WINDOW = 512
VAD_THRESHOLD = 0.5
MIN_SILENCE_SEC = 1.0
"""改行にする無音の長さ（成功条件の「1 秒以上の無音」）。"""
MIN_SEGMENT_SEC = 0.3
"""これより短い話者分離の区間では、話者の区切りを作らない。"""
MIN_CHUNK_SEC = 0.5
"""これより短い区切りは前の区切りへまとめる（OpenAI API は 0.1 秒未満の音声を 400 で断る）。"""
CHUNK_PAD_SEC = 0.2
"""区切った音声の前後に残す余白。"""
TURN_TOLERANCE_SEC = 0.6
"""正解の入れ替わりの時刻と区切りの時刻のずれの許容。"""
SILENCE_TOLERANCE_SEC = 0.2
"""正解の無音の区間の外へ区切りがずれてよい幅。"""
HAAS_PORT = 47824
SECRETS = Path(os.environ["APPDATA"]) / "voice-paste" / "secrets"
PUNCT = set("、。，．,.!?！？「」『』（）()・…ー- 　\n")


@dataclass
class Chunk:
    """区切った音声 1 つ。"""

    start: float
    end: float
    speaker: str
    reason: str
    """この区切りの前の区切りの理由（first・speaker・silence）。"""


class Count429(logging.Handler):
    """OpenAI の送信し直しのログから 429 の回数を数える。"""

    def __init__(self) -> None:
        super().__init__()
        self.count = 0

    def emit(self, record: logging.LogRecord) -> None:
        if "429" in record.getMessage():
            self.count += 1


def read_wave(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)


def write_wave(path: Path, data: np.ndarray) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())


def vad_silences(data: np.ndarray) -> list[tuple[float, float]]:
    """Silero VAD で、話し声の確率が閾値未満の窓が MIN_SILENCE_SEC 以上続く区間を返す。"""
    vad = StreamingVad(load_vad_session())
    samples = data.astype(np.float32) / 32768.0
    quiet = []
    for i in range(0, len(samples) - VAD_WINDOW + 1, VAD_WINDOW):
        quiet.append(vad(samples[i : i + VAD_WINDOW]) < VAD_THRESHOLD)
    silences, run_start = [], None
    for i, q in enumerate([*quiet, False]):
        if q and run_start is None:
            run_start = i
        elif not q and run_start is not None:
            s, e = run_start * VAD_WINDOW / RATE, i * VAD_WINDOW / RATE
            if e - s >= MIN_SILENCE_SEC:
                silences.append((s, e))
            run_start = None
    return silences


class DiarizationWorker:
    """話者分離ワーカーの子プロセスを起動し、JSON Lines でやり取りする。"""

    def __init__(self, python: Path, script: Path) -> None:
        started = time.perf_counter()
        self.process = subprocess.Popen(
            [str(python), "-u", str(script)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
        )
        self.ready = json.loads(self.process.stdout.readline())
        self.ready["spawn_to_ready_sec"] = round(time.perf_counter() - started, 2)

    def diarize(self, audio: Path) -> dict:
        self.process.stdin.write(json.dumps({"audio": str(audio)}) + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())

    def stop(self) -> None:
        self.process.stdin.close()
        self.process.wait(timeout=30)


def split(duration: float, segments: list, silences: list) -> list[Chunk]:
    """話者が変わる所と、1 秒以上の無音の中央で区切る。"""
    cuts: list[tuple[float, str]] = []
    # 1. 話者が変わる所: 前の区間の終わりと次の区間の始まりの中央（短すぎる区間では区切らない）
    turns = [s for s in segments if s[1] - s[0] >= MIN_SEGMENT_SEC]
    for prev, nxt in zip(turns, turns[1:]):
        if prev[2] != nxt[2]:
            cuts.append(((prev[1] + nxt[0]) / 2, "speaker"))
    # 2. 1 秒以上の無音の中央（話者の区切りと 0.5 秒以内なら話者の区切りに含める）
    for s, e in silences:
        mid = (s + e) / 2
        if all(abs(mid - c) > 0.5 for c, _ in cuts):
            cuts.append((mid, "silence"))
    cuts.sort()
    bounds = [(0.0, "first"), *cuts, (duration, "end")]
    chunks = []
    for (s, reason), (e, _) in zip(bounds, bounds[1:]):
        # 区切りの中で話者分離の区間と重なる長さが最大の話者を、その区切りの話者にする
        overlap: dict[str, float] = {}
        speech_start, speech_end = None, None
        for seg_s, seg_e, spk in segments:
            o = min(e, seg_e) - max(s, seg_s)
            if o > 0:
                overlap[spk] = overlap.get(spk, 0.0) + o
                speech_start = max(s, seg_s) if speech_start is None else min(speech_start, max(s, seg_s))
                speech_end = min(e, seg_e) if speech_end is None else max(speech_end, min(e, seg_e))
        # 話し声の無い区切り: 変換しない
        if not overlap:
            continue
        # 短すぎる区切り: 前の区切りへまとめる（エンジンが受けない長さを作らない）
        if chunks and speech_end - speech_start < MIN_CHUNK_SEC:
            chunks[-1].end = min(e, speech_end + CHUNK_PAD_SEC)
            continue
        chunks.append(Chunk(
            start=max(s, speech_start - CHUNK_PAD_SEC),
            end=min(e, speech_end + CHUNK_PAD_SEC),
            speaker=max(overlap, key=overlap.__getitem__),
            reason=reason,
        ))
    return chunks


def assemble(chunks: list[Chunk], texts: list[str]) -> str:
    """区切りごとに 1 行にし、話者が変わった行の頭に `話者A: ` を付ける。"""
    names: dict[str, str] = {}
    lines, previous = [], None
    for chunk, text in zip(chunks, texts):
        text = text.strip()
        if not text:
            continue
        label = names.setdefault(chunk.speaker, chr(ord("A") + len(names)))
        lines.append(f"話者{label}: {text}" if label != previous else text)
        previous = label
    return "\n".join(lines)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "\n".join(line.split(": ", 1)[1] if line.startswith("話者") and ": " in line else line for line in text.splitlines())
    return "".join(ch for ch in text if ch not in PUNCT)


def cer(reference: str, hypothesis: str) -> float:
    """正規化した文字の編集距離 / 正解の文字数。"""
    r, h = normalize(reference), normalize(hypothesis)
    previous = list(range(len(h) + 1))
    for i, rc in enumerate(r, 1):
        current = [i]
        for j, hc in enumerate(h, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (rc != hc)))
        previous = current
    return previous[-1] / max(len(r), 1)


def evaluate_structure(chunks: list[Chunk], truth: dict) -> dict:
    """正解の入れ替わり・無音に対して、区切りと話者の入れ替わりがどれだけ当たったか。"""
    labels = {c.speaker for c in chunks}
    turn_hits = 0
    for t in truth["turns"]:
        before = [c for c in chunks if c.end <= t + TURN_TOLERANCE_SEC]
        after = [c for c in chunks if c.start >= t - TURN_TOLERANCE_SEC]
        # 正解の時刻の前後で、隣り合う区切りの話者が違うか
        if before and after and before[-1] is not after[0] and before[-1].speaker != after[0].speaker:
            turn_hits += 1
    silence_hits = 0
    for s, e in truth["silences"]:
        boundaries = [c.start for c in chunks[1:]] + [c.end for c in chunks[:-1]]
        if any(s - SILENCE_TOLERANCE_SEC <= b <= e + SILENCE_TOLERANCE_SEC for b in boundaries):
            silence_hits += 1
    return {
        "speakers": len(labels),
        "turns": len(truth["turns"]),
        "turn_hits": turn_hits,
        "turn_recall": round(turn_hits / max(len(truth["turns"]), 1), 3),
        "silences": len(truth["silences"]),
        "silence_hits": silence_hits,
        "silence_recall": round(silence_hits / max(len(truth["silences"]), 1), 3),
    }


def run_engine(name: str, fn, audio: Path, chunks: list[Chunk], data: np.ndarray, tmp: Path, counter: Count429) -> dict:
    """全体を 1 回で変換したときと、区切って変換したときの文字と所要時間を測る。"""
    counter.count = 0
    begun = time.perf_counter()
    whole = "".join(fn(audio))
    whole_sec = time.perf_counter() - begun
    whole_429 = counter.count

    counter.count = 0
    texts = []
    begun = time.perf_counter()
    for i, c in enumerate(chunks):
        path = tmp / f"{audio.stem}_{name}_{i:03d}.wav"
        write_wave(path, data[int(c.start * RATE) : int(c.end * RATE)])
        texts.append("".join(fn(path)))
    split_sec = time.perf_counter() - begun
    return {
        "whole_text": whole,
        "whole_sec": round(whole_sec, 2),
        "whole_429": whole_429,
        "split_text": assemble(chunks, texts),
        "split_sec": round(split_sec, 2),
        "split_429": counter.count,
        "chunks": len(chunks),
    }


def main() -> None:
    work = Path(sys.argv[1])
    audios = {name: Path(path) for name, path in (arg.split("=", 1) for arg in sys.argv[2:])}
    tmp = Path(tempfile.mkdtemp(prefix="vp-poc-376-"))
    logging.basicConfig(level=logging.INFO, filename=work / "run_poc.log", encoding="utf-8")
    counter = Count429()
    logging.getLogger("voice_paste.integrations.openai").addHandler(counter)
    report: dict = {"audios": {}}

    # 1. 話者分離ワーカーを起動する（ローカルの Whisper のワーカーは、後で並べて動かす）
    worker = DiarizationWorker(work / "diar-venv" / "Scripts" / "python.exe", work / "diarize_worker.py")
    report["diarization_ready"] = worker.ready

    # 2. 3 つのエンジンを用意する
    whisper = WhisperWorkerClient(
        settings=LocalWhisperSettings(), ready_timeout_sec=300, log_dir=work / "log", stop_timeout_sec=10
    )
    begun = time.perf_counter()
    whisper.start()
    report["whisper_ready_sec"] = round(time.perf_counter() - begun, 2)
    haas = HaasTranscriber(port=HAAS_PORT, get_vocabulary=list, get_settings=HaasSettings)
    openai_settings = OpenAISettings()
    openai = OpenAITranscriber(
        settings=openai_settings, api_key=read_openai_api_key(SECRETS / "openai_api_key", os.environ)
    )
    report["openai_model"] = openai_settings.model
    engines = {"local_whisper": whisper.transcribe, "haas": haas.transcribe, "openai": openai.transcribe}

    for name, audio in audios.items():
        data = read_wave(audio)
        duration = len(data) / RATE
        entry: dict = {"path": str(audio), "duration_sec": round(duration, 2)}

        # 3. 区切る（話者分離 + VAD）
        result = worker.diarize(audio)
        entry["diarization"] = {k: result[k] for k in ("elapsed_sec", "vram_peak_mb")}
        entry["diarization_segments"] = result["segments"]
        begun = time.perf_counter()
        silences = vad_silences(data)
        entry["vad_sec"] = round(time.perf_counter() - begun, 2)
        entry["vad_silences"] = [[round(s, 2), round(e, 2)] for s, e in silences]
        chunks = split(duration, result["segments"], silences)
        entry["chunks"] = [[round(c.start, 2), round(c.end, 2), c.speaker, c.reason] for c in chunks]

        # 4. 正解があれば区切りを採点する
        truth_path = audio.with_name(f"{audio.stem}_truth.json")
        if not truth_path.exists():
            truth_path = work / f"{name}_truth.json"
        truth = json.loads(truth_path.read_text(encoding="utf-8")) if truth_path.exists() else None
        if truth:
            entry["structure"] = evaluate_structure(chunks, truth)

        # 5. エンジンごとに全体と区切りで変換する
        entry["engines"] = {}
        for engine_name, fn in engines.items():
            r = run_engine(engine_name, fn, audio, chunks, data, tmp, counter)
            if truth and truth.get("reference"):
                r["whole_cer"] = round(cer(truth["reference"], r["whole_text"]), 4)
                r["split_cer"] = round(cer(truth["reference"], r["split_text"]), 4)
            entry["engines"][engine_name] = r
            (work / "result.json").write_text(json.dumps(report | {"audios": report["audios"] | {name: entry}}, ensure_ascii=False, indent=1), encoding="utf-8")
        report["audios"][name] = entry

    # 6. ローカルの Whisper を動かしたまま話者分離ワーカーがもう 1 回動くか（並べて動かす確認）
    report["diarization_after_whisper"] = worker.diarize(next(iter(audios.values())))["elapsed_sec"]
    worker.stop()
    whisper.stop()
    (work / "result.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print("done")


if __name__ == "__main__":
    main()
