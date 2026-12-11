"""音声 2 の正解の時刻を付けるため、faster-whisper の単語ごとの時刻を書き出す（正解の文字と話者は中身から手で付ける）。"""

import json
import sys

from faster_whisper import WhisperModel

model = WhisperModel("large-v3", device="cuda", compute_type="float16")
segments, _ = model.transcribe(sys.argv[1], language="ja", word_timestamps=True, vad_filter=False, beam_size=5)
words = [[round(w.start, 2), round(w.end, 2), w.word] for s in segments for w in s.words]
print(json.dumps(words, ensure_ascii=False))
