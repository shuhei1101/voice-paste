"""PoC: CUDA グラフの記録中の自動のガベージコレクションによる異常終了の再現と、案 A の効果の測定。

使い方（haas_server の環境の python で実行する）:
  verify.py prepare {音声のフォルダ} {haas_server.log} {作業フォルダ}
  verify.py repro {作業フォルダ} {経路 plain|vocab|time} {回避 none|pause|freeze} {回数}
  verify.py long {作業フォルダ} {none|pause|collect|freeze|capture} {plain|vocab} {要求の数} {繰り返し} {出力の名前}
  verify.py speaker {作業フォルダ}
"""

import contextlib, ctypes, faulthandler, gc, hashlib, json, os, re, sys, threading, time, weakref
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "haas_server/src"))
RATE = 16_000
NEVER = 10**9
WORDS = {"Claude": ["クロード"], "Haas": ["ハース"], "PyTorch": ["パイトーチ"]}


def prepare(folder, log, work):
    """録音をつないだ音声と、ログの要求の長さを、作業フォルダへ保存する（リポジトリには入れない）。"""
    from haas_server.audio import decode_audio

    parts = [decode_audio(p.read_bytes()) for p in sorted(Path(folder).rglob("*.webm"))]
    speech = np.concatenate(parts).astype(np.float32)
    pattern = re.compile(r"2026-12-29 (\S+?),.*音声 ([\d.]+) 秒・")
    rows = [m for line in Path(log).open(encoding="utf-8") if (m := pattern.match(line))]
    lengths = [float(m[2]) for m in rows if "00:36" <= m[1] < "00:43"]
    np.save(f"{work}/speech.npy", speech)
    Path(f"{work}/lengths.json").write_text(json.dumps(lengths))
    print(f"音声 {len(speech) / RATE:.0f} 秒・要求 {len(lengths)} 件・合計 {sum(lengths):.0f} 秒")


class Watch:
    """グラフの記録の回数・記録中の回収・メモリプールの残存を記録し、必要なら記録中に回収を発生させる。"""

    def __init__(self):
        self.pools, self.captures, self.collected = [], 0, []
        self.capturing = self.armed = False
        self.at_start = self.at_end = 0
        self.only_capture = False
        self.collect_sec = []

    def alive(self):
        return sum(ref() is not None for ref in self.pools)

    def install(self):
        import haas_asr  # noqa: F401  _full_graph_compile をプールで囲む
        from nemo.collections.asr.parts.submodules.transducer_decoding import tdt_label_looping as tdt

        cls = tdt.GreedyBatchedTDTLabelLoopingComputer
        compile_graph, before = cls._full_graph_compile, cls._before_outer_loop
        watch = self

        def compile_watched(self):
            with paused_gc() if watch.only_capture else contextlib.nullcontext():
                compile_graph(self)
            watch.capturing = False
            watch.at_end = watch.alive()
            watch.pools.append(weakref.ref(self.full_graph.haas_asr_memory_pool))

        def before_watched(self):
            # ウォームアップと区別するため、CUDA の記録中かで判定する
            import torch

            if not watch.capturing and torch.cuda.is_current_stream_capturing():
                watch.capturing = True
                watch.captures += 1
                watch.at_start = watch.alive()
                if watch.armed:
                    print(f"記録の開始: 残っているプール {watch.at_start}・自動の回収 {gc.isenabled()}", flush=True)
                    gc.set_threshold(1, 1, 1)
            before(self)

        cls._full_graph_compile, cls._before_outer_loop = compile_watched, before_watched
        gc.callbacks.append(self.on_gc)

    def on_gc(self, phase, info):
        if self.capturing and phase == "start":
            self.collected.append(info["generation"])
            if self.armed:
                print(f"記録中の回収: 世代 {info['generation']}", flush=True)


@contextlib.contextmanager
def paused_gc():
    """案 A: 囲んだ間、自動のガベージコレクションを止め、終了後（例外の場合も）に元へ戻す。"""
    enabled = gc.isenabled()
    gc.disable()
    try:
        yield
    finally:
        if enabled:
            gc.enable()


def load(guard):
    from haas_server.main import load_engine, parse_args

    engine = load_engine(parse_args(["0"]))
    watch = Watch()
    watch.install()
    # pause: 案 A / collect: 案 A + 要求の終了後の回収 / freeze: collect + 読み込み後の gc.freeze / capture: 案 B
    watch.only_capture = guard == "capture"
    wrap = paused_gc if guard in {"pause", "collect", "freeze"} else contextlib.nullcontext
    if guard == "freeze":
        gc.collect()
        gc.freeze()

    def transcribe(*args):
        with wrap():
            return engine.transcribe_chunks(*args)

    def timed(*args):
        with wrap():
            try:
                return engine.time_chunks(*args)
            finally:
                if guard in {"collect", "freeze"}:
                    started = time.perf_counter()
                    gc.collect()
                    watch.collect_sec.append(time.perf_counter() - started)

    return engine, watch, transcribe, timed


def repro(work, path, guard, count):
    from haas_server.app import TranscribeOptions

    engine, watch, transcribe, timed = load(guard)
    options = TranscribeOptions()
    speech = np.load(f"{work}/speech.npy")
    chunk = [speech[: RATE * 8]]
    vocabulary = engine.build_vocabulary(WORDS, options.alpha) if path == "vocab" else None
    ok = 0
    for number in range(int(count)):
        # 不要になる復号のオブジェクトを若い世代に残すため、準備の間は回収を発生させず、回避策も適用しない
        gc.set_threshold(NEVER)
        watch.armed = False
        engine.time_chunks(chunk, None, options)
        if path == "time":
            engine.transcribe_chunks(chunk, None, None, options)
        captures, watch.collected = watch.captures, []
        watch.armed = True
        if path == "time":
            timed(chunk, None, options)
        else:
            transcribe(chunk, vocabulary, None, options)
        watch.armed = False
        good = watch.captures > captures and watch.at_start > 0 and watch.at_end >= watch.at_start and not watch.collected
        ok += good
        print(f"{number + 1}: 記録 {watch.captures - captures}・プール 開始 {watch.at_start} 終了 {watch.at_end}"
              f"・記録中の回収 {len(watch.collected)}・{'合格' if good else '不合格'}", flush=True)
    print(f"完了: 合格 {ok}/{count}", flush=True)


def long(work, guard, kind, requests, repeat, name):
    import torch
    from haas_server.app import TranscribeOptions

    engine, watch, transcribe, timed = load(guard)
    options = TranscribeOptions()
    speech = np.load(f"{work}/speech.npy")
    lengths = json.loads(Path(f"{work}/lengths.json").read_text())
    order = [lengths[i % len(lengths)] for i in range(int(requests))]
    rows, texts, position, request_sec = [], [], 0, []
    started = time.perf_counter()
    for index in range(int(requests) * int(repeat)):
        if index % int(requests) == 0:
            position = 0  # 後半は前半と同じ音声を処理する
        size = int(order[index % int(requests)] * RATE)
        samples = np.take(speech, np.arange(position, position + size), mode="wrap")
        position = (position + size) % len(speech)
        short = size / RATE <= options.short_audio_limit_sec
        bounds = [(0, size)] if short else engine.split_audio(samples, options)
        chunks = [samples[a:b] for a, b in bounds]
        # app.py と同じく要求ごとに作る
        vocabulary = engine.build_vocabulary(WORDS, options.alpha) if kind == "vocab" else None
        captures, request_started = watch.captures, time.perf_counter()
        result = transcribe(chunks, vocabulary, None, options)
        first = watch.captures - captures
        times = timed(chunks, None, options)
        request_sec.append(time.perf_counter() - request_started)
        texts.append([result, [[t.text, t.starts] for t in times]])
        rows.append([size / RATE, first, watch.captures - captures - first, watch.alive(),
                     torch.cuda.memory_reserved() >> 20, torch.cuda.memory_allocated() >> 20])
    elapsed = time.perf_counter() - started
    data = json.dumps(texts, ensure_ascii=False)
    Path(f"{work}/{name}.texts.json").write_text(data)
    table = np.array(rows)
    half = len(rows) // 2
    summary = {
        "条件": [guard, kind], "要求": len(rows), "秒": round(elapsed, 2),
        "1 要求のミリ秒の中央値": round(float(np.median(request_sec)) * 1000, 1), "load average": os.getloadavg(),
        "開始": time.strftime("%H:%M:%S", time.localtime(time.time() - elapsed)), "終了": time.strftime("%H:%M:%S"),
        "記録（1 要求あたり transcribe・time）": [round(float(table[:, 1].mean()), 3), round(float(table[:, 2].mean()), 3)],
        "記録中の回収": len(watch.collected),
        "明示の回収 1 回のミリ秒（平均）": round(float(np.mean(watch.collect_sec or [0])) * 1000, 1),
        "プールの数の最大（前半・後半）": [int(table[:half, 3].max()), int(table[half:, 3].max())],
        "reserved MiB の最大（前半・後半）": [int(table[:half, 4].max()), int(table[half:, 4].max())],
        "allocated MiB の最大（前半・後半）": [int(table[:half, 5].max()), int(table[half:, 5].max())],
        "文字と時刻の SHA-256": hashlib.sha256(data.encode()).hexdigest()[:16],
        "文字数": sum(len("".join(t[0])) for t in texts),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=1), flush=True)


def speaker(work):
    engine, watch, _, _ = load("none")
    engine.embed_speaker(np.load(f"{work}/speech.npy")[: RATE * 10])
    print(f"embed_speaker のグラフの記録: {watch.captures} 回", flush=True)


if __name__ == "__main__":
    faulthandler.enable(all_threads=False)
    # 異常終了のたびに約 4 GB のダンプが書き出されるのを止める（PR_SET_DUMPABLE = 4）
    ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)
    command = {"prepare": prepare, "repro": repro, "long": long, "speaker": speaker}[sys.argv[1]]
    failed = []

    def run():
        try:
            command(*sys.argv[2:])
        except BaseException:
            failed.append(True)
            raise

    # 本番と同じく、メインスレッドではなくワーカースレッドから呼ぶ
    worker = threading.Thread(target=run)
    worker.start()
    worker.join()
    sys.exit(bool(failed))
