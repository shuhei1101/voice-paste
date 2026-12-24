# design-schemas のタグを v16.0.0 へ上げ、画面設計 SCR-1・SCR-10 の画像の要素から overflow を削除する

## 概要

設計書の検査に使用する knowledge のスキーマを `design-schemas/v16.0.0` へ上げ、文字の長さを持たない画像の要素から `overflow` を削除する。

## 背景

[Issue #430](https://github.com/shuhei1101/voice-paste/issues/430) の要望。
今参照している `design-schemas/v14.1.2` は画像の要素にも `overflow` を必須にしているため、トレイのアイコンと波形に、意味を持たない `overflow` を記載している。
[knowledge#794](https://github.com/shuhei1101/knowledge/pull/794) が画像を必須から除外し、`design-schemas/v16.0.0` に含まれた。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
