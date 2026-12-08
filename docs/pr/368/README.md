# Python の lint・型検査（ruff・pyright）を入れ、Any を段階的に減らす

## 概要

voice-paste の Python（`src/`・`haas_server/`）に ruff と basedpyright を入れて新規の違反を止め、既存の `Any`・`dict[str, Any]` を理由のコメントか型へ置き換えて除外を減らす。

## 背景

[Issue #364](https://github.com/shuhei1101/voice-paste/issues/364) の要望。点検 [#360](https://github.com/shuhei1101/voice-paste/issues/360)（作業 PR [#361](https://github.com/shuhei1101/voice-paste/pull/361)）で、Python に lint も型検査も回っていないことが見つかった。
型検査が無いため、`dict[str, Any]` で受けた引数の取り違えや、一覧のずれ（[#362](https://github.com/shuhei1101/voice-paste/issues/362)）が型に現れない。
設定画面の `collect` の戻り値は設計書に型が無く、公開の関数 `set_nested`・`value_at`・`load_tokens` は設計書に載っていない。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
| [文字起こしワーカー](./文字起こしワーカー.mark.md) | 文字起こしワーカーの計画書 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
