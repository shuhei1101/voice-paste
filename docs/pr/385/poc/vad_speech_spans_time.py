"""本番の StreamingVad で音声全体の話し声の確率を求める時間を測る。"""
import sys, time, wave
import numpy as np
from voice_paste.integrations.vad.adapter import StreamingVad, load_vad_session, VAD_WINDOW

session = load_vad_session()
for path in sys.argv[1:]:
    with wave.open(path, "rb") as w:
        rate = w.getframerate()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    assert rate == 16000, rate
    for trial in range(3):
        detect = StreamingVad(session)
        started = time.perf_counter()
        probs = [detect(samples[o:o + VAD_WINDOW]) for o in range(0, samples.size - VAD_WINDOW + 1, VAD_WINDOW)]
        elapsed = time.perf_counter() - started
        print(f"{path} {samples.size/16000:.1f}s windows={len(probs)} trial={trial} elapsed={elapsed:.2f}s", flush=True)
