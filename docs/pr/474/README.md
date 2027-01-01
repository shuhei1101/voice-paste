# TypeScript のテストの直前に概要と正常系・異常系のコメントを追加し、ESLint で検査する

## 概要

外の端末の画面（`frontend/`）のテストで、何を確認するかをテスト直前のコメントから把握できる。
コメントの記載漏れは、ESLint が違反にする。

## 背景

[Issue #473](https://github.com/shuhei1101/voice-paste/issues/473) の要望。
knowledge の規約『テスト戦略』の `test-function-format-02` は、テスト直前のコメントに概要と（正常系）/（異常系）を記載すると定めている。
[knowledge#838](https://github.com/shuhei1101/knowledge/pull/838) で、このルールを必須のまま維持すると決定した。
`frontend/src` のテスト 157 件のうち 122 件が、このルールに違反している。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（外の端末の画面）の計画書 |
