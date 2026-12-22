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

# 書き換える前の値
BEFORE='録音・区切り・文字起こし・用語の補正を、ほかのシステムへ提供する音声入力のサービス。'
BEFORE_URL='https://shuhei1101.github.io/voice-paste/'

gh_write read_about "説明文: $BEFORE
Web サイト: $BEFORE_URL" -X PATCH "repos/$REPO" -f description="$BEFORE" -f homepage="$BEFORE_URL" || gh_fail "説明文と Web サイトの書き戻し"
echo "説明文と Web サイトの書き戻し: changed"
