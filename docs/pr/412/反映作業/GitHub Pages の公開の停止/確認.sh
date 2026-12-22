#!/bin/sh
set -eu

# shellcheck source=docs/pr/412/反映作業/gh_api.sh
. "$(dirname "$0")/../gh_api.sh"
REPO=shuhei1101/voice-paste
# 公開の状態を GH_BODY に取得する（公開中は「ブランチ:フォルダ」、停止済みは none）
read_pages() {
  if gh_read "repos/$REPO/pages" --jq '.source.branch + ":" + .source.path'; then return 0; fi
  [ "$status" = "404" ] || return 1
  GH_BODY=none
}

read_pages || gh_fail "公開の状態"
if [ "$GH_BODY" = "none" ]; then
  echo "公開の状態（$GH_BODY）: ok"
else
  echo "公開の状態（$GH_BODY）: failed"
  exit 1
fi
