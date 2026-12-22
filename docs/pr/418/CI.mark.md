# CI

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [テストの全件実行（IF-15）](https://docs.shuhdev.com/voice-input/docs/interface/IF-15.yaml?rev=develop) | テストの全件実行の workflow の入力・制約・フロー | 確認間隔の記載は無い。更新しない |
| ドキュメント | [テスト実行方法（TP-1）](https://docs.shuhdev.com/voice-input/docs/test-procedure/TP-1.yaml?rev=develop) | テストの層ごとの実行コマンド | `gh run watch` は `--interval 30` に修正済み。更新しない |
| テスト | [tests/e2e/workflow/test_test_yml.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/e2e/workflow/test_test_yml.py) | IF-15 の対応テスト | `POLL_INTERVAL_SEC` が 10 秒。更新対象 |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| `POLL_INTERVAL_SEC` | 10 を 30 に変更する | 値はユーザーの指示の下限。導出元（全リポジトリで共有する GitHub API の上限が 1 時間 5,000 回）を定数の docstring に記載する |
| 動作確認 | `TP-1` の E2E テスト（`TL-6`）を実行し、全件の pass を確認する | テストケースは追加・変更しない |

## テスト結果

### 単体

なし。

### 結合

なし。
