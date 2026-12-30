# 管理用の YAML に行の無いファイル 26 件と、LLM-1 の visibility の欠けを解消する

## 概要

project-index の管理用の YAML に無いファイル 26 件の行と、`LLM-1` の `visibility` を追加する。

## 背景

[Issue #470](https://github.com/shuhei1101/voice-paste/issues/470) の要望。
[PR #469](https://github.com/shuhei1101/voice-paste/pull/469) の現状調査で、索引の同期の欠けを確認した。
行の無いファイルは、project-index の検索と関連の参照の対象にならない。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 管理用の YAML と `LLM-1` の計画書 |
