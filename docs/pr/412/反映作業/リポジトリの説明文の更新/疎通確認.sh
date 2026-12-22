#!/bin/sh
set -eu

# shellcheck source=docs/pr/412/反映作業/gh_api.sh
. "$(dirname "$0")/../gh_api.sh"
REPO=shuhei1101/voice-paste

# 管理者の権限があるか（説明文の変更に要る）
gh_check_permission admin "管理者の権限"
