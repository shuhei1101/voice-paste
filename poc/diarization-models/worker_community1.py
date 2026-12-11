"""pyannote community-1 の構成（exclusive / 非 exclusive × 話者数の指定なし / 2）で区間を出す。"""

import os

os.environ["PYANNOTE_METRICS_ENABLED"] = "0"

from pathlib import Path

from common import run

TOKEN_FILE = Path(os.environ["APPDATA"]) / "voice-paste" / "secrets" / "hf_token"


def load():
    import torch
    from pyannote.audio import Pipeline

    pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-community-1", token=TOKEN_FILE.read_text(encoding="utf-8").strip())
    pipeline.to(torch.device("cuda"))
    return pipeline


def make(exclusive: bool, num_speakers):
    def fn(pipeline, data):
        import torch

        kwargs = {} if num_speakers is None else {"num_speakers": num_speakers}
        out = pipeline({"waveform": torch.from_numpy(data).unsqueeze(0), "sample_rate": 16000}, **kwargs)
        ann = out.exclusive_speaker_diarization if exclusive else out.speaker_diarization
        return [(t.start, t.end, spk) for t, _, spk in ann.itertracks(yield_label=True)]

    return fn


run("community-1", load, {
    "exclusive": make(True, None),
    "non_exclusive": make(False, None),
    "exclusive_num2": make(True, 2),
    "non_exclusive_num2": make(False, 2),
})
