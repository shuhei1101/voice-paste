"""正解の相づちの時刻を確かめるため、候補の出力と独立に、区間を切り出して faster-whisper で文字にする。"""
import sys, wave
import numpy as np
from faster_whisper import WhisperModel

w = wave.open(sys.argv[1]); d = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
model = WhisperModel("large-v3", device="cuda", compute_type="float16")
for a, b in ((2.0, 3.05), (2.0, 3.5), (3.05, 3.5), (3.5, 4.25), (3.05, 4.25), (4.35, 6.0), (15.0, 16.35), (16.35, 17.15), (17.25, 19.0)):
    segs, _ = model.transcribe(d[int(a * 16000):int(b * 16000)], language="ja", vad_filter=False, condition_on_previous_text=False)
    print(f"{a:5.2f}-{b:5.2f}: {''.join(s.text for s in segs)}", flush=True)
