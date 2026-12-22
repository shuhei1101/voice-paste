#!/usr/bin/env bash
# リポジトリの直下で叩く。サーバーの環境の haas-asr のバージョンと、取得したモデルのファイルを読み取りだけで確認する
set -uo pipefail

FAILED=0
VERSION=$("$HOME/.local/share/voice-paste/haas_server/.venv/bin/python" -c "import importlib.metadata as m; print(m.version('haas-asr'))" 2>&1)
if [ "$(printf '%s\n' 1.5.0 "$VERSION" | sort -V | head -1)" = "1.5.0" ]; then
  echo "haas-asr のバージョン（$VERSION）: ok"
else
  echo "haas-asr のバージョン（$VERSION）: failed"
  FAILED=1
fi

MODEL=$(ls -L "$HOME"/.cache/huggingface/hub/models--third-intelligence--Haas-ja-v1.5/snapshots/*/Haas-ja-v1.5.nemo 2> /dev/null | head -1)
if [ -n "$MODEL" ]; then
  echo "Haas-ja-v1.5 のモデル（$MODEL・$(stat -Lc %s "$MODEL") バイト）: ok"
else
  echo "Haas-ja-v1.5 のモデル: failed"
  FAILED=1
fi

exit "$FAILED"
