#!/usr/bin/env bash
# 常駐アプリの起動ごとのトークンを、Authorization のヘッダーの JSON として標準出力に出す
set -euo pipefail

# トークンのファイルを読み込めない場合の案内
readonly RESTART_GUIDE="voice-paste を起動してから、接続し直してください"

# 環境変数の名前に TOKEN・SECRET・PASSWORD・KEY・AUTH を含めない（Claude Code が除いて headersHelper を実行する）

# Windows のコマンドを待つ秒数。Claude Code が 10 秒で打ち切る前に理由を出せるよう、8 秒までにする
readonly WINDOWS_TIMEOUT_ENV="VOICE_PASTE_WINDOWS_COMMAND_TIMEOUT_SEC"
readonly WINDOWS_TIMEOUT_SEC="${VOICE_PASTE_WINDOWS_COMMAND_TIMEOUT_SEC:-5}"

# resolve_data_dir の終了コード: 待つ秒数が範囲外・timeout が上限で打ち切った
readonly EXIT_TIMEOUT_INVALID=2
readonly EXIT_TIMED_OUT=124

# トークンのファイルがあるフォルダを標準出力に出す
resolve_data_dir() {
  # 置き場所の指定がある
  if [[ -n "${VOICE_PASTE_DATA_DIR:-}" ]]; then
    printf '%s\n' "$VOICE_PASTE_DATA_DIR"
    return
  fi
  # WSL: 常駐アプリは Windows で動くため、Windows のフォルダを取得する
  # WSL_DISTRO_NAME は、常駐のプロセスから起動したセッションに無いため、判定に使用しない
  if grep -qi microsoft /proc/version 2> /dev/null; then
    local local_app_data
    [[ "$WINDOWS_TIMEOUT_SEC" =~ ^[1-8]$ ]] || return "$EXIT_TIMEOUT_INVALID"
    # 失敗したら、その終了コードで終わる（上限で打ち切った timeout は 124）
    local_app_data="$(cd /mnt/c && timeout "$WINDOWS_TIMEOUT_SEC" /mnt/c/Windows/System32/cmd.exe /d /c 'echo %LOCALAPPDATA%' 2> /dev/null | tr -d '\r')" || return
    [[ -n "$local_app_data" ]] || return 1
    printf '%s/voice-paste\n' "$(wslpath -u "$local_app_data")"
    return
  fi
  # Linux
  printf '%s/voice-paste\n' "${XDG_DATA_HOME:-$HOME/.local/share}"
}

# 理由を標準エラーに出して終わる
fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

# フォルダを特定できない理由を、resolve_data_dir の終了コードから標準エラーに出して終わる
fail_unresolved() {
  case "$1" in
    "$EXIT_TIMED_OUT")
      fail "Windows のコマンド（cmd.exe）が $WINDOWS_TIMEOUT_SEC 秒以内に終わりませんでした。待つ秒数は環境変数 $WINDOWS_TIMEOUT_ENV（1〜8）で変えられます"
      ;;
    "$EXIT_TIMEOUT_INVALID")
      fail "環境変数 $WINDOWS_TIMEOUT_ENV には 1〜8 の整数を指定してください（今の値: $WINDOWS_TIMEOUT_SEC）"
      ;;
    *)
      fail "voice-paste のデータの置き場所を特定できません。WSL から Windows のコマンド（cmd.exe）を実行できるかを確認してください"
      ;;
  esac
}

main() {
  local data_dir token_file token
  data_dir="$(resolve_data_dir)" || fail_unresolved "$?"
  token_file="$data_dir/api_token"
  [[ -r "$token_file" ]] || fail "トークンのファイルがありません（$token_file）。$RESTART_GUIDE"
  token="$(sed -n 's/.*"token"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$token_file")"
  [[ -n "$token" ]] || fail "トークンのファイルを読み込めません（$token_file）。$RESTART_GUIDE"
  printf '{"Authorization": "Bearer %s"}\n' "$token"
}

main
