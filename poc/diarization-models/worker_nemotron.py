"""Nemotron-3-Diarization を transformers 経由で読み込み、extract_speaker_dict の区間を出す。"""

import os
from pathlib import Path

from common import run

TOKEN_FILE = Path(os.environ["APPDATA"]) / "voice-paste" / "secrets" / "hf_token"
MODEL_ID = "nvidia/Nemotron-3-Diarization"


def load():
    from transformers import AutoModelForAudioFrameClassification, AutoProcessor

    token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    processor = AutoProcessor.from_pretrained(MODEL_ID, token=token)
    model = AutoModelForAudioFrameClassification.from_pretrained(MODEL_ID, token=token).to("cuda").eval()
    return processor, model


def make(threshold: float):
    def fn(loaded, data):
        import torch

        processor, model = loaded
        inputs = processor(data, sampling_rate=16000).to(model.device, dtype=model.dtype)
        with torch.inference_mode():
            logits = model(**inputs).logits
        segments = processor.extract_speaker_dict(logits, inputs.attention_mask, threshold=threshold)[0]
        return [(s["Start"], s["End"], s["Speaker"]) for s in segments]

    return fn


run("nemotron", load, {"threshold_0.5": make(0.5)})
