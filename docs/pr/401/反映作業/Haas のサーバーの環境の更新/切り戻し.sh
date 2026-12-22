#!/bin/sh
# リポジトリの直下で叩く。サーバーの環境を #401 の前の haas_server/uv.lock（av 18.1.0）へ戻す
set -u

export UV_PROJECT_ENVIRONMENT="$HOME/.local/share/voice-paste/haas_server/.venv"
PREVIOUS=2f1b5e54edc5e4dd113698ae30a825af559afb1e
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

if ! git show "$PREVIOUS:haas_server/pyproject.toml" > "$WORK/pyproject.toml" \
  || ! git show "$PREVIOUS:haas_server/uv.lock" > "$WORK/uv.lock"; then
  echo "更新前の lock の取り出し: failed"
  exit 1
fi
echo "更新前の lock の取り出し: ok"

if uv sync --project "$WORK" --frozen; then
  echo "環境の書き戻し: changed"
else
  echo "環境の書き戻し: failed"
  exit 1
fi
