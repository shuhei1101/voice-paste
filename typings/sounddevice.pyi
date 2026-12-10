"""sounddevice の型（常駐アプリが使う API だけ）。sounddevice は型の情報を持たないため、型検査のためにここで型を付ける。"""

from collections.abc import Callable

import numpy as np
import numpy.typing as npt

class CallbackFlags:
    """入力のコールバックが受ける状態のフラグ。"""

    def __bool__(self) -> bool: ...

class InputStream:
    """入力のストリーム。"""

    def __init__(
        self,
        *,
        samplerate: float,
        channels: int,
        dtype: str,
        callback: Callable[[npt.NDArray[np.int16], int, object, CallbackFlags], None],
    ) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def close(self) -> None: ...
