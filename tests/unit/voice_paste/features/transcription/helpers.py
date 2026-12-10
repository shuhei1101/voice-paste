"""features/transcription の単体テスト用の偽物と組み立て。

エンジンの起動に引き渡すもの（EngineDeps）の関数は全て Mock にする。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from unittest.mock import MagicMock

from voice_paste.shared.os_kind import OsKind

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from voice_paste.features.transcription.types import EngineDeps


def make_engine_deps(tmp_path: Path, **overrides: object) -> EngineDeps:
    """既定の設定を持ち、関数を全て Mock にした EngineDeps を作る。overrides は項目ごとの差し替え。"""
    from tests.unit.voice_paste.settings_helpers import load_test_default_settings
    from voice_paste.features.transcription.types import EngineDeps as EngineDepsModel
    from voice_paste.shared.constants import resolve_app_paths

    settings = load_test_default_settings()
    fields: dict[str, object] = {
        "settings": settings,
        "get_settings": MagicMock(return_value=settings),
        "paths": resolve_app_paths(tmp_path),
        "environ": {},
        "worker_creationflags": 0,
        "on_engine_created": MagicMock(),
        "get_vocabulary": MagicMock(return_value=[]),
        "notify": MagicMock(),
        "os_kind": OsKind.WINDOWS,
    }
    fields.update(overrides)
    # 項目の値は Mock のため、項目名を引数名にして渡す
    return cast("Callable[..., EngineDeps]", EngineDepsModel)(**fields)
