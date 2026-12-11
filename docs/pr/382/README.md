# 外の端末の文字起こしの画面で話者分離と改行を選べるようにする

## 概要

外の端末の文字起こしの画面で、音声を送信する前に話者分離と改行を選べるようにする。

## 背景

[Issue #381](https://github.com/shuhei1101/voice-paste/issues/381) の要望。
[PR #376](https://github.com/shuhei1101/voice-paste/pull/376) で、ブラウザの音声を受け付ける API に話者分離（`diarize`）と改行（`line_breaks`）の欄と、エンジンの対応の可否を返却する `GET /web/engine` を追加した。
外の端末の文字起こしの画面にはこの選択欄がまだ無く、画面からは選べない。
同じ区画には [#175](https://github.com/shuhei1101/voice-paste/issues/175) で用語集のプリセットの選択欄を追加している。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
