# ルール索引のエントリを project-index の write_docs・delete_docs で直コミットできるようにする

## 概要

ルール索引 `rules.yaml` のエントリを、project-index の `write_docs`・`delete_docs` で検査つきで直コミットできるようにする。

## 背景

[Issue #403](https://github.com/shuhei1101/voice-paste/issues/403) の要望。
rule-inject は、索引エントリの直コミットを project-index の `write_docs`・`delete_docs` で提供すると決めた（[shuhei1101/rule-inject#197](https://github.com/shuhei1101/rule-inject/issues/197)）。
このリポジトリの `project-index.yaml` には、索引を配信する行・検査・直コミットの許可が無い。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [反映作業](./反映作業/index.yaml) | 端末設定への直コミットの許可の登録 |

## 実装

<!-- table: {"kind": "data"} -->

| 項目 | 内容 |
| --- | --- |
| 確認した環境 | TP-1 の修正後の手順で起動した隔離サーバー。`direct_commit` は手順に無いため、確認用に追加で重ねた |
| 直コミットの種類 | `describe`（`source`: `voice-input`）の直コミットの種類に `rule_index` が表示された |
| 警告 | 引数なしの `describe` に、`voice-input` の警告は無い |
| エントリの配信 | `rules.yaml` にエントリを 1 件一時的に配置すると、`search_docs`（`kind`: `rule_index`）が `rules.yaml#0` を返却した |
| 違反の無い書き込み | `write_docs`（`dry_run`）の `update` が通った |
| 違反する書き込み | `rule` の場所にファイルが無い `update` が、`rule_index_entry` の違反で断られた |
| 確認していない操作 | `commit` を指定した実際の直コミットと `delete_docs`。索引が空で、対象になるエントリが無い |
| disk の配信元での書き込み | `storage.type: disk` の一時の配信元では、`write_docs` が付ける `updated` をスキーマが許可せず断られる。`voice-input` は Git で管理する配信元のため該当しない |
| 反映作業のスクリプト | [shuhei1101/mdmark#977](https://github.com/shuhei1101/mdmark/pull/977) の同じ作業のスクリプトを元に、対象の配信元とパスを変更した。疎通確認と dry-run を実行し、端末設定が変わらないことを確認した |
| 撮った画面の場面 | `LAY-1` の一番上とスクロールした後（`1280x800`・`768x1024`・`390x844`）。タブとサイドバーに `rule_index` の項目は無く、重なりも無い |

<!-- /table -->

確認の出力は `テスト結果/20261222151454_01757ae_検査.log`。

## テスト結果

### 単体

なし（コードを変えず、変更したファイルを参照する単体テストも無い）

### 結合テストの実行範囲

| 変更したファイル | 結果 | 実行する結合テスト | 結合テストが無いエントリーポイント |
| --- | --- | --- | --- |
| `docs/layout/LAY-1.yaml` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/README.md` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/confirmations.yaml` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/requirements.yaml` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/tasks.yaml` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/テスト結果/20261222151454_01757ae_lint.log` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/テスト結果/20261222151454_01757ae_検査.log` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/index.yaml` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/端末設定の直コミットの許可の登録/common.py` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/端末設定の直コミットの許可の登録/dry-run.log` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/端末設定の直コミットの許可の登録/切り戻し.py` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/端末設定の直コミットの許可の登録/実行.py` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/端末設定の直コミットの許可の登録/疎通確認.py` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/反映作業/端末設定の直コミットの許可の登録/確認.py` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/405/要件.mark.md` | R7（参照する結合テストが無い） | - | - |
| `docs/pr/files.yml` | R7（参照する結合テストが無い） | - | - |
| `docs/test-procedure/TP-1.yaml` | R7（参照する結合テストが無い） | - | - |
| `files.yml` | R7（参照する結合テストが無い） | - | - |
| `project-index.yaml` | R7（参照する結合テストが無い） | - | - |

### 結合

なし（`tests/` に、変更したファイルを参照する結合テストが無い）

### lint

全ての検査に合格した（`テスト結果/20261222151454_01757ae_lint.log`）。
