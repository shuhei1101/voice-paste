# files.yml のソースコードの行から、規約が認めない action: のタグを削除する
## 概要

`files.yml` にあるソースコードの行のタグを、knowledge の規約『タグと用語の登録』が認める `topic:`・`tool:` のみにする。

## 背景

[Issue #434](https://github.com/shuhei1101/voice-paste/issues/434) の要望。
[#433](https://github.com/shuhei1101/voice-paste/pull/433) のレビューで、`tests/files.yml` の 4 行に `action:` のタグが付いていることを、対象外の逸脱として検出した。
[#285](https://github.com/shuhei1101/voice-paste/issues/285) は、コード・テストの行にも設計書と同じ語彙（`action:` を含む）でタグを付けると記載しており、今の規約と食い違うため、今の規約に合わせる。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
