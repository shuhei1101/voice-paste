"""transformers の型（話者分離ワーカーが使う API だけ）。lint の環境に入れないため、型検査のためにここで型を付ける。"""

from typing import Self

import numpy as np
import numpy.typing as npt
from torch import Tensor

class BatchFeature(dict[str, Tensor]):
    """前処理の出力。"""

    def to(self, device: str) -> BatchFeature: ...

class ProcessorMixin:
    """前処理。"""

    def __call__(
        self,
        *,
        audio: npt.NDArray[np.float32],
        sampling_rate: int,
        return_tensors: str,
    ) -> BatchFeature: ...
    def extract_speaker_dict(
        self, logits: Tensor, attention_mask: Tensor, threshold: float = 0.5
    ) -> list[list[dict[str, float]]]: ...

class TokenClassifierOutput:
    """モデルの出力。"""

    logits: Tensor

class PreTrainedModel:
    """モデル。"""

    def to(self, device: str) -> Self: ...
    def eval(self) -> Self: ...
    def __call__(self, **inputs: Tensor) -> TokenClassifierOutput: ...

class AutoProcessor:
    """前処理の読み込み。"""

    @classmethod
    def from_pretrained(cls, pretrained_model_name_or_path: str) -> ProcessorMixin: ...

class AutoModelForAudioFrameClassification:
    """音声のフレームごとの分類のモデルの読み込み。"""

    @classmethod
    def from_pretrained(cls, pretrained_model_name_or_path: str) -> PreTrainedModel: ...
