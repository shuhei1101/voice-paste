#!/usr/bin/env bash
# リポジトリの直下で叩く。サーバーの環境を #398 の前の haas_server/uv.lock（haas-asr 0.1.0）へ戻す。取得したモデルは残す
set -uo pipefail

export UV_PROJECT_ENVIRONMENT="$HOME/.local/share/voice-paste/haas_server/.venv"
PREVIOUS=3527203627b13d637401135ca2e56763278e946f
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
