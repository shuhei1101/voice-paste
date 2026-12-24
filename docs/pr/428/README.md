# 外の端末の画面の押せる要素のカーソルを pointer にし、テーマの設定漏れを ESLint で検査する

## 概要

外の端末の画面で、押せる要素にマウスを重ねるとカーソルが `pointer` になる。
テーマの指定が漏れた場合は、ESLint が違反にする。

## 背景

[Issue #427](https://github.com/shuhei1101/voice-paste/issues/427) の要望。
[knowledge#788](https://github.com/shuhei1101/knowledge/pull/788) で、テーマの `cursorType` を `pointer` にする決まりと、設定漏れの検査が規約に追加された。
外の端末の画面のテーマには `cursorType` の指定が無く、Mantine の既定値 `default` が適用されている。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（外の端末の画面）の計画書 |
