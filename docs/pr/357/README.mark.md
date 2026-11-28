# テスト実行方法の補足「画面の起動」に、外の端末の文字起こしの画面（SCR-6）を起動する行を追加する

## 概要

外の端末の文字起こしの画面（画面設計 SCR-6）を変えた作業 PR で、planner と reviewer が、テスト実行方法の補足「画面の起動」の手順で作業ブランチの SCR-6 を開いてアクションを確認できるようにする。

## 背景

[Issue #355](https://github.com/shuhei1101/voice-paste/issues/355) の要望。
reviewer『レビュー』と planner『実装』の「実装した画面の撮影」は、設計書『テスト実行方法』（[docs/test-procedure/TP-1.yaml](https://github.com/shuhei1101/voice-paste/blob/ca6394a/docs/test-procedure/TP-1.yaml)）の補足「画面の起動」の手順で画面を開くが、補足には [作業 PR #354](https://github.com/shuhei1101/voice-paste/pull/354) で追加した開発ドキュメントサーバーの行しか無く、SCR-6 を開けない。
#354 のスコープ外（対応予定 #355）として起票された。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
