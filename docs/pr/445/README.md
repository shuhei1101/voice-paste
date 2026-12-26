# 外の端末の文字起こしの画面の色・太さの指定を、Mantine の style props から CSS Modules へ移す

## 概要

外の端末の文字起こしの画面で、色・太さ・大きさの指定を規約どおり CSS Modules へ移す。
利用者に見える画面の見た目は変えない。

## 背景

[Issue #444](https://github.com/shuhei1101/voice-paste/issues/444) の要望。
[#389](https://github.com/shuhei1101/voice-paste/pull/389) の React への移行で作成した部品が、規約『Mantine のスタイル』に反して、色・太さ・大きさを style props で指定している。
[#443](https://github.com/shuhei1101/voice-paste/pull/443) のレビューで対象外の逸脱として見つかり、別の Issue に分けた。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（外の端末の画面）の計画書 |
