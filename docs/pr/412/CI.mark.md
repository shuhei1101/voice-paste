# CI

公開サイトの配信は、要件の案 A（GitHub Actions での配信）を採用した場合の計画。
ほかの案に決まった場合は、手順書の変換以外の行を書き換える。

## 現状

<!-- table: {"kind": "data"} -->

| 分類 | ページ / ファイル | 概要 | 補足 |
| --- | --- | --- | --- |
| ドキュメント | [アーキテクチャ図](https://docs.shuhdev.com/voice-input/docs/architecture/ARCH-1.yaml?rev=develop) | CI の役割 | テストの workflow のみで、起動を手動に限っている |
| ドキュメント | [開発コマンド](https://docs.shuhdev.com/voice-input/docs/dev-command/CMD-1.yaml?rev=develop) | 公開サイトのタブ・目次を書き出すコマンド | 決定した案に合わせて修正する |
| ドキュメント | [フォルダ構成](https://docs.shuhdev.com/voice-input/docs/layout/LAY-1.yaml?rev=develop) | `docs/_theme/` などの公開サイトのファイル | 同上 |
| 実装 | [docs/_config.yml](https://github.com/shuhei1101/voice-paste/blob/develop/docs/_config.yml) | Jekyll のビルドの設定 | `mcp-server/`・`llm-call/` が `exclude` に無く、公開範囲が `internal` の設計書が公開サイトで開ける |
| 実装 | [docs/_theme/](https://github.com/shuhei1101/voice-paste/blob/develop/docs/_theme) | Jekyll の共通レイアウト | - |

<!-- /table -->

## 変更方針

<!-- table: {"kind": "data"} -->

| 対象 | 方針 | 補足 |
| --- | --- | --- |
| 手順書の変換 | 手順書の YAML をテンプレートのセクション順の Markdown にするスクリプト `scripts/guide_markdown.py` を追加し、`project-index.yaml` の `converters` に登録する | claude-balancer の同名のスクリプトを基にする。変換を指定しないと、手順が番号の無い表で表示される |
| 公開サイトのまとめ | 公開範囲が `public` の文書を 1 枚の HTML にまとめるスクリプト `scripts/build_pages.py` を追加する | claude-balancer の同名のスクリプトを基にする |
| 配信の workflow | develop への push で起動する `.github/workflows/pages.yml` を追加する。成果物に YAML が無いことを確認してから配信する | インターフェース定義を新規作成する |
| CI の役割 | `ARCH-1` の CI に公開サイトの配信を追加し、起動を手動に限る決まりをテストの workflow の決まりに修正する | - |
| 内部の設計書の公開 | Jekyll のビルドの廃止で解消する | リポジトリ自体が公開のため、先に止める対応はしない |
| 公開サイトの配信元 | マージの前に、GitHub Pages の配信元を GitHub Actions に切り替える | 反映作業で実施する。先にマージすると、除外の設定が無い `docs/` がビルドされる |

<!-- /table -->

## テスト結果

未実施
