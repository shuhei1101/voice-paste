"""comtypes の型（常駐アプリとテストが使う API だけ）。Windows でだけ入り、型の情報を持たないため、型検査のためにここで型を付ける。"""

class COMError(Exception):
    """COM の呼び出しの失敗。"""

    hresult: int
    """失敗の HRESULT。"""

def CoInitialize() -> None: ...
def CoUninitialize() -> None: ...
