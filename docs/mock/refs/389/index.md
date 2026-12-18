# #389 外の端末の文字起こしの画面を React にし、UI 部品とスタイルを Mantine で作る

外の端末の文字起こしの画面と取り消せない操作の確認を、Mantine の部品の既定の見た目で描いたモック。
共有の CSS は [assets/](./assets/) にあり、ほかの番号の CSS を重ねずに単独で読み込む。トークンは `--mantine-*` の CSS 変数で持つ。
明暗は [assets/scheme.js](./assets/scheme.js) が `?scheme=` を html の `data-mantine-color-scheme` に入れて切り替える。
JS は [refs/356](../356/assets/app.js)（文字起こしの画面）と [refs/171](../171/assets/app.js)（確認のダイアログ）のものをそのまま使用する。

| 画面 | 案リスト |
| --- | --- |
| 外の端末の文字起こしの画面 | [web-transcription / 389](../../pages/web-transcription/389/) |
| 外の端末の取り消せない操作の確認 | [web-confirm-dialog / 389](../../pages/web-confirm-dialog/389/) |
| 外の端末の画面の Mantine の部品 | [components / web-mantine-parts](../../components/web-mantine-parts/index.html) |
| 外の端末の画面のファビコン | [components / web-favicon](../../components/web-favicon/index.html) |
