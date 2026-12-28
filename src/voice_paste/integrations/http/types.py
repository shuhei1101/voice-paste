"""JSON の POST の応答と、POST する関数の型。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from voice_paste.shared.timeouts import TimeoutLimit


@dataclass(frozen=True, slots=True, kw_only=True)
class PostResult:
    """post_json が返す、送信先のステータスと再送までに待つ秒数。"""

    status: int
    """送信先が返したステータス。"""

    retry_after_sec: float | None
    """Retry-After を秒に換算した値。無い・読めないときは None。"""


class PostJsonFn(Protocol):
    """送信先・送信する JSON・タイムアウト・付けるヘッダーを受け、送信先のステータスと Retry-After を返す。タイムアウト・接続できないことは DeliveryError。"""

    def __call__(
        self,
        url: str,
        payload: dict[str, object],
        timeout: TimeoutLimit,
        headers: Mapping[str, str],
    ) -> PostResult:
        """JSON を POST する。"""
        ...
