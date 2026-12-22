# workflow の E2E テストが実行の完了を待つ確認間隔を 30 秒に広げる

## 概要

workflow の E2E テストが、30 秒間隔で GitHub Actions の実行の完了を待つ。

## 背景

[Issue #417](https://github.com/shuhei1101/voice-paste/issues/417) の要望。
今は `gh run view` を 10 秒ごとに繰り返しており、ユーザーが指示した下限（30 秒）を満たさない。
GitHub API の上限（1 時間 5,000 回）は全リポジトリ・全エージェントで共有しており、2026-12-22 に使い切って AI Monitor のモニターが停止した。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [CI](./CI.mark.md) | CI の計画書 |
