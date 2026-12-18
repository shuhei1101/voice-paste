# ruff の select を pyproject.toml 標準テンプレートにそろえる（PLC2701・PLW1514・TID251 と banned-api）

## 概要

ruff の lint を knowledge の規約『pyproject.toml 標準テンプレート』の `select` にそろえ、他モジュールの `_` 付きシンボルの import・encoding を明示しない入出力・このリポジトリで使用しない API の呼び出しで失敗させる。

## 背景

[Issue #392](https://github.com/shuhei1101/voice-paste/issues/392) の要望。
knowledge の規約『pyproject.toml 標準テンプレート』（`python-packaging-pyproject`）の `[tool.ruff.lint]` は `select` に `PLC2701`・`PLW1514`・`TID251` を含め、`[tool.ruff.lint.flake8-tidy-imports.banned-api]` に使用しない API を挙げる。
`origin/develop` の `pyproject.toml` にはどちらも無い。

[#390](https://github.com/shuhei1101/voice-paste/issues/390)（作業 PR [#391](https://github.com/shuhei1101/voice-paste/pull/391)）で型検査の規則（`PGH003`・`FBT`）をそろえた際に、型検査に該当しないためスコープ外にした項目。
#391 のマージ後の `select`・`per-file-ignores` を土台にする。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリ（ワーカーの呼び出しとテストを含む）の計画書 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
