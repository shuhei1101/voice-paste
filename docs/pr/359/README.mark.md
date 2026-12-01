# 配信元の設定で PR ドキュメント（docs/pr/**）を配信する

## 概要

作業 PR の本文の PR ドキュメント・進捗のリンクを、shuhdev-gateway 経由の dev-docs の画面で開けるようにする。

## 背景

[#358](https://github.com/shuhei1101/voice-paste/issues/358) の要望。
配信元の設定（`project-index.yaml`）の `files_docs` の行の `exclude` が `docs/pr/**` を除外していて、PR ドキュメントを配信していない。配信していない文書のリンクは GitHub のファイルになる。
AI Monitor が PR 本文のリンクを dev-docs の画面にする変更（[shuhei1101/ai-monitor#3880](https://github.com/shuhei1101/ai-monitor/pull/3880)）のスコープ外から切り出した。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と、配信元の設定へ追加する行 |
