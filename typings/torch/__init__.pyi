"""torch の型（話者分離ワーカーが使う API だけ）。lint の環境に入れないため、型検査のためにここで型を付ける。"""

from types import TracebackType

class Tensor:
    """テンソル。"""

class no_grad:  # noqa: N801 ライブラリのクラスの名前をそのまま写す
    """勾配を記録しない範囲。"""

    def __enter__(self) -> None: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

class _Cuda:
    """torch.cuda。"""

    def is_available(self) -> bool: ...

cuda: _Cuda
