"""starlette の TestClient が型検査で読む httpx2 の型。httpx2 は入れず、実行時は starlette が httpx へ代わるため、httpx の型をそのまま写す。"""

from httpx import *  # noqa: F403 httpx2 は httpx と同じ API のため、全ての名前を写す
