# #438 ブラウザの録音画面に、録音中の音声波形を表示する

外の端末の文字起こしの画面の、録音中・一時停止中の表示に波形を追加したモック。
#389 の [共有の CSS](../389/assets/style.css) と JS に、波形の CSS と JS（[assets/](./assets/)）を重ねる。
`?motion=reduce` で端末の「動きを減らす」設定の表示、`?wave=still` で波形を止めた表示になる。

| 画面 | 案リスト |
| --- | --- |
| 外の端末の文字起こしの画面 | [web-transcription / 438](../../pages/web-transcription/438/) |
| 録音中の波形 | [components / web-recording-waveform](../../components/web-recording-waveform/index.html) |
