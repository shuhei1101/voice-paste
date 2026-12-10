"""WAV の読み書き。"""

from os import PathLike

import numpy as np
import numpy.typing as npt

def read(filename: str | PathLike[str]) -> tuple[int, npt.NDArray[np.int16]]: ...
def write(
    filename: str | PathLike[str], rate: int, data: npt.NDArray[np.int16 | np.float32]
) -> None: ...
