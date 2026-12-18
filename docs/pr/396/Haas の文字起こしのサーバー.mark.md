# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| 設定 | [haas_server/pyproject.toml](https://github.com/shuhei1101/voice-paste/blob/edf5a31/haas_server/pyproject.toml) | サーバーの ruff の設定 | `extend = "../pyproject.toml"` で直下の設定を継ぎ、`target-version` のみを上書きする |
| 実装 | [haas_server/src/haas_server/](https://github.com/shuhei1101/voice-paste/tree/edf5a31/haas_server/src/haas_server) | サーバーのコード | 追加する規則の違反は 0 件（2026-12-18 に ruff 0.17.6 で測定） |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| ruff の設定 | 直下の `select`・`preview`・`explicit-preview-rules`・`banned-api` の追加を `extend` で継ぐ。`haas_server/pyproject.toml` は変えない | `tests/integration/haas_server/` の違反は常駐アプリの計画書の `tests/` の方針で扱う |

## テスト結果

単体テスト・lint の結果は、[常駐アプリの計画書](./常駐アプリ.mark.md#テスト結果) の `## テスト結果` にまとめて記載する。
