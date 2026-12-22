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

read_desired "説明文と Web サイト"
read_about || gh_fail "説明文と Web サイト"
printf '%s\n' "$GH_BODY"
if [ "$GH_BODY" = "$desired_about" ]; then
  echo "説明文と Web サイト: ok"
else
  echo "説明文と Web サイト: failed"
  exit 1
fi
