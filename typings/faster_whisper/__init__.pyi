"""faster-whisper の型（文字起こしワーカーが使う API だけ）。lint の環境に入れないため、型検査のためにここで型を付ける。"""

from collections.abc import Iterable

class Segment:
    """文字起こしの区間。"""

    text: str
    start: float
    end: float

class TranscriptionInfo:
    """文字起こしの情報。"""

    duration: float

class WhisperModel:
    """Whisper のモデル。"""

    def __init__(
        self,
        model_size_or_path: str,
        *,
        device: str,
        compute_type: str,
        cpu_threads: int,
        num_workers: int,
    ) -> None: ...
    def transcribe(
        self,
        audio: str,
        *,
        language: str | None,
        beam_size: int,
        best_of: int,
        temperature: float,
        vad_filter: bool,
        vad_parameters: dict[str, float] | None,
        condition_on_previous_text: bool,
        no_speech_threshold: float,
        hotwords: str | None,
    ) -> tuple[Iterable[Segment], TranscriptionInfo]: ...
