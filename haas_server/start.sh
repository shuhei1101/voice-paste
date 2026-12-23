#!/usr/bin/env bash
# wsl.exe の -e bash は .profile を読まず uv が見つからないため、環境の python を絶対パスで起動する。
cd "$(dirname "$0")/src" || exit 1
command=("$HOME/.local/share/voice-paste/haas_server/.venv/bin/python" -m haas_server.main "$@")
# 待機中にモデルのメモリがスワップへ退避されると次の文字起こしが遅れるため、このサーバーだけスワップを使用しない。
no_swap=(systemd-run --user --scope --quiet --collect -p MemorySwapMax=0 --)
# ユーザーの systemd を使用できない環境では、制限なしで起動する。
if "${no_swap[@]}" true 2>/dev/null; then
  exec "${no_swap[@]}" "${command[@]}"
fi
exec "${command[@]}"
