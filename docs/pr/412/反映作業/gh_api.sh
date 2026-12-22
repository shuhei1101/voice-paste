# GitHub の API を、再試行つきで呼び出す関数。各作業のスクリプトが読み込む（単独では実行しない）
#
# 値の導き方
# - 1 回の打ち切り 10 秒: gh api の実測の最大値 0.58 秒（2026-12-22 に 3 回）の 10 倍（5.8 秒）を切り上げた値
# - 回数 4 回と間隔 2・4・8 秒: 1 回の呼び出しの最長が 10 × 4 + 14 = 54 秒で、下の合計の上限に収まる
# - 合計の上限 240 秒: スクリプトを起動するコマンドの待ちの上限 300 秒から、安全率 20% を引いた値
GH_CALL_LIMIT_SEC=10
GH_TRIES=4
GH_TOTAL_LIMIT_SEC=240
GH_STARTED_AT=$(date +%s)

# 直前の呼び出しの結果
GH_BODY=
GH_COMMAND=
GH_ERROR=

# 1 回だけ呼び出す。0: 成功、1: 再試行しない失敗、2: 再試行してよい失敗（GH_WAIT_SEC に待つ秒数。空なら既定の間隔）
gh_once() {
  GH_COMMAND="gh api $*"
  GH_WAIT_SEC=
  errfile=$(mktemp)
  code=0
  response=$(timeout "$GH_CALL_LIMIT_SEC" gh api --include "$@" 2>"$errfile") || code=$?
  GH_ERROR=$(cat "$errfile")
  rm -f "$errfile"
  # 1 行目が HTTP の状態、最初の空行までがヘッダー、その後が本文
  response=$(printf '%s\n' "$response" | tr -d '\r')
  status=$(printf '%s\n' "$response" | sed -n '1s/^HTTP[^ ]* \([0-9]*\).*/\1/p')
  headers=$(printf '%s\n' "$response" | sed '/^$/q')
  GH_BODY=$(printf '%s\n' "$response" | sed '1,/^$/d')
  [ "$code" -eq 0 ] && return 0
  [ -n "$GH_ERROR" ] || GH_ERROR="終了コード $code（打ち切りは 124）"

  case "$status" in
    # 応答が無い（接続の失敗・打ち切り）と 5xx: 一時的な失敗
    '' | 5??) return 2 ;;
    403 | 429)
      retry_after=$(printf '%s\n' "$headers" | sed -n 's/^[Rr]etry-[Aa]fter: *\([0-9]*\).*/\1/p')
      remaining=$(printf '%s\n' "$headers" | sed -n 's/^[Xx]-[Rr]ate[Ll]imit-[Rr]emaining: *\([0-9]*\).*/\1/p')
      reset=$(printf '%s\n' "$headers" | sed -n 's/^[Xx]-[Rr]ate[Ll]imit-[Rr]eset: *\([0-9]*\).*/\1/p')
      if [ -n "$retry_after" ]; then
        GH_WAIT_SEC=$retry_after
        return 2
      fi
      if [ "$remaining" = "0" ] && [ -n "$reset" ]; then
        GH_WAIT_SEC=$((reset - $(date +%s) + 1))
        [ "$GH_WAIT_SEC" -gt 0 ] || GH_WAIT_SEC=1
        return 2
      fi
      # レートリミットでない 403: 権限が無い
      return 1
      ;;
    *) return 1 ;;
  esac
}

# 次の呼び出しまで待つ。待つと合計の上限を超える場合は、待たずに失敗にする
gh_wait() {
  elapsed=$(($(date +%s) - GH_STARTED_AT))
  if [ $((elapsed + $1 + GH_CALL_LIMIT_SEC)) -gt "$GH_TOTAL_LIMIT_SEC" ]; then
    GH_ERROR="$GH_ERROR
待ちの合計の上限（$GH_TOTAL_LIMIT_SEC 秒）を超えるため止めました。再試行できる時刻: $(date -d "+$1 seconds" '+%Y-%m-%d %H:%M:%S %Z')"
    return 1
  fi
  sleep "$1"
}

# 読み取り。成功すると GH_BODY に本文が入る
gh_read() {
  try=1
  delay=2
  while :; do
    result=0
    gh_once "$@" || result=$?
    [ "$result" -eq 0 ] && return 0
    { [ "$result" -eq 1 ] || [ "$try" -ge "$GH_TRIES" ]; } && return 1
    gh_wait "${GH_WAIT_SEC:-$delay}" || return 1
    try=$((try + 1))
    delay=$((delay * 2))
  done
}

# 書き込み。gh_write {今の値を GH_BODY に取得する関数} {書き込んだ後の値} {gh api の引数...}
# 再試行の前に今の値を取得し直し、書き込んだ後の値になっていれば成功にする
gh_write() {
  read_current=$1
  desired=$2
  shift 2
  write_try=1
  write_delay=2
  while :; do
    result=0
    gh_once "$@" || result=$?
    [ "$result" -eq 0 ] && return 0
    write_command=$GH_COMMAND
    write_error=$GH_ERROR
    if [ "$result" -eq 1 ] || [ "$write_try" -ge "$GH_TRIES" ]; then
      # 応答だけが失敗した場合に備え、最後にも今の値を確認する
      if [ "$result" -eq 2 ] && "$read_current" && [ "$GH_BODY" = "$desired" ]; then return 0; fi
      GH_COMMAND=$write_command
      GH_ERROR=$write_error
      return 1
    fi
    gh_wait "${GH_WAIT_SEC:-$write_delay}" || return 1
    "$read_current" || return 1
    [ "$GH_BODY" = "$desired" ] && return 0
    write_try=$((write_try + 1))
    write_delay=$((write_delay * 2))
  done
}

# 失敗の結果の行と、実行したコマンドとエラーを出して終わる
gh_fail() {
  echo "$1: failed"
  echo "$GH_COMMAND"
  echo "$GH_ERROR"
  exit 1
}

# リポジトリの権限（admin か push）を確認する
gh_check_permission() {
  gh_read "repos/$REPO" --jq ".permissions.$1" || gh_fail "$2"
  if [ "$GH_BODY" != "true" ]; then
    echo "$2: failed"
    echo "$GH_COMMAND"
    echo "$GH_BODY"
    exit 1
  fi
  echo "$2: ok"
}
