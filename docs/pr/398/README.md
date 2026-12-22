# Haas の既定モデルを Haas-ja-v1.5 に上げ、表記の切り替えとフォーカスモードを設定から選べるようにする

## 概要

文字起こしのエンジンに Haas を選んだユーザーが、Haas-ja-v1.5 の認識精度と句読点の付与で文字起こしを使用できるようにする。
v1.5 の新機能は使用するかを判断し、使用するものを設定から選択できるようにする。

## 背景

[Issue #397](https://github.com/shuhei1101/voice-paste/issues/397) の要望。
2026-12-18 に Haas-ja-v1.0 の後継の [Haas-ja-v1.5](https://huggingface.co/third-intelligence/Haas-ja-v1.5)（Apache License 2.0）が公開された。
既定モデルは [#264](https://github.com/shuhei1101/voice-paste/pull/264) で追加した Haas-ja-v1.0 のままで、固定した haas-asr は v1.5 の推論コードを含まない。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理・新機能の採否・変更箇所の由来 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | サーバーの計画書（haas-asr の更新・既定モデル・要求の項目・PoC の成功条件） |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書（設定のキー・設定画面・要求の送信） |
