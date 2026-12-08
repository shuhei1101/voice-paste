"""文字起こしの機能。"""

from voice_paste.features.transcription.service import transcribe
from voice_paste.features.transcription.types import EngineDeps, EngineFn, EngineSpec, EngineStartFn

__all__ = ["EngineDeps", "EngineFn", "EngineSpec", "EngineStartFn", "transcribe"]
