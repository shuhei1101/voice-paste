#!/bin/sh
set -eu

# shellcheck source=docs/pr/412/反映作業/gh_api.sh
. "$(dirname "$0")/../gh_api.sh"
REPO=shuhei1101/voice-paste
# 説明文と Web サイトの URL を、改行でつないで GH_BODY に取得する
read_about() {
  gh_read "repos/$REPO" --jq '"説明文: " + (.description // "") + "\nWeb サイト: " + (.homepage // "")'
}
# README の見出しの直下の 1 文を取り出す
read_desired() {
  desired=$(sed -n '3p' README.md)
  if [ "$(sed -n '1p' README.md)" != "# voice-paste" ] || [ -z "$desired" ]; then
    echo "$1: failed"
    echo "README.md の 1 行目が見出し、3 行目が説明の 1 文ではありません"
    exit 1
  fi
  desired_about="説明文: $desired
Web サイト: "
}

# 前提確認
if [ $# -gt 1 ] || { [ $# -eq 1 ] && [ "$1" != "--dry-run" ]; }; then
  echo "前提確認: failed"
  exit 1
fi
read_desired "前提確認"
read_about || gh_fail "前提確認"
current=$GH_BODY
echo "前提確認: ok"

# 計画（--dry-run もここを通る）
if [ "$current" = "$desired_about" ]; then
  echo "説明文と Web サイトの書き換え: skipped"
  exit 0
fi
echo "--- repos/$REPO"
printf '%s\n' "$current" | sed 's/^/-/'
printf '%s\n' "$desired_about" | sed 's/^/+/'
if [ "${1:-}" = "--dry-run" ]; then
  echo "説明文と Web サイトの書き換え: changed"
  exit 0
fi

# 適用
gh_write read_about "$desired_about" -X PATCH "repos/$REPO" -f description="$desired" -f homepage= || gh_fail "説明文と Web サイトの書き換え"
echo "説明文と Web サイトの書き換え: changed"
