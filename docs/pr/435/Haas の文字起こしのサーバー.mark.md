# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [files.yml](https://docs.shuhdev.com/voice-input/files.yml?rev=develop) | リポジトリ直下などにあるファイルのメタデータ | `haas_server/start.sh` の行に `action:起動` がある |
| ドキュメント | [tests/files.yml](https://docs.shuhdev.com/voice-input/tests/files.yml?rev=develop) | テストコードのメタデータ | `integration/haas_server/test_shutdown.py` の行に `action:停止` がある |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| `action:` のタグ | 2 行から削除し、他のキーと並びは維持する | `haas_server/src/files.yml` には該当する行が無い |

## テスト結果

なし
