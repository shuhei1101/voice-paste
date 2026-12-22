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

# 停止する前の配信元（develop の docs/）で公開を再開する。マージの前のみ実行する
gh_write read_pages develop:/docs -X POST "repos/$REPO/pages" -f 'source[branch]=develop' -f 'source[path]=/docs' || gh_fail "公開の再開"
echo "公開の再開: changed"
