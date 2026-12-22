"""PoC: 検証の音声と正解を作成する。

使い方: python make_audio.py {#376 の作業フォルダ} {作業フォルダ}
- dialogue: #376 の 2 人の会話（そのまま）
- clean / mix_{SIR}: 話者 A の発話だけの音声と、話者 B の発話を SIR dB で重ねた音声
- enroll: 話者 A の登録音声（clean・mix に使用しない発話）
- filler: フィラーと言い直しを含む合成音声（OpenAI の音声合成）
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

RATE = 16000
GAP_SEC = 0.6
TRIM_LEVEL = 300
SIRS = (5, 0, -5)
ENROLL = (0, 3)
"""登録音声にする話者 A の発話の番号（合計 約 10 秒）。"""

# (フィラーを含む台本, フィラーと言い直しを除いた正解, 台本のうち言い直しだけを残した正解)
FILLERS: list[tuple[str, str, str]] = [
    ("えーと、明日の会議は十時から始めます。", "明日の会議は十時から始めます。", ""),
    ("あのー、資料の場所を教えてもらえますか。", "資料の場所を教えてもらえますか。", ""),
    ("今日は、えー、三つのことを説明します。", "今日は三つのことを説明します。", ""),
    ("うーん、少し考える時間をください。", "少し考える時間をください。", ""),
    ("えーと、まず画面を開いて、あのー、右上のボタンを押します。", "まず画面を開いて、右上のボタンを押します。", ""),
    ("この機能は、えーと、来月に公開する予定です。", "この機能は来月に公開する予定です。", ""),
    ("えー、本日はお集まりいただきありがとうございます。", "本日はお集まりいただきありがとうございます。", ""),
    ("駅から、あのー、歩いて五分くらいです。", "駅から歩いて五分くらいです。", ""),
    ("うーん、その案は難しいと思います。", "その案は難しいと思います。", ""),
    ("えーと、電車が、えー、遅れているみたいです。", "電車が遅れているみたいです。", ""),
    ("あのー、すみません、もう一度お願いします。", "すみません、もう一度お願いします。", ""),
    ("予算は、えーと、五十万円です。", "予算は五十万円です。", ""),
    ("えー、次のページをご覧ください。", "次のページをご覧ください。", ""),
    ("昨日、あのー、新しい机が届きました。", "昨日、新しい机が届きました。", ""),
    ("えーと、パスワードを忘れてしまいました。", "パスワードを忘れてしまいました。", ""),
    ("写真は、うーん、二枚目が良いですね。", "写真は二枚目が良いですね。", ""),
    ("会議は火曜日、いや、水曜日に変更します。", "会議は水曜日に変更します。", "会議は火曜日、いや、水曜日に変更します。"),
    ("参加者は五人、じゃなくて、六人です。", "参加者は六人です。", "参加者は五人、じゃなくて、六人です。"),
    ("えーと、メールを、あのー、午後に送ります。", "メールを午後に送ります。", ""),
    ("えー、以上で説明を終わります。", "以上で説明を終わります。", ""),
]
VOICES = ("nova", "onyx")


def read(path: Path) -> np.ndarray:
    """16 kHz・16 bit の WAV を読む。"""
    with wave.open(str(path), "rb") as r:
        assert r.getframerate() == RATE
        return np.frombuffer(r.readframes(r.getnframes()), dtype=np.int16)


def write(path: Path, samples: np.ndarray) -> None:
    """16 kHz・16 bit の WAV を書き出す。"""
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.clip(samples, -32768, 32767).astype(np.int16).tobytes())


def join(parts: list[tuple[np.ndarray, dict]]) -> tuple[np.ndarray, list[dict]]:
    """発話を GAP_SEC の無音を挟んでつなぎ、発話ごとの始まりと終わりを記録する。"""
    silence = np.zeros(int(GAP_SEC * RATE), dtype=np.int16)
    out, truth, position = [silence], [], silence.size
    for samples, row in parts:
        truth.append({**row, "start": round(position / RATE, 3), "end": round((position + samples.size) / RATE, 3)})
        out += [samples, silence]
        position += samples.size + silence.size
    return np.concatenate(out), truth


def save(work: Path, name: str, samples: np.ndarray, truth: list[dict]) -> None:
    """音声と正解を書き出す。"""
    write(work / f"{name}.wav", samples)
    (work / f"{name}_truth.json").write_text(
        json.dumps({"utterances": truth}, ensure_ascii=False, indent=1), encoding="utf-8"
    )


def synth(item: tuple[int, str]) -> np.ndarray:
    """1 文を合成し、前後の無音を除く。"""
    index, text = item
    key = (Path.home() / ".config/voice-paste/secrets/openai_api_key").read_text().strip()
    response = httpx.post(
        "https://api.openai.com/v1/audio/speech",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "gpt-4o-mini-tts",
            "voice": VOICES[index % 2],
            "input": text,
            "instructions": "考えながら話す自然な会話の口調で、「えーと」「あのー」「うーん」も省略せずに全て読み上げる。",
            "response_format": "pcm",
        },
        timeout=120,
    )
    response.raise_for_status()
    converted = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "-",
         "-ar", str(RATE), "-f", "s16le", "-"],
        input=response.content, capture_output=True, check=True,
    ).stdout
    samples = np.frombuffer(converted, dtype=np.int16)
    loud = np.flatnonzero(np.abs(samples.astype(np.int32)) > TRIM_LEVEL)
    return samples[loud[0] : loud[-1] + 1]


def rms(samples: np.ndarray) -> float:
    """音量の二乗平均平方根。"""
    return float(np.sqrt(np.mean(samples.astype(np.float64) ** 2)))


def main() -> None:
    """会話・重ねた音声・登録音声・フィラーの音声を書き出す。"""
    source, work = Path(sys.argv[1]), Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(source / "audio1.wav", work / "dialogue.wav")
    shutil.copy(source / "audio1_truth.json", work / "dialogue_truth.json")
    full = read(source / "audio1.wav")
    rows = json.loads((source / "audio1_truth.json").read_text(encoding="utf-8"))["utterances"]
    cut = [full[int(r["start"] * RATE) : int(r["end"] * RATE)] for r in rows]

    # 1. 話者 A の発話（登録音声の分を除く）と、同じ長さに繰り返した話者 B の発話を並べる
    targets = [i for i, r in enumerate(rows) if r["speaker"] == "A" and i not in ENROLL]
    others = [i for i, r in enumerate(rows) if r["speaker"] == "B"]
    write(work / "enroll.wav", np.concatenate([cut[i] for i in ENROLL]))
    noise = [np.resize(cut[others[k % len(others)]], cut[i].size) for k, i in enumerate(targets)]
    clean, truth = join([(cut[i], {"text": rows[i]["text"]}) for i in targets])
    save(work, "clean", clean, truth)
    for sir in SIRS:
        parts = [
            (cut[i] + n * (rms(cut[i]) / rms(n) / 10 ** (sir / 20)), {"text": rows[i]["text"]})
            for i, n in zip(targets, noise, strict=True)
        ]
        peak = max(float(np.abs(p).max()) for p, _ in parts)
        scale = min(1.0, 32000 / peak)
        mixed, truth = join([((p * scale).astype(np.int16), row) for p, row in parts])
        save(work, f"mix_{sir}", mixed, truth)

    # 2. フィラーの音声を合成する
    if not (work / "filler.wav").exists():
        with ThreadPoolExecutor(5) as pool:
            spoken = list(pool.map(synth, [(i, row[0]) for i, row in enumerate(FILLERS)]))
        parts = [
            (s, {"text": row[0], "intended": row[1], "repair": bool(row[2])})
            for s, row in zip(spoken, FILLERS, strict=True)
        ]
        save(work, "filler", *join(parts))
    for path in sorted(work.glob("*.wav")):
        print(path.name, round(read(path).size / RATE, 1), "秒")


if __name__ == "__main__":
    main()
