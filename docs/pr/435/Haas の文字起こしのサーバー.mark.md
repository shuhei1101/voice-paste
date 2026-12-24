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

関係する単体テストは無い。
変更は `files.yml` のメタデータのみで、規約『V字モデル』の対応表で単体テストに対応するモジュール構成と実装を変更していない。

関係する結合テストは無い。
実行範囲の判定は、[常駐アプリ](./常駐アプリ.mark.md) の計画書にある表に記載する。
