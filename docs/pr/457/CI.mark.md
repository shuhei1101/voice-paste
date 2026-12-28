# CI

## 現状

<!-- table: {"kind": "data"} -->

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [テストの全件実行](https://docs.shuhdev.com/voice-input/docs/interface/IF-15.yaml?rev=develop) | ジョブとテスト 1 件の上限の制約 | 更新対象 |
| ドキュメント | [テスト実行方法](https://docs.shuhdev.com/voice-input/docs/test-procedure/TP-1.yaml?rev=develop) | ランナーでの実行の待機 | 更新対象 |
| 実装 | [.github/workflows/test.yml](https://github.com/shuhei1101/voice-paste/blob/develop/.github/workflows/test.yml) | テストの全件実行の workflow | 更新対象 |
| テスト | [tests/e2e/workflow/test_test_yml.py](https://github.com/shuhei1101/voice-paste/blob/develop/tests/e2e/workflow/test_test_yml.py) | workflow の E2E テスト | `COMPLETION_LIMIT_SEC` が 82 分から導かれている |

<!-- /table -->

## 変更方針

<!-- table: {"kind": "data"} -->

| 対象 | 待機対象 | 変更前 | 変更後の案 | 根拠・変更しない理由 |
| --- | --- | --- | --- | --- |
| `test.yml` の `--timeout` | テスト 1 件の完了（無出力の時間） | `unit` 190 秒・`integration` 110 秒 | `unit` 300 秒・`integration` 120 秒 | 出力間隔の実測の最大 19 秒・11 秒の 10 倍を、区切りのよい値に切り上げる |
| `test.yml` の `--testTimeout` | 画面のテスト 1 件の完了 | 30 秒 | 30 秒 | 下限値の 10 秒を満たす。最も長く待つ録音のテスト（約 3 秒）の 10 倍 |
| `test.yml` の `timeout-minutes` | ジョブの完了 | `unit` 82 分・`integration` 26 分・`frontend-unit` 15 分 | `unit` 90 分・`integration` 30 分・`frontend-unit` 15 分 | `unit`・`integration` は実測の 10 倍で決めた値を、区切りのよい値に切り上げる。`frontend-unit` は、全件実行の実測 41 秒の 10 倍より長い下限値 10 分に、導入の余裕を加えた値で、変更しない |
| テスト実行方法の `run_runner` の全体の上限 | ジョブの完了とランナーの割り当て | 5,220 秒・1,860 秒・1,200 秒 | 内側の `timeout-minutes` から再導出 | 入れ子の外側。加算している 5 分が余裕の基準を満たすかを設計で確認する |
| テスト実行方法の `gh run view`・`gh run download` | GitHub の応答 | 120 秒 | 120 秒 | ネットワークの応答の下限値 60 秒を満たす |
| テスト実行方法の、開始した実行を参照できるまでの待ち | GitHub への反映 | 1 秒間隔で 10 回 | 60 秒 | ネットワークの応答の下限値を使用する |

<!-- /table -->

CI とテストの値は、ユーザー設定での上書きの対象外にする。
利用者の端末で動作せず、値の原本が workflow とテスト実行方法にあるため。

## テスト結果

なし（テスト作成・実装の工程で記入する）
