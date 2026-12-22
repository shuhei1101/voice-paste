# `gh run watch` が途中で停止しても、テスト実行方法の `run_runner` が実行の終了まで待機を再開してから結果を取得する

## 概要

テスト実行方法の `run_runner` が、`gh run watch` の途中停止に影響されず、実行の終了後のログと合否を返す。

## 背景

[Issue #421](https://github.com/shuhei1101/voice-paste/issues/421) の要望。
`gh run watch` は GitHub API の一時的なエラーで実行の終了前に停止することがあり、`run_runner` は workflow が正常でも終了コード 1 で終わる。
テスト実行方法のスキーマの記載例は、[knowledge#760](https://github.com/shuhei1101/knowledge/pull/760) で同じ事象に対応済みである。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [CI](./CI.mark.md) | CI の計画書 |
