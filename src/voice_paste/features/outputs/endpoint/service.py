"""エンドポイントへ送信する。選んだプリセットの URL へ、送信する内容を 1 回 POST する。再送しない。"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import TYPE_CHECKING

from voice_paste.features.outputs.endpoint.settings import EndpointPreset, EndpointPresetOptions
from voice_paste.features.outputs.types import OutputDeps, ResultPayload
from voice_paste.shared.errors import DeliveryError

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from voice_paste.integrations.http.types import PostJsonFn
    from voice_paste.shared.settings import PresetBase
    from voice_paste.shared.types import TranscriptionOutcome

logger = logging.getLogger(__name__)

AUTHORIZATION_HEADER: str = "Authorization"
"""プリセットの authorization の値を入れるヘッダー名。"""


def deliver_to_endpoint(
    outcome: TranscriptionOutcome,
    preset: PresetBase,
    *,
    post: PostJsonFn,
    get_timeout_sec: Callable[[], float],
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
    result = post(preset.url, payload, get_timeout_sec(), headers)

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
    """deliver_to_endpoint に部分適用する post・get_timeout_sec を返却する。"""

    def get_timeout_sec() -> float:
        """呼ぶたびに今の設定のエンドポイントへ送信のタイムアウトの秒数を返却する。"""
        options: EndpointPresetOptions = deps.get_settings().preset_options.endpoint  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType, reportUnknownVariableType] 種類のオプションは組み立てたモデルが持つ
        return options.timeout_sec

    return {"post": deps.post, "get_timeout_sec": get_timeout_sec}
