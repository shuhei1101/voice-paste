# 複合ユースケースのシナリオのフロー図の click を、設計書の ID の参照へ置き換える

## 概要

複合ユースケースのシナリオ（SC-10〜13）のフロー図の `click` を、実在しない `../単一ユースケース/*.yaml#...` のパスから、単一ユースケースの設計書を指す `id:{ID}#scenarios[...]` の参照へ置き換える。

## 背景

[Issue #394](https://github.com/shuhei1101/voice-paste/issues/394) の要望。
[#277](https://github.com/shuhei1101/voice-paste/pull/277) で `dev/` を廃止した際に、フロー図の `click` が旧フォルダ `単一ユースケース/` のパスのまま残り、リンクとして機能しない。
同じファイルでも後から追加したシナリオは `id:SC-3#scenarios[...]` の形式で記載している。
作業 PR [#393](https://github.com/shuhei1101/voice-paste/pull/393) の設計レビューで reviewer が対象外の逸脱として報告した（[報告](https://github.com/shuhei1101/voice-paste/pull/393#discussion_r4973184074)）。
#393 はマージせずに close したため、SC-13 の `正常シナリオ（画面で録る）` の 3 行も古いパスのまま残っている。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの複合ユースケースのシナリオの計画書 |
