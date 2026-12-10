"""信号処理。"""

import numpy as np
import numpy.typing as npt

def resample_poly(x: npt.NDArray[np.int16], up: int, down: int) -> npt.NDArray[np.float64]: ...
