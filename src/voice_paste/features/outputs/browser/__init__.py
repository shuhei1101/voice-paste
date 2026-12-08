"""プリセットの種類 browser（ブラウザ添付）。"""

from voice_paste.features.outputs.browser.service import inject_browser, send_to_browser
from voice_paste.features.outputs.browser.settings import BrowserPreset, BrowserPresetOptions

__all__ = ["BrowserPreset", "BrowserPresetOptions", "inject_browser", "send_to_browser"]
