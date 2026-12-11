"""Streaming Sortformer v2.1 を nemo-toolkit で読み込み、既定の後処理で diarize() の区間を出す。"""

from common import run


def load():
    from nemo.collections.asr.models import SortformerEncLabelModel

    model = SortformerEncLabelModel.from_pretrained("nvidia/diar_streaming_sortformer_4spk-v2.1", map_location="cuda")
    model.eval()
    m = model.sortformer_modules
    # モデルカードの最大の精度の設定（遅延 30.4 秒）
    m.chunk_len, m.chunk_right_context, m.fifo_len = 340, 40, 40
    m.spkcache_update_period, m.spkcache_len = 300, 188
    m._check_streaming_parameters()
    return model


def fn(model, data):
    lines = model.diarize(audio=[data], sample_rate=16000, batch_size=1, verbose=False)
    return [(float(b), float(e), spk) for b, e, spk in (line.split() for line in lines[0])]


run("sortformer-v2.1", load, {"default_postprocessing": fn})
