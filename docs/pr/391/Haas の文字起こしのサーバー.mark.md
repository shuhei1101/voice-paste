# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| 設定 | [haas_server/pyproject.toml](https://github.com/shuhei1101/voice-paste/blob/7e30ba9/haas_server/pyproject.toml) | サーバーの ruff・basedpyright の設定 | 独自の `[tool.pyright]`（`typeCheckingMode`・`reportExplicitAny`・`pythonVersion`・`pythonPlatform`・`venv`）を持つ。ruff は `extend = "../pyproject.toml"` で直下を継ぐ |
| 実装 | [haas_server/src/haas_server/](https://github.com/shuhei1101/voice-paste/tree/7e30ba9/haas_server/src/haas_server) | サーバーのコード | ベースラインは無い（#370 で削除済み） |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| basedpyright の設定 | `[tool.pyright]` に、直下と同じ 7 項目を追加する | - |
| ruff の設定 | 直下の `select` の追加を `extend` で継ぐ。既存の違反は直下の `per-file-ignores` に `haas_server/` のパスで記録する | - |
| 既存の違反 | `basedpyright -p haas_server --writebaseline` で `haas_server/.basedpyright/baseline.json` を書き出して commit する | lint の層の `basedpyright -p haas_server` も、直下と同じ照合の方法で失敗させる |

## テスト結果

単体テスト・lint の結果は、[常駐アプリの計画書](./常駐アプリ.mark.md#テスト結果) の `## テスト結果` にまとめて記載する（サーバーの単体テストも `tests/unit/haas_server/` として全件実行に含む）。
