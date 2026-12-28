"""テストで使用する、待つ上限の秒数と設定のキーの組。"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from voice_paste.shared.timeouts import TimeoutLimit

TEST_TIMEOUT_KEY = "test.timeouts.wait_sec"
"""どの設定のキーでもよいテストで、TimeoutLimit に入れるキー。"""


def make_limit(sec: float, key: str = TEST_TIMEOUT_KEY) -> TimeoutLimit:
    """秒数と設定のキーの組を作る。"""
    # 呼んだときに import し、実装が無いときはそのテストが ImportError で落ちるようにする
    from voice_paste.shared.timeouts import TimeoutLimit

    return TimeoutLimit(sec=sec, key=key)
