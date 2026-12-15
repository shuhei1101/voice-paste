# ファイルの文字起こしの結果に、区間ごとの発話の始まりの時刻を追加する

## 概要

ファイルの文字起こしを依頼したシステムが、起こした文字の行ごとに、その行の発話が始まった時刻を受け取れるようにする。

## 背景

[Issue #384](https://github.com/shuhei1101/voice-paste/issues/384) の要望。
依頼元の [shuhei1101/media-transcript#11](https://github.com/shuhei1101/media-transcript/issues/11) は、文字起こしの行ごとに発話の始まりの時刻を付けて書き出す。
media-transcript が使用するファイルの文字起こし（`POST /web/transcriptions` で依頼し、`GET /web/transcriptions/{job_id}` で結果を取得する）の結果は、改行でつないだ文字（`text`）だけで時刻を持たない。
`transcribe` は、エンジンが返却する区間の文字だけを結合し、区間の時刻を捨てている。

連続録音のコールバックには [#344](https://github.com/shuhei1101/voice-paste/issues/344) で区間の時刻を追加したが、ファイルの文字起こしの経路は含まない。
同じ経路の結果には [#375](https://github.com/shuhei1101/voice-paste/issues/375) で話者分離と改行を追加しており、時刻はその行にそろえる。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
| [文字起こしワーカー](./文字起こしワーカー.mark.md) | 文字起こしワーカーの計画書 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
