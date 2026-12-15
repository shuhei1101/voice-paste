"""音声 1: 音声合成の 2 つの声で、話者の入れ替わりと無音の位置が分かっている会話を作る。

出力: audio1.wav（16 kHz・モノラル・16 bit）と audio1_truth.json（発話ごとの話者・時刻・文、話者の入れ替わりの時刻、1 秒以上の無音の区間）。
"""

from __future__ import annotations

import json
import subprocess
import sys
import wave
from pathlib import Path

import httpx
import numpy as np

RATE = 16000
CHANGE_GAP = 0.4
"""話者が入れ替わるときの間（1 秒未満なので無音による改行は期待しない）。"""
PAUSE_GAP = 1.4
"""同じ話者が続けるときの無音（1 秒以上なので改行を期待する）。"""
EDGE_SILENCE = 0.5
"""音声の先頭と末尾の無音。"""
TRIM_LEVEL = 300
"""合成した発話の前後の無音を削る振幅の閾値。"""

VOICES = {"A": "nova", "B": "onyx"}

LINES: list[tuple[str, str]] = [
    ("A", "おはようございます。今日は来月の展示会の準備について話し合いたいと思います。"),
    ("B", "おはようございます。よろしくお願いします。まず会場の予約は済んでいますか。"),
    ("A", "はい、先週のうちに予約しました。ブースは入口から二番目の場所です。"),
    ("A", "広さは前回より少し大きくなって、机を四つ並べられます。"),
    ("B", "それは良かったです。人が集まりやすい場所ですね。"),
    ("B", "では展示する製品を決めましょう。新しい録音の機能は見せたいです。"),
    ("A", "賛成です。音声を文字に起こすところを、その場で実演できると分かりやすいと思います。"),
    ("B", "実演用のノートパソコンは何台用意できますか。"),
    ("A", "今あるのは二台です。もう一台を経理の部署から借りられるか聞いてみます。"),
    ("B", "お願いします。それからマイクも予備を持っていきましょう。"),
    ("B", "会場は騒がしいので、口元に近づけて使える小さいマイクが良いと思います。"),
    ("A", "分かりました。三本注文しておきます。届くのは来週の水曜日です。"),
    ("B", "次に配布する資料ですが、印刷は何部にしますか。"),
    ("A", "前回は三百部で、二日目の午後には無くなりました。"),
    ("A", "今回は五百部にして、足りなければ説明用の画面に案内を出すことにしませんか。"),
    ("B", "そうしましょう。資料の原稿は誰がまとめますか。"),
    ("A", "原稿は私が書きます。金曜日までに下書きを共有します。"),
    ("B", "ありがとうございます。私は図と写真を集めておきます。"),
    ("B", "製品の写真は撮り直したほうが良さそうです。今のものは画面が古いので。"),
    ("A", "確かにそうですね。撮影の場所は会議室を使えますか。"),
    ("B", "木曜日の午後なら空いています。予約を入れておきます。"),
    ("A", "助かります。当日の担当の割り振りも決めておきたいです。"),
    ("A", "午前と午後で二人ずつ交代にすると、休憩も取りやすいと思います。"),
    ("B", "良いですね。初日の午前は私と田中さんが入ります。"),
    ("A", "では初日の午後は私と佐藤さんにします。二日目は逆にしましょう。"),
    ("B", "分かりました。来場者の連絡先はどうやって集めますか。"),
    ("A", "受付で名刺を頂いて、後でまとめて入力する予定です。"),
    ("A", "ただ入力に時間がかかるので、読み取りのアプリを試してみたいです。"),
    ("B", "それなら来週までに試して、使えそうか教えてください。"),
    ("B", "うまく読めないときのために、紙の記入用紙も用意しておきます。"),
    ("A", "お願いします。最後に予算の確認をさせてください。"),
    ("B", "全体で五十万円の予定でしたね。今のところどのくらい使いましたか。"),
    ("A", "会場の費用が三十万円で、マイクと印刷を合わせると四十二万円ほどです。"),
    ("A", "残りは八万円なので、交通費と飲み物の分は足りると思います。"),
    ("B", "分かりました。もし足りなくなったら、早めに相談してください。"),
    ("A", "はい。では今日決めたことを議事録にまとめて、午後に送ります。"),
    ("B", "ありがとうございます。来週の月曜日にもう一度集まりましょう。"),
    ("A", "そうしましょう。お疲れさまでした。"),
]


def synth(voice: str, text: str, out: Path) -> np.ndarray:
    """1 発話を OpenAI の音声合成（24 kHz の PCM）で合成し、16 kHz にして前後の無音を削ったサンプルを返す。

    #376 の Windows の音声合成は WSL から呼べなかったため、同じ台本を OpenAI の音声合成で作る。
    """
    key = (Path.home() / ".config/voice-paste/secrets/openai_api_key").read_text().strip()
    response = httpx.post(
        "https://api.openai.com/v1/audio/speech",
        headers={"Authorization": f"Bearer {key}"},
        json={"model": "gpt-4o-mini-tts", "voice": voice, "input": text, "response_format": "pcm"},
        timeout=120,
    )
    response.raise_for_status()
    raw = out.with_suffix(".pcm")
    raw.write_bytes(response.content)
    subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", str(raw),
         "-ar", str(RATE), "-ac", "1", "-sample_fmt", "s16", str(out)],
        check=True,
    )
    with wave.open(str(out), "rb") as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    loud = np.flatnonzero(np.abs(data) > TRIM_LEVEL)
    return data[loud[0] : loud[-1] + 1]


def main() -> None:
    """発話を合成して決めた間でつなぎ、WAV と正解を書き出す。"""
    out_dir = Path(sys.argv[1])
    tmp = out_dir / "utt"
    tmp.mkdir(parents=True, exist_ok=True)
    pieces = [np.zeros(int(EDGE_SILENCE * RATE), dtype=np.int16)]
    t = EDGE_SILENCE
    utterances, turns, silences = [], [], []
    for i, (spk, text) in enumerate(LINES):
        audio = synth(VOICES[spk], text, tmp / f"{i:02d}.wav")
        start = t
        t += len(audio) / RATE
        utterances.append({"speaker": spk, "start": round(start, 3), "end": round(t, 3), "text": text})
        pieces.append(audio)
        if i + 1 == len(LINES):
            break
        # 次の話者が変わるか: 変わるなら短い間（入れ替わり）、同じなら 1 秒以上の無音
        if LINES[i + 1][0] != spk:
            gap = CHANGE_GAP
            turns.append(round(t + gap / 2, 3))
        else:
            gap = PAUSE_GAP
            silences.append([round(t, 3), round(t + gap, 3)])
        pieces.append(np.zeros(int(gap * RATE), dtype=np.int16))
        t += gap
    pieces.append(np.zeros(int(EDGE_SILENCE * RATE), dtype=np.int16))
    data = np.concatenate(pieces)
    with wave.open(str(out_dir / "audio1.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(data.tobytes())
    truth = {
        "duration": round(len(data) / RATE, 3),
        "speakers": 2,
        "utterances": utterances,
        "turns": turns,
        "silences": silences,
        "reference": "".join(u["text"] for u in utterances),
    }
    (out_dir / "audio1_truth.json").write_text(
        json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(f"duration={truth['duration']}s turns={len(turns)} silences={len(silences)}")


if __name__ == "__main__":
    main()
