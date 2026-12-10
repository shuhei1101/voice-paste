# basedpyright のベースラインと ruff の per-file-ignores に記録した既存の違反を修正して、両方の記録を空にする

## 概要

#364 で記録して許可した既存の型検査・lint の違反をファイルごとに修正し、basedpyright のベースラインと ruff の `per-file-ignores` の「導入の前からある違反」を空にする。

## 背景

[Issue #369](https://github.com/shuhei1101/voice-paste/issues/369) の要望。[#364](https://github.com/shuhei1101/voice-paste/issues/364)（作業 PR [#368](https://github.com/shuhei1101/voice-paste/pull/368)）で ruff・basedpyright を入れて新規の違反を止め、既存の違反は次の記録で許可した。#368 のスコープ外に「記録を空にし切ること」を残しており、この PR はその後続にあたる。

- `.basedpyright/baseline.json`（142 ファイル・1651 件。`src/` 417 件・`tests/` 1234 件）
- `haas_server/.basedpyright/baseline.json`（3 ファイル・22 件）
- `pyproject.toml` の `[tool.ruff.lint.per-file-ignores]` の「導入の前からある違反」の行（199 ファイル）

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
| [文字起こしワーカー](./文字起こしワーカー.mark.md) | 文字起こしワーカーの計画書 |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
