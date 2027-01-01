# テスト関数の書式（docstring の末尾と、関数内の区切りのコメント）を規約に合わせ、lint で検査する

## 概要

テストを参照する開発者が、正常系・異常系の区分と、準備・実行・検証の範囲を記載から把握できる。
記載漏れは lint が違反にする。

## 背景

[Issue #477](https://github.com/shuhei1101/voice-paste/issues/477) の要望。
[Issue #475](https://github.com/shuhei1101/voice-paste/issues/475)（Python）と [Issue #476](https://github.com/shuhei1101/voice-paste/issues/476)（TypeScript）をまとめて対応する。

| 対象 | 規約 | 違反 |
| --- | --- | --- |
| Python の docstring の末尾 | knowledge の『テスト方針』の `test-function-format-01` | 2,071 件中 568 件 |
| TypeScript の関数内の区切り | knowledge の『テスト戦略』の `test-function-format-03` | 157 件中 122 件 |

[PR #474](https://github.com/shuhei1101/voice-paste/pull/474) で追加した、テスト直前のコメントの ESLint の検査を土台にする。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（テストと lint）の計画書 |
