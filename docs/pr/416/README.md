# フォルダ構成の設計書 LAY-1 と import の並びを修正し、設計書の検証と lint の違反を解消する

## 概要

フォルダ構成の設計書 `LAY-1` を実体に合わせ、単体テスト 1 ファイルの import の並びを修正して、設計書の検証と `ruff check .` の違反を 0 件にする。

## 背景

[Issue #415](https://github.com/shuhei1101/voice-paste/issues/415)（[#413](https://github.com/shuhei1101/voice-paste/issues/413)・[#414](https://github.com/shuhei1101/voice-paste/issues/414) の親）の要望。
どちらの違反も develop に残っており、検証と lint を実行する作業 PR のたびに、対象外の違反であることの確認が必要になる。
[PR #412](https://github.com/shuhei1101/voice-paste/pull/412) が、対象外として 2 件の Issue に切り出した。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
