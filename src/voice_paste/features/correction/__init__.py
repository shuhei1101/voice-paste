"""用語集による文字の補正と、Claude Code からの用語集の編集の機能。"""

from voice_paste.features.correction.editing import GlossaryCheckStore, GlossaryEditGate
from voice_paste.features.correction.service import (
    DEFAULT_GLOSSARY_FILE_NAME,
    DEFAULT_GLOSSARY_PRESET_NAME,
    apply_glossary,
    apply_glossary_lines,
    list_preset_glossaries,
    load_glossary,
    next_glossary_path,
    pick_glossary_preset,
    read_glossary_rows,
    resolve_glossaries,
    resolve_glossary_presets,
    save_glossary,
    strip_edge_phrase_lines,
    strip_edge_phrases,
)
from voice_paste.features.correction.tools import register_glossary_tools
from voice_paste.features.correction.types import GlossaryToolDeps

__all__ = [
    "DEFAULT_GLOSSARY_FILE_NAME",
    "DEFAULT_GLOSSARY_PRESET_NAME",
    "GlossaryCheckStore",
    "GlossaryEditGate",
    "GlossaryToolDeps",
    "apply_glossary",
    "apply_glossary_lines",
    "list_preset_glossaries",
    "load_glossary",
    "next_glossary_path",
    "pick_glossary_preset",
    "read_glossary_rows",
    "register_glossary_tools",
    "resolve_glossaries",
    "resolve_glossary_presets",
    "save_glossary",
    "strip_edge_phrase_lines",
    "strip_edge_phrases",
]
