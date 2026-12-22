# ルール索引のエントリを project-index の write_docs・delete_docs で直コミットできるようにする

## 概要

ルール索引 `rules.yaml` のエントリを、project-index の `write_docs`・`delete_docs` で検査つきで直コミットできるようにする。

## 背景

[Issue #403](https://github.com/shuhei1101/voice-paste/issues/403) の要望。
rule-inject は、索引エントリの直コミットを project-index の `write_docs`・`delete_docs` で提供すると決めた（[shuhei1101/rule-inject#197](https://github.com/shuhei1101/rule-inject/issues/197)）。
このリポジトリの `project-index.yaml` には、索引を配信する行・検査・直コミットの許可が無い。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [反映作業](./反映作業/index.yaml) | 端末設定への直コミットの許可の登録 |
