"""Mock に差し替えた関数・メソッドを、Mock として読む補助。"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from unittest.mock import Mock


def mock_of(target: object) -> Mock:
    """Mock に差し替えた関数・メソッドを Mock として返す（型検査には差し替える前の関数の型で見えるため）。"""
    return cast("Mock", target)
