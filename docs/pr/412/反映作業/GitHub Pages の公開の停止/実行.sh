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

# 前提確認
if [ $# -gt 1 ] || { [ $# -eq 1 ] && [ "$1" != "--dry-run" ]; }; then
  echo "前提確認: failed"
  exit 1
fi
read_pages || gh_fail "前提確認"
current=$GH_BODY
echo "前提確認: ok"

# 計画（--dry-run もここを通る）
if [ "$current" = "none" ]; then
  echo "公開の停止: skipped"
  exit 0
fi
echo "--- repos/$REPO/pages source"
echo "-$current"
echo "+none"
if [ "${1:-}" = "--dry-run" ]; then
  echo "公開の停止: changed"
  exit 0
fi

# 適用
gh_write read_pages none -X DELETE "repos/$REPO/pages" || gh_fail "公開の停止"
echo "公開の停止: changed"
