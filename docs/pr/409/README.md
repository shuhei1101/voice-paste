# アーキテクチャ図に記載した常駐アプリとワーカーの Python バージョンを 3.14 に修正する

## 概要

アーキテクチャ図に記載した常駐アプリ・文字起こしワーカー・話者分離ワーカーの `runtime` を、実際に動く環境の Python バージョンに合わせる。

## 背景

[Issue #407](https://github.com/shuhei1101/voice-paste/issues/407) の要望。
`runtime` は `Python 3.11` と記載されているが、`.python-version` は [#114](https://github.com/shuhei1101/voice-paste/pull/114) から `3.14` で、実際に動く環境と一致しない。
作業 PR [#404](https://github.com/shuhei1101/voice-paste/pull/404) のレビューで対象外の逸脱として見つかった。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリと 2 つのワーカーの計画書 |
