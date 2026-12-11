"""result.json の区切りと文字を正解で採点し直す（音声 2 の正解は実行の後に作ったため）。

機構を外した区切り（話者分離なし・VAD なし）でも採点し、確認が機構の失敗で落ちることを確かめる。
使用方法: python evaluate.py {作業フォルダ}
"""

import json
import sys
from pathlib import Path

from run_poc import Chunk, cer, evaluate_structure, split

work = Path(sys.argv[1])
report = json.loads((work / "result.json").read_text(encoding="utf-8"))
out = {}
for name, entry in report["audios"].items():
    truth = json.loads((work / f"{name}_truth.json").read_text(encoding="utf-8"))
    chunks = [Chunk(start=s, end=e, speaker=spk, reason=r) for s, e, spk, r in entry["chunks"]]
    segments = entry["diarization_segments"]
    silences = entry["vad_silences"]
    one_speaker = [[s, e, "SPEAKER_00"] for s, e, _ in segments]
    out[name] = {
        "structure": evaluate_structure(chunks, truth),
        # 対照: 話者分離を外す（全区間を 1 人にする）と入れ替わりは 0 になるはず
        "control_no_diarization": evaluate_structure(split(truth["duration"], one_speaker, silences), truth),
        # 対照: VAD を外すと、話者の入れ替わりと重ならない無音の改行は落ちるはず
        "control_no_vad": evaluate_structure(split(truth["duration"], segments, []), truth),
        "cer": {
            engine: {
                "whole": round(cer(truth["reference"], r["whole_text"]), 4),
                "split": round(cer(truth["reference"], r["split_text"]), 4),
            }
            for engine, r in entry["engines"].items()
        },
    }
(work / "evaluation.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(out, ensure_ascii=False, indent=1))
