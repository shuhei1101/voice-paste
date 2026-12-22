#!/usr/bin/env bash
# リポジトリの直下で叩く。WSL の中のサーバーの環境を haas_server/uv.lock に合わせ、Haas-ja-v1.5 のモデルを取得する
# 動いているサーバーは止めない（常駐アプリの次の起動で、新しい環境と v1.5 のモデルを読み込む）
set -uo pipefail

export UV_PROJECT_ENVIRONMENT="$HOME/.local/share/voice-paste/haas_server/.venv"
SNAPSHOTS="$HOME/.cache/huggingface/hub/models--third-intelligence--Haas-ja-v1.5/snapshots"

# 前提確認
if [ $# -gt 1 ] || { [ $# -eq 1 ] && [ "$1" != "--dry-run" ]; } \
  || ! uv --version > /dev/null 2>&1 \
  || ! grep -A1 '^name = "haas-asr"$' haas_server/uv.lock | grep -q '^version = "1\.5\.0"$'; then
  echo "前提確認: failed"
  echo "引数は無しか --dry-run だけ。uv が使用でき、haas_server/uv.lock の haas-asr が 1.5.0 であること"
  exit 1
fi
echo "前提確認: ok"

# 計画（--dry-run もここを通る）
ENV_CHANGES=1
if uv sync --project haas_server --frozen --check > /dev/null 2>&1; then
  ENV_CHANGES=0
fi
MODEL_CHANGES=1
if ls "$SNAPSHOTS"/*/Haas-ja-v1.5.nemo > /dev/null 2>&1; then
  MODEL_CHANGES=0
fi
if [ "${1:-}" = "--dry-run" ]; then
  if ! uv sync --project haas_server --frozen --dry-run 2>&1; then
    echo "環境の更新: failed"
    exit 1
  fi
  if [ "$ENV_CHANGES" -eq 1 ]; then echo "環境の更新: changed"; else echo "環境の更新: skipped"; fi
  if [ "$MODEL_CHANGES" -eq 1 ]; then echo "モデルの取得: changed"; else echo "モデルの取得: skipped"; fi
  exit 0
fi

# 適用
if [ "$ENV_CHANGES" -eq 0 ]; then
  echo "環境の更新: skipped"
elif uv sync --project haas_server --frozen; then
  echo "環境の更新: changed"
else
  echo "環境の更新: failed"
  exit 1
fi
if [ "$MODEL_CHANGES" -eq 0 ]; then
  echo "モデルの取得: skipped"
elif "$UV_PROJECT_ENVIRONMENT/bin/python" -c "from huggingface_hub import hf_hub_download; print(hf_hub_download('third-intelligence/Haas-ja-v1.5', 'Haas-ja-v1.5.nemo'))"; then
  echo "モデルの取得: changed"
else
  echo "モデルの取得: failed"
  exit 1
fi
