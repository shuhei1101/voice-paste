# 外の端末の文字起こしの画面を React にし、UI 部品とスタイルを Mantine で作る

## 概要

外の端末の文字起こしの画面（SCR-6）と取り消せない操作の確認（SCR-4）を React で作り直し、UI 部品とスタイルを Mantine で作る。

## 背景

[Issue #387](https://github.com/shuhei1101/voice-paste/issues/387) の要望。
[shuhei1101/knowledge#675](https://github.com/shuhei1101/knowledge/issues/675)（[PR #676](https://github.com/shuhei1101/knowledge/pull/676)）で、画面の UI 部品の優先順を「mdmark の部品 → Mantine → Mantine に無い部品だけ別の手段」にし、スタイルを Mantine の仕組み 1 つにそろえる規約へ書き換えた。
今の画面（`src/voice_paste/server/web/`）は、素の TypeScript（`app.ts` を `tsc` で `app.js` に生成）と手書きの CSS で作られている。
画面は [#92](https://github.com/shuhei1101/voice-paste/issues/92) で作り、[#175](https://github.com/shuhei1101/voice-paste/issues/175)・[#346](https://github.com/shuhei1101/voice-paste/issues/346)・[#381](https://github.com/shuhei1101/voice-paste/issues/381) で機能を追加し、[#353](https://github.com/shuhei1101/voice-paste/issues/353) で画面設計書を記載し直した。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
