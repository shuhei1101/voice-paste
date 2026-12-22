# CI

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [テスト実行方法（TP-1）](https://docs.shuhdev.com/voice-input/docs/test-procedure/TP-1.yaml?rev=develop) | テストの層ごとの実行コマンド | 更新対象。TL-1・TL-2・TL-7 の `run_runner` は、`gh run watch` が 0 以外で終わると `status` を確認せずに `rc=1` とし、ログの取得へ進む |
| ドキュメント | [テストの全件実行（IF-15）](https://docs.shuhdev.com/voice-input/docs/interface/IF-15.yaml?rev=develop) | workflow の入力・制約・フロー | 更新しない |
| 実装 | [.github/workflows/test.yml](https://github.com/shuhei1101/voice-paste/blob/develop/.github/workflows/test.yml) | テストの全件実行の workflow | 更新しない。層ごとの `timeout-minutes` を待機の上限の元にする |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 待機の再開 | `gh run watch` が戻るたびに `gh run view --json status,conclusion` で状態を取得し、`completed` でなければ 30 秒空けて `gh run watch` からやり直す | [knowledge の記載例](https://github.com/shuhei1101/knowledge/blob/9586ec000e4dc49c2ec4112d700f403c1c5ef1d3/schemas/design/test_procedure.schema.yaml)と同じ方式。`gh` の呼び出しには `timeout` を付ける |
| 待機の上限 | TL-1 は 5220 秒、TL-2 は 1860 秒、TL-7 は 1200 秒 | 超過時は実行の ID を標準エラーに出力し、終了コード 1 で終える |
| ログの取得 | 成果物 `test-log` の取得を 30 秒間隔で最大 3 回試し、取得できなければ `gh run view --log-failed` で出力する | 一時的なエラーでテスト結果のログを失わないようにする。どちらでもログを取得できない場合は、実行の ID を標準エラーに出力し、終了コード 1 で終える |
| 終了コード | `status` と `conclusion` が `completed success` の場合のみ 0 にする | - |
| 動作確認 | `gh` を置き換えたスクリプトで、途中停止・上限の超過・`conclusion` の失敗・成果物の取得の失敗を確認する。続けて TL-2 の `run_runner` を作業ブランチで 1 回実行し、集計の行と終了コードを確認する | 自動テストは追加しない（コードを変更しないため） |

## テスト結果

### 単体

なし。
変更したファイルはテスト実行方法と PR ドキュメントのみで、対応する単体テストが無い。

### 結合

なし。
結合テストの対象のコードを変更していない。

### 動作確認

ログ: `テスト結果/20261223025515_8b0f43f_動作確認.log`

| 確認 | 対象 | 結果 | 補足 |
| --- | --- | --- | --- |
| 途中停止なし | TL-1・TL-2・TL-7（`gh` の模擬） | ✓ | 終了コード 0 |
| `gh run watch` の途中停止 | 同上 | ✓ | 30 秒空けて待機を再開し、終了後のログを出力して終了コード 0 |
| 途中停止の後に `conclusion` が `failure` | 同上 | ✓ | ログを出力して終了コード 1 |
| 上限の超過 | 同上 | ✓ | 実行の ID を標準エラーに出力して終了コード 1 |
| 成果物の取得が 2 回失敗 | 同上 | ✓ | 3 回目で取得して終了コード 0 |
| 成果物なし | 同上 | ✓ | `--log-failed` の出力に切り替えて終了コード 1 |
| 成果物も `--log-failed` も取得不可 | 同上 | ✓ | 実行の ID を標準エラーに出力して終了コード 1 |
| ランナーでの実行 | TL-2（`tests/integration/test_list_glossaries.py`） | ✓ | 5 テスト pass・終了コード 0（[実行 51128694280](https://github.com/shuhei1101/voice-paste/actions/runs/51128694280)） |
