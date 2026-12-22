# 取り下げられた PyAV 18.1.0 を 18.1.1 以上へ上げる

## 概要

`uv.lock` と `haas_server/uv.lock` の `av` を、PyPI で取り下げられた 18.1.0 から 18.1.1 以上（`<19` の範囲）へ上げる。

## 背景

[Issue #400](https://github.com/shuhei1101/voice-paste/issues/400) の不具合。
18.1.0 は「Memory corruption (double free) when decoding audio with custom channel layouts. Upgrade to 18.1.1」の理由で PyPI から取り下げられており、特殊なチャンネル配置を持つ音声の復号でメモリが破壊される。
[作業 PR #398](https://github.com/shuhei1101/voice-paste/pull/398) の作業中に、`uv lock` の警告で判明した。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書（同じ環境で動く文字起こしワーカーを含む） |
| [Haas の文字起こしのサーバー](./Haas%20の文字起こしのサーバー.mark.md) | Haas の文字起こしのサーバーの計画書 |
| [反映作業](./反映作業/index.yaml) | WSL にあるサーバー環境の更新 |
