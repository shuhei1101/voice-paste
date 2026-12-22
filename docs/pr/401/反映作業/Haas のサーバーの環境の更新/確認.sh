#!/bin/sh
# サーバーの環境の av のバージョンを読み取りだけで確認する
set -u

PYTHON="$HOME/.local/share/voice-paste/haas_server/.venv/bin/python"
if VERSION=$("$PYTHON" -c "
import importlib.metadata as m
v = m.version('av')
print(v)
raise SystemExit(0 if (18, 1, 1) <= tuple(map(int, v.split('.'))) < (19,) else 1)
" 2>&1); then
  echo "av のバージョン（$VERSION）: ok"
else
  echo "av のバージョン: failed"
  echo "$VERSION"
  exit 1
fi
