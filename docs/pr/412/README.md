# README をテンプレートの書式に、「使い方」を機能ごとの手順書に、「リファレンス」を設計書への参照に変更する

## 概要

開発ドキュメントサーバー（dev-docs）か GitHub で voice-paste を開いた人が、README で用途を判断し、機能ごとの手順書で操作し、設計書で API・MCP・設定を調べられるようにする。

## 背景

[Issue #411](https://github.com/shuhei1101/voice-paste/issues/411) の要望。
[#410](https://github.com/shuhei1101/voice-paste/pull/410) がタブを規約の並びに合わせた際に、文書の作り直しを伴う差を別の Issue に分けた。
公開サイト（GitHub Pages）は同じ `docs/guide/` の Markdown をビルドしているため、手順書を YAML にすると今の方式では表示できない。
同じ逸脱は [shuhei1101/claude-balancer#425](https://github.com/shuhei1101/claude-balancer/pull/425) が先に修正している。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理・公開サイトの扱い・変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 手順書・設計書への移動と、トレイ通知の文言の計画書 |
| [CI](./CI.mark.md) | 手順書の変換と、公開サイトの配信の計画書 |
| [反映作業](./反映作業/index.yaml) | GitHub Pages の配信元の切り替え・配信のワークフローのテスト・リポジトリの説明文の更新 |
