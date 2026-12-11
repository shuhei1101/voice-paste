# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [IF-12 音声を文字に起こす](https://github.com/shuhei1101/voice-paste/blob/0492c89/docs/interface/IF-12.py.yaml) | `POST /transcriptions` | 応答は `text` だけ |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/0492c89/haas_server/src/haas_server/app.py) | 文字起こしの API | `{"text": ...}` を返却する |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 応答 | 変えない。常駐アプリが区切った音声ごとに今の `POST /transcriptions` を呼ぶ | haas_asr の区間の時刻は資料に記載が無く未確認だが、区切ってから変換する方式では使用しない。区切った数だけ増える HTTP の往復の所要時間は PoC で測る |

## テスト結果

なし
