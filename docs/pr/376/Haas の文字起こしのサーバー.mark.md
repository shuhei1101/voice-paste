# Haas の文字起こしのサーバー

## 現状

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [IF-12 音声を文字に起こす](https://github.com/shuhei1101/voice-paste/blob/0492c89/docs/interface/IF-12.py.yaml) | `POST /transcriptions` | 応答は `text` だけ |
| 実装 | [haas_server/src/haas_server/app.py](https://github.com/shuhei1101/voice-paste/blob/0492c89/haas_server/src/haas_server/app.py) | 文字起こしの API | `{"text": ...}` を返却する |

## 変更方針

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 応答 | 区間ごとの文字と開始・終了の時刻を返却する | haas_asr が区間の時刻を出せるかは PoC 検証で確認する。出せなければ Haas の対応の可否を偽にする |
| 互換 | 常駐アプリと同じリポジトリで同時に変えるため、旧の応答は残さない | - |

## テスト結果

なし
