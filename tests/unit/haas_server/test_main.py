"""haas_server/main.py（parse_args・load_engine・main）の単体テスト。"""

from __future__ import annotations

import logging
import sys
from types import SimpleNamespace
from typing import TYPE_CHECKING, NoReturn
from unittest.mock import MagicMock

import pytest

if TYPE_CHECKING:
    from collections.abc import Iterator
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
    """haas_asr と torch を sys.modules の偽物に差し替える。"""
    haas_asr = MagicMock(name="haas_asr")
    torch = SimpleNamespace(
        bfloat16="torch.bfloat16", float16="torch.float16", float32="torch.float32"
    )
    monkeypatch.setitem(sys.modules, "haas_asr", haas_asr)
    monkeypatch.setitem(sys.modules, "haas_asr.modes", haas_asr.modes)
    monkeypatch.setitem(sys.modules, "haas_asr.speaker", haas_asr.speaker)
    monkeypatch.setitem(sys.modules, "torch", torch)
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
