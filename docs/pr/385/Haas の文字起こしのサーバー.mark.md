# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [IF-12 音声を文字に起こす](https://github.com/shuhei1101/voice-paste/blob/55923b0/docs/interface/IF-12.py.yaml) | `POST /transcriptions` | 応答は `text` だけ |
| ドキュメント | [MOD-99 サーバー / app.py](https://github.com/shuhei1101/voice-paste/blob/55923b0/docs/module/MOD-99.py.yaml) | 文字起こしの API | `{"text": ...}` を返却する |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/55923b0/haas_server/src/haas_server/app.py) | 文字起こしの API | `chunk_sec` で区切って変換し、文字だけを返却する |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 応答 | `text` を残して、文ごとの文字と始まりの時刻（秒）を追加する | `transcribe_longform` は文字だけを返却するため、サーバーで `split_at_quiet_points` で区切り、NeMo の `transcribe(..., timestamps=True)` の文字の時刻を「。？！」で区切った文の最初の文字の時刻に区切りの始まりを追加する（PoC #386 で `transcribe_longform` と文字が一致した） |

## テスト結果

なし
