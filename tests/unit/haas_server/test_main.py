"""haas_server/main.py（parse_args・load_engine・main・_record_stderr・_pause_gc）の単体テスト。"""

from __future__ import annotations

import gc
import logging
import re
import sys
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import TYPE_CHECKING, NoReturn
from unittest.mock import MagicMock

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import AbstractContextManager
    from pathlib import Path


@pytest.fixture
def restore_root_logger() -> Iterator[None]:
    """main が足したルートロガーのハンドラとレベルを元に戻す。"""
    root = logging.getLogger()
    handlers = list(root.handlers)
    level = root.level

    yield

    for handler in root.handlers:
        if handler not in handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(level)


@pytest.mark.usefixtures("restore_root_logger")
def test_main_when_load_failed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """モデルの読み込みの失敗をログへ書いて終わる（異常系）。"""
    import haas_server.main as main_module

    # 準備
    log_file = tmp_path / "haas_server.log"

    def fail_to_load(args: object) -> NoReturn:
        """読み込みに失敗する。"""
        msg = "GPU のメモリが足りない"
        raise RuntimeError(msg)

    monkeypatch.setattr(main_module, "LOG_FILE", log_file)
    monkeypatch.setattr(main_module, "_record_stderr", lambda: None)
    monkeypatch.setattr(main_module, "load_engine", fail_to_load)

    # 実行
    with pytest.raises(SystemExit) as exc_info:
        main_module.main(["47826"])

    # 検証
    assert exc_info.value.code == 1
    written = log_file.read_text(encoding="utf-8")
    assert "[ERROR]" in written
    assert "GPU のメモリが足りない" in written


def test_parse_args() -> None:
    """全ての引数を読む（正常系）。"""
    from haas_server.main import ServerArgs, parse_args

    # 実行
    result = parse_args(["47824", "x/model", "float32", "cpu"])

    # 検証
    assert result == ServerArgs(port=47824, model="x/model", dtype="float32", device="cpu")


def test_parse_args_when_port_only() -> None:
    """ポートだけなら既定値（正常系）。"""
    from haas_server.main import ServerArgs, parse_args

    # 実行
    result = parse_args(["47824"])

    # 検証
    assert result == ServerArgs(
        port=47824, model="third-intelligence/Haas-ja-v1.5", dtype="auto", device="cuda"
    )


def test_parse_args_when_dtype_invalid() -> None:
    """計算の精度が読めない（異常系）。"""
    from haas_server.main import parse_args

    # 実行・検証
    with pytest.raises(SystemExit) as exc_info:
        parse_args(["47824", "x/model", "int8", "cuda"])
    assert exc_info.value.code == 2


@pytest.fixture
def fake_haas_asr(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """haas_asr と torch を sys.modules の偽物に差し替え、gc.freeze を何もしない関数にする。"""
    haas_asr = MagicMock(name="haas_asr")
    torch = SimpleNamespace(
        bfloat16="torch.bfloat16", float16="torch.float16", float32="torch.float32"
    )
    monkeypatch.setitem(sys.modules, "haas_asr", haas_asr)
    monkeypatch.setitem(sys.modules, "haas_asr.modes", haas_asr.modes)
    monkeypatch.setitem(sys.modules, "haas_asr.speaker", haas_asr.speaker)
    monkeypatch.setitem(sys.modules, "torch", torch)
    # 本物は pytest のプロセスにある全てのオブジェクトを回収対象から除外し、以後のテストに残る
    monkeypatch.setattr(gc, "freeze", lambda: None)
    return haas_asr


def test_load_engine(fake_haas_asr: MagicMock) -> None:
    """引数と調整の値を haas_asr に引き渡す（正常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備
    args = ServerArgs(port=47824, model="x/model", dtype="float32", device="cpu")
    options = TranscribeOptions(batch_size=8, chunk_sec=15.0)
    samples = MagicMock(name="samples")
    chunks = [np.zeros(16000, dtype=np.float32)]

    # 実行
    engine = load_engine(args)
    engine.split_audio(samples, options)
    engine.transcribe_chunks(chunks, None, None, options)

    # 検証
    fake_haas_asr.load_model.assert_called_once_with("x/model", device="cpu", dtype="torch.float32")
    fake_haas_asr.split_at_quiet_points.assert_called_once_with(
        samples, chunk_seconds=15.0, search_seconds=2.0, window_seconds=0.1
    )
    fake_haas_asr.transcribe.assert_called_once_with(
        fake_haas_asr.load_model.return_value,
        chunks,
        batch_size=8,
        vocabulary=None,
        guard=True,
        mode=None,
        speaker=None,
    )
    assert engine.dtype == "float32"
    assert engine.device == "cpu"
    assert engine.model_name == "x/model"


def test_load_engine_when_auto(fake_haas_asr: MagicMock) -> None:
    """auto はそのまま渡す（正常系）。"""
    from haas_server.main import ServerArgs, load_engine

    # 準備
    args = ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda")

    # 実行
    load_engine(args)

    # 検証
    fake_haas_asr.load_model.assert_called_once_with("x/model", device="cuda", dtype="auto")


def test_load_engine_time_chunks(fake_haas_asr: MagicMock) -> None:
    """文字ごとの時刻を組み、復号の設定を戻す（正常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine
    from haas_server.sentences import CharTimes

    # 準備（「晴」が 0.4 秒、「れ。」が 0.6 秒の仮説を返すモデル）
    model = fake_haas_asr.load_model.return_value
    model.cfg.decoding = SimpleNamespace(compute_timestamps=True)
    model.transcribe.return_value = [
        SimpleNamespace(
            timestamp={"char": [{"char": ["晴"], "start": 0.4}, {"char": ["れ。"], "start": 0.6}]}
        )
    ]
    chunks = [np.zeros(16000, dtype=np.float32)]
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))

    # 実行
    result = engine.time_chunks(chunks, None, TranscribeOptions(batch_size=8))

    # 検証
    assert result == [CharTimes(text="晴れ。", starts=[0.4, 0.6, 0.6])]
    model.transcribe.assert_called_once_with(chunks, batch_size=8, verbose=False, timestamps=True)
    model.change_decoding_strategy.assert_called_once()
    assert model.change_decoding_strategy.call_args.args[0].compute_timestamps is False


def test_load_engine_time_chunks_when_failed(fake_haas_asr: MagicMock) -> None:
    """時刻つきの復号が失敗しても復号の設定を戻す（異常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備
    model = fake_haas_asr.load_model.return_value
    model.cfg.decoding = SimpleNamespace(compute_timestamps=True)
    model.transcribe.side_effect = RuntimeError("時刻つきの復号に失敗")
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))

    # 実行・検証
    with pytest.raises(RuntimeError, match="時刻つきの復号に失敗"):
        engine.time_chunks([np.zeros(16000, dtype=np.float32)], None, TranscribeOptions())
    model.change_decoding_strategy.assert_called_once()
    assert model.change_decoding_strategy.call_args.args[0].compute_timestamps is False


def _model_with_features(haas_asr: MagicMock) -> MagicMock:
    """表記の選択とフォーカスモードを持つモデルを load_model の戻り値にして返却する。"""
    model = haas_asr.load_model.return_value
    model.modes = ["verbatim", "intended"]
    model.has_speaker_condition = True
    model.cfg.decoding = SimpleNamespace(compute_timestamps=True)
    model.transcribe.return_value = []
    return model


def test_load_engine_when_mode_and_speaker(fake_haas_asr: MagicMock) -> None:
    """表記と話者を両方の呼び出しに適用する（正常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備
    model = _model_with_features(fake_haas_asr)
    speaker = object()
    options = TranscribeOptions(mode="intended")
    chunks = [np.zeros(16000, dtype=np.float32)]

    # 実行
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))
    engine.transcribe_chunks(chunks, None, speaker, options)
    engine.time_chunks(chunks, speaker, options)

    # 検証
    assert engine.supports_mode is True
    assert callable(engine.embed_speaker)
    fake_haas_asr.transcribe.assert_called_once()
    assert fake_haas_asr.transcribe.call_args.kwargs["mode"] == "intended"
    assert fake_haas_asr.transcribe.call_args.kwargs["speaker"] is speaker
    fake_haas_asr.modes.use_mode.assert_called_once_with(model, "intended")
    fake_haas_asr.speaker.use_speaker.assert_called_once_with(model, speaker)
    names = [name for name, _args, _kwargs in fake_haas_asr.mock_calls]
    decoded = names.index("load_model().transcribe")
    assert names.index("modes.use_mode().__enter__") < decoded
    assert names.index("speaker.use_speaker().__enter__") < decoded
    assert decoded < names.index("modes.use_mode().__exit__")
    assert decoded < names.index("speaker.use_speaker().__exit__")


def test_load_engine_when_verbatim(fake_haas_asr: MagicMock) -> None:
    """逐語表記は表記を指定しない（正常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備
    model = _model_with_features(fake_haas_asr)
    options = TranscribeOptions(mode="verbatim")
    chunks = [np.zeros(16000, dtype=np.float32)]
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))

    # 実行
    engine.transcribe_chunks(chunks, None, None, options)
    engine.time_chunks(chunks, None, options)

    # 検証
    fake_haas_asr.transcribe.assert_called_once()
    assert fake_haas_asr.transcribe.call_args.kwargs["mode"] is None
    assert fake_haas_asr.transcribe.call_args.kwargs["speaker"] is None
    fake_haas_asr.modes.use_mode.assert_called_once_with(model, None)
    fake_haas_asr.speaker.use_speaker.assert_called_once_with(model, None)


def test_load_engine_when_features_missing(fake_haas_asr: MagicMock) -> None:
    """機能の属性が無いモデルでも読み込める（正常系）。"""
    from haas_server.main import ServerArgs, load_engine

    # 準備（modes も has_speaker_condition も持たないモデル）
    fake_haas_asr.load_model.return_value = SimpleNamespace()

    # 実行
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))

    # 検証
    assert engine.supports_mode is False
    assert engine.embed_speaker is None


@dataclass(frozen=True, slots=True, kw_only=True)
class GcRecording:
    """文字起こしの処理が呼ばれた順の、処理の名前と、その時点の自動のガベージコレクションの有効・無効。"""

    states: list[tuple[str, bool]] = field(default_factory=list)

    def recorder(self, name: str, result: object = None) -> Callable[..., object]:
        """呼ばれた時点の状態を記録し、result を返却する関数を作る。"""

        def record(*_args: object, **_kwargs: object) -> object:
            """名前と状態を記録する。"""
            self.states.append((name, gc.isenabled()))
            return result

        return record


@pytest.fixture
def restore_gc() -> Iterator[None]:
    """自動のガベージコレクションを有効にして始め、終わりに元の状態へ戻す。"""
    enabled = gc.isenabled()
    gc.enable()

    yield

    if enabled:
        gc.enable()
    else:
        gc.disable()


@pytest.fixture
def gc_recording(fake_haas_asr: MagicMock, restore_gc: None) -> GcRecording:
    """文字起こしの処理が呼ばれた時点の、自動のガベージコレクションの状態を記録する。"""
    recording = GcRecording()
    model = _model_with_features(fake_haas_asr)
    fake_haas_asr.configure_mock(
        **{"transcribe.side_effect": recording.recorder("transcribe_chunks", [])}
    )
    model.configure_mock(
        **{
            "transcribe.side_effect": recording.recorder("time_chunks", []),
            "change_decoding_strategy.side_effect": recording.recorder("change_decoding_strategy"),
        }
    )
    return recording


@pytest.mark.usefixtures("restore_gc")
def test_load_engine_freezes_loaded_objects(
    fake_haas_asr: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """読み込みの後に回収してから、回収対象から除外する（正常系）。"""
    from haas_server.main import ServerArgs, load_engine

    # 準備
    recording = GcRecording()
    fake_haas_asr.configure_mock(
        **{"load_model.side_effect": recording.recorder("load_model", SimpleNamespace())}
    )
    monkeypatch.setattr(gc, "collect", recording.recorder("collect", 0))
    monkeypatch.setattr(gc, "freeze", recording.recorder("freeze"))

    # 実行
    load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))

    # 検証
    assert recording.states == [("load_model", True), ("collect", True), ("freeze", True)]


def test_load_engine_pauses_gc(gc_recording: GcRecording) -> None:
    """文字起こしの間は自動のガベージコレクションを止める（正常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備
    chunks = [np.zeros(16000, dtype=np.float32)]
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))

    # 実行
    engine.transcribe_chunks(chunks, None, None, TranscribeOptions())
    enabled_after_transcribe = gc.isenabled()
    engine.time_chunks(chunks, None, TranscribeOptions())
    enabled_after_time = gc.isenabled()

    # 検証
    assert gc_recording.states == [
        ("transcribe_chunks", False),
        ("time_chunks", False),
        ("change_decoding_strategy", False),
    ]
    assert enabled_after_transcribe is True
    assert enabled_after_time is True


def test_load_engine_time_chunks_collects(
    gc_recording: GcRecording, monkeypatch: pytest.MonkeyPatch
) -> None:
    """時刻つきの復号の後に、不要になったグラフを回収する（正常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備（読み込みの後の回収を数えないよう、load_engine が戻った後に差し替える）
    chunks = [np.zeros(16000, dtype=np.float32)]
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))
    monkeypatch.setattr(gc, "collect", gc_recording.recorder("collect", 0))

    # 実行
    engine.transcribe_chunks(chunks, None, None, TranscribeOptions())
    engine.time_chunks(chunks, None, TranscribeOptions())

    # 検証
    assert gc_recording.states == [
        ("transcribe_chunks", False),
        ("time_chunks", False),
        ("change_decoding_strategy", False),
        ("collect", True),
    ]


def test_load_engine_time_chunks_collects_when_failed(
    fake_haas_asr: MagicMock, gc_recording: GcRecording, monkeypatch: pytest.MonkeyPatch
) -> None:
    """時刻つきの復号が失敗しても回収し、自動のガベージコレクションを戻す（異常系）。"""
    import numpy as np
    from haas_server.app import TranscribeOptions
    from haas_server.main import ServerArgs, load_engine

    # 準備（読み込みの後の回収を数えないよう、load_engine が戻った後に差し替える）
    chunks = [np.zeros(16000, dtype=np.float32)]
    engine = load_engine(ServerArgs(port=47824, model="x/model", dtype="auto", device="cuda"))
    monkeypatch.setattr(gc, "collect", gc_recording.recorder("collect", 0))
    fake_haas_asr.configure_mock(
        **{"load_model.return_value.transcribe.side_effect": RuntimeError("時刻つきの復号に失敗")}
    )

    # 実行・検証
    with pytest.raises(RuntimeError, match="時刻つきの復号に失敗"):
        engine.time_chunks(chunks, None, TranscribeOptions())
    assert gc_recording.states == [("change_decoding_strategy", False), ("collect", True)]
    assert gc.isenabled() is True


def _pause_gc() -> AbstractContextManager[None]:
    """自動のガベージコレクションを止める with の対象を作る。"""
    import haas_server.main as main_module

    return main_module._pause_gc()  # pyright: ignore[reportPrivateUsage] 単体テストの対象


@pytest.mark.usefixtures("restore_gc")
def test_pause_gc() -> None:
    """囲んだ間のみ止める（正常系）。"""
    # 実行
    with _pause_gc():
        enabled_inside = gc.isenabled()

    # 検証
    assert enabled_inside is False
    assert gc.isenabled() is True


@pytest.mark.usefixtures("restore_gc")
def test_pause_gc_when_disabled() -> None:
    """元から無効なら有効にしない（正常系）。"""
    # 準備
    gc.disable()

    # 実行
    with _pause_gc():
        enabled_inside = gc.isenabled()

    # 検証
    assert enabled_inside is False
    assert gc.isenabled() is False


@pytest.mark.usefixtures("restore_gc")
def test_pause_gc_when_failed() -> None:
    """囲んだ処理が失敗しても戻す（異常系）。"""

    def fail_inside() -> None:
        """囲んだ中で失敗する。"""
        with _pause_gc():
            msg = "囲んだ処理に失敗"
            raise RuntimeError(msg)

    # 実行・検証
    with pytest.raises(RuntimeError, match="囲んだ処理に失敗"):
        fail_inside()
    assert gc.isenabled() is True


@dataclass(frozen=True, slots=True, kw_only=True)
class StderrRecording:
    """記録の書き込み先と、標準エラー出力の向け先の変更・スタックトレースの有効化の呼び出し。"""

    file: Path
    dup2_targets: list[int]
    enable_files: list[int]


@pytest.fixture
def stderr_recording(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> StderrRecording:
    """記録のファイルを一時フォルダにし、テストのプロセスの標準エラー出力を変えないようにする。"""
    import haas_server.main as main_module

    recording = StderrRecording(
        file=tmp_path / "state" / "haas_server_stderr.log", dup2_targets=[], enable_files=[]
    )
    recording.file.parent.mkdir()

    def dup2(_fd: int, target: int) -> None:
        """向け先の番号を覚える。"""
        recording.dup2_targets.append(target)

    def enable(*, file: int, all_threads: bool) -> None:
        """全てのスレッドを対象にした書き込み先の番号を覚える。"""
        assert all_threads
        recording.enable_files.append(file)

    monkeypatch.setattr(main_module, "STDERR_FILE", recording.file)
    monkeypatch.setattr(main_module, "LOG_MAX_BYTES", 10)
    # pytest も os.dup2 と faulthandler を使用するため、main.py が参照する名前だけを差し替える
    monkeypatch.setattr(main_module, "os", SimpleNamespace(dup2=dup2, getpid=lambda: 45970))
    monkeypatch.setattr(main_module, "faulthandler", SimpleNamespace(enable=enable))
    return recording


def _record_stderr() -> None:
    """標準エラー出力の記録を始める。"""
    import haas_server.main as main_module

    main_module._record_stderr()  # pyright: ignore[reportPrivateUsage] 単体テストの対象


def test_record_stderr(stderr_recording: StderrRecording) -> None:
    """起動の行を追記し、標準エラー出力とスタックトレースをファイルへ向ける（正常系）。"""
    # 準備
    stderr_recording.file.write_text("before\n", encoding="utf-8")

    # 実行
    _record_stderr()

    # 検証
    before, started = stderr_recording.file.read_text(encoding="utf-8").splitlines()
    assert before == "before"
    assert re.fullmatch(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d サーバーを起動した（pid 45970）", started)
    assert stderr_recording.dup2_targets == [2]
    assert stderr_recording.enable_files == [2]


def test_record_stderr_when_over_limit(stderr_recording: StderrRecording) -> None:
    """上限を超えていれば 1 つ前の世代へ切り替える（正常系）。"""
    # 準備（上限の 10 バイトを 1 バイト超える）
    previous = stderr_recording.file.with_name("haas_server_stderr.log.1")
    stderr_recording.file.write_text("0123456789\n", encoding="utf-8", newline="")
    previous.write_text("older", encoding="utf-8")

    # 実行
    _record_stderr()

    # 検証
    assert previous.read_text(encoding="utf-8") == "0123456789\n"
    lines = stderr_recording.file.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    assert "サーバーを起動した" in lines[0]


def test_record_stderr_when_at_limit(stderr_recording: StderrRecording) -> None:
    """上限ちょうどでは切り替えない（正常系）。"""
    # 準備（上限と同じ 10 バイト）
    stderr_recording.file.write_text("012345678\n", encoding="utf-8", newline="")

    # 実行
    _record_stderr()

    # 検証
    assert not stderr_recording.file.with_name("haas_server_stderr.log.1").exists()
    lines = stderr_recording.file.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "012345678"
    assert "サーバーを起動した" in lines[-1]


def test_record_stderr_when_unwritable(
    stderr_recording: StderrRecording, caplog: pytest.LogCaptureFixture
) -> None:
    """記録のファイルを開けなくても起動を続ける（異常系）。"""
    # 準備（ファイルの場所にフォルダを置く）
    stderr_recording.file.mkdir()

    # 実行
    with caplog.at_level(logging.WARNING):
        _record_stderr()

    # 検証
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert stderr_recording.dup2_targets == []
    assert stderr_recording.enable_files == []
