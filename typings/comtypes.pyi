"""comtypes の型（常駐アプリが使う API だけ）。Windows でだけ入り、型の情報を持たないため、型検査のためにここで型を付ける。"""

class COMError(Exception):
    """COM の呼び出しの失敗。"""

def CoInitialize() -> None: ...
def CoUninitialize() -> None: ...
