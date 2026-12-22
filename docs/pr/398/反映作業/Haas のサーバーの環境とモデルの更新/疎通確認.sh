#!/usr/bin/env bash
# リポジトリの直下で叩く。環境の更新に使用する uv・配布元と、モデルの配布元へ読み取りだけでつながるかを確認する
set -uo pipefail

FAILED=0
check() {
  local name="$1"
  shift
  if "$@" > /dev/null 2>&1; then
    echo "$name: ok"
  else
    echo "$name: failed"
    FAILED=1
  fi
}

check "uv" uv --version
check "サーバーの環境" test -x "$HOME/.local/share/voice-paste/haas_server/.venv/bin/python"
check "PyPI" curl -sfI -m 10 https://pypi.org/simple/numpy/
check "Haas-ASR のリポジトリ" timeout 20 git ls-remote --exit-code https://github.com/third-intelligence/Haas-ASR HEAD
check "Haas-ja-v1.5 のモデル" curl -sf -m 10 https://huggingface.co/api/models/third-intelligence/Haas-ja-v1.5

exit "$FAILED"
