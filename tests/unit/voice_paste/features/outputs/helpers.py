"""features/outputs の単体テスト用の偽物と組み立て。

出力先の配線に渡すもの（OutputDeps）の関数は全て Mock にする。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

if TYPE_CHECKING:
    from collections.abc import Callable

    from voice_paste.features.outputs.types import OutputDeps


def make_output_deps(**overrides: object) -> OutputDeps:
    """全ての関数を Mock にした OutputDeps を作る。overrides は項目ごとの差し替え。"""
    from tests.unit.voice_paste.settings_helpers import load_test_default_settings
    from voice_paste.features.outputs.types import OutputDeps as OutputDepsModel

    fields: dict[str, object] = {
        "copy": MagicMock(),
        "paste": MagicMock(),
        "send_enter": MagicMock(),
        "sleep": MagicMock(),
        "jitter": MagicMock(),
        "post": MagicMock(),
        "get_settings": MagicMock(return_value=load_test_default_settings()),
        "notify_copied": MagicMock(),
        "open_window": MagicMock(),
        "get_enter_delay_sec": MagicMock(),
    }
    fields.update(overrides)
    # 項目の値は Mock のため、項目名を引数名にして渡す
    return cast("Callable[..., OutputDeps]", OutputDepsModel)(**fields)
