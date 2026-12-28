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
| `test.yml` の `--timeout` | テスト 1 件の完了（無出力の時間） | `unit` 190 秒・`integration` 110 秒 | どちらも 60 秒 | 出力間隔の実測は最大 19 秒・11 秒。ランナーと手元の速度の差と負荷の余裕を加える。変更前の値は、止まったテストに気づくのが遅い |
| `test.yml` の `--testTimeout` | 画面のテスト 1 件の完了 | 30 秒 | 30 秒 | 最も長く待つ録音のテスト（約 3 秒）に、ブラウザの起動の遅れの余裕を加えた値。変更しない |
| `test.yml` の `timeout-minutes` | ジョブの完了 | `unit` 82 分・`integration` 26 分・`frontend-unit` 15 分 | `unit` 20 分・`integration` 20 分・`frontend-unit` 10 分 | ランナーの実測は、`unit` の全件が最大 608 秒、`frontend-unit` の全件が 41 秒。`integration` のランナーの全件の実測は無く、一部（127 件）で 185 秒のため、全件実行の際に見直す |
| テスト実行方法の `run_runner` の全体の上限 | ジョブの完了とランナーの割り当て | 5,220 秒・1,860 秒・1,200 秒 | 1,500 秒・1,500 秒・900 秒 | 入れ子の外側。ランナーの割り当ての待ちとして 5 分を加算する |
| テスト実行方法の `gh run view`・`gh run download` | GitHub の応答 | 120 秒 | 120 秒 | 実測が無いため、変更前の値を維持する。ログの取得が遅い場合を見込む |
| テスト実行方法の、開始した実行を参照できるまでの待ち | GitHub への反映 | 1 秒間隔で 10 回 | 30 秒間隔で 60 秒 | 仮の値。結合テストの実行時に、開始した実行を参照できるまでの時間を計測して見直す |

<!-- /table -->

CI とテストの値は、ユーザー設定での上書きの対象外にする。
利用者の端末で動作せず、値の原本が workflow とテスト実行方法にあるため。

## テスト結果

`test.yml` は actionlint（lint 層）で確認した。
GitHub Actions の利用制限（2027-01-01 まで）によりジョブが開始されないため、作業ブランチでのランナーの実行と、`tests/e2e/workflow/` の E2E テストは実施していない。
変更は秒数と分数の値のみで、手順は変えていない。
