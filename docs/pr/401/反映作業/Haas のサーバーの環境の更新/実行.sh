#!/bin/sh
# リポジトリの直下で叩く。WSL の中のサーバーの環境を haas_server/uv.lock に合わせ、av を 18.1.1 以上にする
# 動いているサーバーは止めない（常駐アプリの次の起動で新しい環境を読み込む）
set -u

export UV_PROJECT_ENVIRONMENT="$HOME/.local/share/voice-paste/haas_server/.venv"

# 前提確認
if [ $# -gt 1 ] || { [ $# -eq 1 ] && [ "$1" != "--dry-run" ]; }; then
  echo "前提確認: failed"
  echo "引数は無しか --dry-run だけ"
  exit 1
fi
if ! OUT=$(uv --version 2>&1); then
  echo "前提確認: failed"
  echo "uv --version"
  echo "$OUT"
  exit 1
fi
LOCKED=$(grep -A1 '^name = "av"$' haas_server/uv.lock | sed -n 's/^version = "\(.*\)"$/\1/p')
case "$LOCKED" in
  18.1.0 | "") LOCK_OK=0 ;;
  18.*) LOCK_OK=1 ;;
  *) LOCK_OK=0 ;;
esac
if [ "$LOCK_OK" -eq 0 ] || [ "$(printf '%s\n' 18.1.1 "$LOCKED" | sort -V | head -n 1)" != "18.1.1" ]; then
  echo "前提確認: failed"
  echo "haas_server/uv.lock の av が 18.1.1 以上 19 未満でない（$LOCKED）"
  exit 1
fi
echo "前提確認: ok"

# 計画（--dry-run もここを通る）
if uv sync --project haas_server --frozen --check > /dev/null 2>&1; then
  echo "環境の更新: skipped"
  exit 0
fi
if ! uv sync --project haas_server --frozen --dry-run 2>&1; then
  echo "環境の更新: failed"
  echo "uv sync --project haas_server --frozen --dry-run"
  exit 1
fi
if [ "${1:-}" = "--dry-run" ]; then
  echo "環境の更新: changed"
  exit 0
fi

# 適用
if uv sync --project haas_server --frozen 2>&1; then
  echo "環境の更新: changed"
else
  echo "環境の更新: failed"
  echo "uv sync --project haas_server --frozen"
  exit 1
fi
