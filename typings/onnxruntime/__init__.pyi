"""onnxruntime の型（常駐アプリが使う API だけ）。onnxruntime は型の情報を持たないため、型検査のためにここで型を付ける。"""

from collections.abc import Mapping, Sequence

import numpy as np
import numpy.typing as npt

class SessionOptions:
    """推論のセッションの設定。"""

    inter_op_num_threads: int
    intra_op_num_threads: int
    enable_cpu_mem_arena: bool
    log_severity_level: int

class InferenceSession:
    """推論のセッション。"""

    def __init__(
        self, path: str, *, sess_options: SessionOptions, providers: Sequence[str]
    ) -> None: ...
    def run(
        self, output_names: Sequence[str] | None, input_feed: Mapping[str, npt.NDArray[np.float32]]
    ) -> list[npt.NDArray[np.float32]]: ...
