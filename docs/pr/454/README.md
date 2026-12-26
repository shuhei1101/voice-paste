# MOD-152 の結果が見つからない状態の名前を、実装と同じ not_found に修正する

## 概要

モジュール構成の設計書 MOD-152 にある、結果が見つからない状態の名前を、実装と同じ `not_found` に修正する。

## 背景

[Issue #453](https://github.com/shuhei1101/voice-paste/issues/453) の不一致。
MOD-152 は `lost`、MOD-137 と実装は `not_found` を使用している。
[#452](https://github.com/shuhei1101/voice-paste/pull/452) のレビューで、対象外の逸脱として見つかった。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（外の端末の画面）の計画書 |
