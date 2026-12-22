#!/usr/bin/env bash
# 常駐アプリの起動ごとのトークンを、Authorization ヘッダーの JSON で出力する
set -euo pipefail
dir_name="${VOICE_PASTE_DATA_DIR_NAME:-voice-paste}"
# WSL_DISTRO_NAME は、常駐のプロセスから起動したセッションに無いことがあるため、カーネルの情報で判定する
cmd_exe=/mnt/c/Windows/System32/cmd.exe
if grep -qi microsoft /proc/version && [[ -x "$cmd_exe" ]]; then
  local_app_data="$(cd /mnt/c && "$cmd_exe" /d /c 'echo %LOCALAPPDATA%' 2> /dev/null | tr -d '\r')"
  token_file="$(wslpath -u "$local_app_data")/$dir_name/api_token"
else
  token_file="${XDG_DATA_HOME:-$HOME/.local/share}/$dir_name/api_token"
fi
token="$(sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$token_file")"
[[ -n "${POC_HELPER_LOG:-}" ]] && date +%T.%N >> "$POC_HELPER_LOG"
printf '{"Authorization": "Bearer %s"}\n' "$token"
