# #389 外の端末の文字起こしの画面を React にし、UI 部品とスタイルを Mantine で作る

外の端末の文字起こしの画面と取り消せない操作の確認を、Mantine の部品の既定の見た目で描いたモック。
共有の CSS は [assets/](./assets/) にあり、ほかの番号の CSS を重ねずに単独で読み込む。トークンは `--mantine-*` の CSS 変数で持つ。
JS は [refs/356](../356/assets/app.js)（文字起こしの画面）と [refs/171](../171/assets/app.js)（確認のダイアログ）のものをそのまま使用する。

| 画面 | 案リスト |
| --- | --- |
| 外の端末の文字起こしの画面 | [web-transcription / 389](../../pages/web-transcription/389/) |
| 外の端末の取り消せない操作の確認 | [web-confirm-dialog / 389](../../pages/web-confirm-dialog/389/) |
