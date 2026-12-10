"""python-evdev の型（常駐アプリが使う API だけ）。UInput の書き込みの型を持たないため、型検査のためにここで型を付ける。"""

from . import ecodes as ecodes

class UInputError(Exception):
    """仮想の入力の機器を作れない。"""

class UInput:
    """仮想の入力の機器。"""

    def __init__(self, *, name: str) -> None: ...
    def write(self, etype: int, code: int, value: int) -> None: ...
    def syn(self) -> None: ...
    def close(self) -> None: ...
