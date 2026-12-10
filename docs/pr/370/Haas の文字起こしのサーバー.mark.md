# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| 実装 | [haas_server/.basedpyright/baseline.json](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/.basedpyright/baseline.json) | サーバーのベースライン | 22 件（app.py 7・audio.py 5・main.py 10） |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/app.py) | 文字起こしの API | ruff の EM101・FAST002・G004・TC002・TC003 |
| 実装 | [haas_server/src/haas_server/audio.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/audio.py) | 音声の読み込み | ruff の EM101・EM102 |
| 実装 | [haas_server/src/haas_server/main.py](https://github.com/shuhei1101/voice-paste/blob/develop/haas_server/src/haas_server/main.py) | 起動とモデルの読み込み | ruff の G004 |
| ドキュメント | [docs/module/MOD-99.py.yaml](https://github.com/shuhei1101/voice-paste/blob/develop/docs/module/MOD-99.py.yaml)・[MOD-101](https://github.com/shuhei1101/voice-paste/blob/develop/docs/module/MOD-101.py.yaml) | app.py・main.py のモジュール構成 | `Any` を型へ置き換える関数の型 |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| `Any` | haas_asr・NeMo のモデルなど型の無い値は境界で包んで理由のコメントを付け、それ以外は型に置き換える | 検査は haas_asr・NeMo の無い環境のまま |
| ruff の規則 | FAST002 は FastAPI の `Annotated` の依存の書き方に直す。ほかは常駐アプリと同じ方針 | API の入出力は変えない |

## テスト結果

単体テスト・lint の結果と結合テストの実行範囲は、[常駐アプリの計画書](常駐アプリ.mark.md#テスト結果) の `## テスト結果` にまとめて記載する（Haas の文字起こしのサーバーの単体テストも `tests/unit/` の全実行に含む）。
