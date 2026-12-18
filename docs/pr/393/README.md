# 外の端末の文字起こしの画面で、結果の行ごとに発話の始まりの時刻を表示する

## 概要

外部の端末から文字起こしの画面を使用するユーザーが、起こした文字を行ごとに発話の始まりの時刻と並べて確認できるようにする。

## 背景

[Issue #388](https://github.com/shuhei1101/voice-paste/issues/388) の要望。
[PR #385](https://github.com/shuhei1101/voice-paste/pull/385)（起点 [Issue #384](https://github.com/shuhei1101/voice-paste/issues/384)）で、結果の取得 API（`GET /web/transcriptions/{job_id}`）の応答に行ごとの文字と発話の始まりの時刻（`lines`）を追加した。
画面は [PR #389](https://github.com/shuhei1101/voice-paste/pull/389) で React と Mantine に作り直したが、今も応答の `text` だけを表示し、`lines` を使用していない。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
