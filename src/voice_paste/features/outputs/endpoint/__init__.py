"""プリセットの種類 endpoint（エンドポイントへ送信）。"""

from voice_paste.features.outputs.endpoint.service import deliver_to_endpoint, inject_endpoint
from voice_paste.features.outputs.endpoint.settings import EndpointPreset, EndpointPresetOptions

__all__ = ["EndpointPreset", "EndpointPresetOptions", "deliver_to_endpoint", "inject_endpoint"]
