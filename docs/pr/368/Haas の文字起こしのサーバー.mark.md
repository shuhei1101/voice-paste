# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| 実装 | [haas_server/pyproject.toml](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/pyproject.toml) | サーバーの依存 | `[tool.ruff]`・`[tool.pyright]` が無く、dev の依存にも無い |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/app.py) | 文字起こしの API | `Any` 5 か所 |
| 実装 | [haas_server/src/haas_server/main.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/main.py) | 起動とモデルの読み込み | `Any` 5 か所 |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 検査の設定 | `haas_server/pyproject.toml` に ruff・basedpyright の設定を記載し、lint 層で検査する | haas_asr・NeMo は単体テストと同じく無い環境で検査する。型の無い import の扱いは basedpyright の設定で決める |
| `Any` | haas_asr のモデルなど型の無い外部ライブラリの値は理由のコメントを付け、それ以外は型に置き換える | 挙動は変えない |

## テスト結果

単体・lint の結果と結合テストの実行範囲は [常駐アプリ](./常駐アプリ.mark.md) の `## テスト結果` にまとめて記載した（同じ単体テストの全件実行と lint の層で検査した）。
