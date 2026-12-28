"""エンドポイントへ送信する。選んだプリセットの URL へ、送信する内容を 1 回 POST する。再送しない。"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import TYPE_CHECKING

from voice_paste.features.outputs.endpoint.settings import EndpointPreset
from voice_paste.features.outputs.types import OutputDeps, ResultPayload
from voice_paste.shared.errors import DeliveryError
from voice_paste.shared.timeouts import get_timeout

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from voice_paste.integrations.http.types import PostJsonFn
    from voice_paste.shared.settings import PresetBase
    from voice_paste.shared.timeouts import TimeoutLimit
    from voice_paste.shared.types import TranscriptionOutcome

logger = logging.getLogger(__name__)

AUTHORIZATION_HEADER: str = "Authorization"
"""プリセットの authorization の値を入れるヘッダー名。"""

TIMEOUT_KEY: str = "preset_options.endpoint.timeout_sec"
"""送信するときのタイムアウトの設定のキー。"""


def deliver_to_endpoint(
    outcome: TranscriptionOutcome,
    preset: PresetBase,
    *,
    post: PostJsonFn,
    get_timeout: Callable[[], TimeoutLimit],
) -> None:
    """送信する内容を、プリセットの URL へ 1 回だけ POST する。届かなければ再送せず DeliveryError。"""
    # 1. エンドポイントへ送信のプリセットでなければ断る（種類と関数の取り違え）
    if not isinstance(preset, EndpointPreset):
        msg = f"エンドポイントへ送信のプリセットではありません（種類: {preset.kind}）"
        raise DeliveryError(msg)

    # 2. 送信する内容と、Authorization の値が空でなければそのヘッダーを作る（値はログにも例外の文にも書かない）
    payload = ResultPayload.from_outcome(outcome).model_dump()
    headers = {AUTHORIZATION_HEADER: preset.authorization} if preset.authorization else {}

    # 3. 1 回だけ送信する（タイムアウト・接続できないは DeliveryError のまま伝え、再送しない）
    result = post(preset.url, payload, get_timeout(), headers)

    # 4. 2xx なら終える。2xx 以外（3xx を含む）は再送せず断る
    if not HTTPStatus.OK <= result.status < HTTPStatus.MULTIPLE_CHOICES:
        msg = f"エンドポイントへ届けられませんでした（{preset.title}・ステータス {result.status}）"
        raise DeliveryError(msg)
    logger.info(
        "エンドポイントへ届けた（%s・%s・ステータス %s）",
        outcome.session_id,
        preset.title,
        result.status,
    )


def inject_endpoint(deps: OutputDeps) -> Mapping[str, object]:
    """deliver_to_endpoint に部分適用する post・get_timeout を返却する。"""

    def get_endpoint_timeout() -> TimeoutLimit:
        """呼ぶたびに今の設定のエンドポイントへ送信のタイムアウトを返却する。"""
        return get_timeout(deps.get_settings(), TIMEOUT_KEY)

    return {"post": deps.post, "get_timeout": get_endpoint_timeout}
