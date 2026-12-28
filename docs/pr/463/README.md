# 設定の設計書 CFG-1 の `settings[].file` を、既定値のファイル `config/defaults.yaml` のパスに修正する

## 概要

設定の設計書を画面で参照する人が、`config/defaults.yaml` にある既定値を「キー一覧」の表で確認できるようにする。

## 背景

[Issue #462](https://github.com/shuhei1101/voice-paste/issues/462) の要望。
[dev-docs#550](https://github.com/shuhei1101/dev-docs/pull/550) で、設定の設計書の画面に、`settings[].file` が指すファイルの既定値を表示する機能が入った。
`CFG-1` は全てのキーの `file` が `settings.yaml` で、リポジトリの直下に該当するファイルが無いため、既定値が表示されない。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 設定の設計書の修正の計画書 |
