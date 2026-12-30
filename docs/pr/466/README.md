# モジュール構成の設計書を廃止し、設計書のスキーマを design-schemas/v17.0.0 へ変更する

## 概要

モジュール構成の設計書を、ファイル単位・機能単位とも廃止し、残る設計書を変更後のスキーマに合わせる。
エージェントが、モジュール構成の設計書の作成・レビュー・参照をせずに開発できるようになる。

## 背景

[Issue #465](https://github.com/shuhei1101/voice-paste/issues/465) の要望。
ファイル単位の設計書による無駄が大きいため、早期の廃止が求められている。
[rule-inject での試行](https://github.com/shuhei1101/rule-inject/pull/300)で品質の低下が無いことを確認し、利用者が全リポジトリへの[展開を承認](https://github.com/shuhei1101/rule-inject/pull/300#discussion_r5093966264)した。
その後、利用者が機能単位の全体構成も不要と判断した（[指示](https://github.com/shuhei1101/voice-paste/pull/466#issuecomment-8213744404)・[knowledge#819](https://github.com/shuhei1101/knowledge/issues/819)）。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と影響調査の結果 |
| [常駐アプリ](./常駐アプリ.mark.md) | 設計書の移行の計画書。ほかのサブシステムの設計書と、リポジトリ全体の設定を含む |
| [反映作業](./反映作業/index.yaml) | knowledge のルール索引の切り替え |
