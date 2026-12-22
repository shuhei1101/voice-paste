#!/bin/sh
# リポジトリの直下で叩く。環境の更新に使用する uv・サーバーの環境・配布元へ読み取りだけでつながるかを確認する
set -u

FAILED=0
check() {
  name="$1"
  shift
  if OUT=$("$@" 2>&1); then
    echo "$name: ok"
  else
    echo "$name: failed"
    echo "$*"
    echo "$OUT"
    FAILED=1
  fi
}

check "uv" uv --version
check "サーバーの環境" test -x "$HOME/.local/share/voice-paste/haas_server/.venv/bin/python"
check "PyPI" curl -sSf -o /dev/null -m 10 https://pypi.org/simple/av/
check "Haas-ASR のリポジトリ" timeout 20 git ls-remote --exit-code https://github.com/third-intelligence/Haas-ASR HEAD

exit "$FAILED"
