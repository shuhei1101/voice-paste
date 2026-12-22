#!/usr/bin/env bash
# 常駐アプリの起動ごとのトークンを、Authorization のヘッダーの JSON として標準出力に出す
set -euo pipefail

# トークンのファイルがあるフォルダを標準出力に出す
resolve_data_dir() {
  # 置き場所の指定がある
  if [[ -n "${VOICE_PASTE_DATA_DIR:-}" ]]; then
    printf '%s\n' "$VOICE_PASTE_DATA_DIR"
    return
  fi
  # WSL: 常駐アプリは Windows で動くため、Windows のフォルダを取得する
  if grep -qi microsoft /proc/version 2> /dev/null; then
    local local_app_data
    # Claude Code が打ち切る前に終える
    local_app_data="$(cd /mnt/c && timeout 5 /mnt/c/Windows/System32/cmd.exe /d /c 'echo %LOCALAPPDATA%' 2> /dev/null | tr -d '\r')"
    printf '%s/voice-paste\n' "$(wslpath -u "$local_app_data")"
    return
  fi
  # Linux
  printf '%s/voice-paste\n' "${XDG_DATA_HOME:-$HOME/.local/share}"
}

# 理由を標準エラーに出して終わる
fail() {
  printf '%s。voice-paste を起動してから、接続し直してください\n' "$1" >&2
  exit 1
}

main() {
  local data_dir token_file token
  data_dir="$(resolve_data_dir)" || fail "voice-paste のデータの置き場所を特定できません"
  token_file="$data_dir/api_token"
  [[ -r "$token_file" ]] || fail "トークンのファイルがありません（$token_file）"
  token="$(sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$token_file")"
  [[ -n "$token" ]] || fail "トークンのファイルを読み込めません（$token_file）"
  printf '{"Authorization": "Bearer %s"}\n' "$token"
}

main
