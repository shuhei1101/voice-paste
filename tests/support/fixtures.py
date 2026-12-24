"""結合テストと実機のテストの共通フィクスチャ（コールバック先の受信先と、pytest のプロセスの中で配線した常駐アプリと、用語集のツールを待ち受けさせた app）。conftest が import して使う。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from tests.integration.glossary_helpers import GlossaryStack, build_glossary_stack
from tests.integration.helpers import CallbackReceiver
from tests.support.inprocess import InProcessApp, WavInput, start_inprocess_app

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping, Sequence
    from pathlib import Path

    from tests.unit.voice_paste.features.correction.helpers import Row
    from voice_paste.shared.settings import Settings


@pytest.fixture
def receiver() -> Iterator[CallbackReceiver]:
    """コールバック先のテスト用の受信先を 127.0.0.1 に立てる。"""
    callback_receiver = CallbackReceiver()
    callback_receiver.start()
    yield callback_receiver
    callback_receiver.stop()


@pytest.fixture
def start_inprocess(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., InProcessApp]]:
    """常駐アプリを pytest のプロセスの中で配線する関数を返す。配線したアプリは、テストの後に止める。"""
    started: list[InProcessApp] = []

    def _start(*, settings: Settings, wav_input: WavInput) -> InProcessApp:
        """録音の入力に wav_input を差して配線し、後片付けの対象に覚える。"""
        app = start_inprocess_app(tmp_path, monkeypatch, settings=settings, wav_input=wav_input)
        started.append(app)
        return app

    yield _start
    for app in started:
        app.close()


@pytest.fixture
def glossary_stack(tmp_path: Path) -> Iterator[Callable[..., GlossaryStack]]:
    """用語集とプリセットを受けて、本物の app を立てた一式を作る関数を返す。テストの後に立てた一式を止める。"""
    built: list[GlossaryStack] = []

    def _build(
        glossaries: Mapping[str, Sequence[Row] | None],
        presets: Mapping[str, Sequence[str]] | None = None,
    ) -> GlossaryStack:
        """用語集とプリセットで一式を作り、後片付けの対象に覚える。"""
        stack = build_glossary_stack(tmp_path, glossaries, presets)
        built.append(stack)
        return stack

    yield _build
    for stack in built:
        stack.runner.stop()
