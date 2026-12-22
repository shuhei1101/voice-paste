# workflow の E2E テストで、画面の単体テストの層のフローと全ての step の結論を確認する

## 概要

workflow の E2E テストが、`IF-15` の全てのフローと、`test.yml` の全ての step の結論を確認する。

## 背景

[Issue #419](https://github.com/shuhei1101/voice-paste/issues/419) の要望。
[PR #382](https://github.com/shuhei1101/voice-paste/pull/382) と [PR #389](https://github.com/shuhei1101/voice-paste/pull/389) が `test.yml` に step と画面の単体テストの層を追加した際、E2E テストを変更しなかった。
画面の単体テストの層が壊れても、追加した step が誤って実行・スキップされても、E2E テストは失敗しない。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [CI](./CI.mark.md) | CI の計画書 |
