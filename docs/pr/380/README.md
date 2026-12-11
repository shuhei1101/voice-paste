# PoC: Streaming Sortformer v2.1

#376 のライブラリ選定（話者分離のモデル）の比較の PoC。比べる候補は #376 の[合格した案](https://github.com/shuhei1101/voice-paste/pull/376#discussion_r4886028180)のとおり。

## 検証対象

nemo-toolkit 3.0.0 の `SortformerEncLabelModel` で `nvidia/diar_streaming_sortformer_4spk-v2.1` を読み込み、後処理の YAML を指定せず（既定値は短い区間を捨てない）`diarize()` の区間を使用する。

## 調査結果

| 項目 | 内容 |
| --- | --- |
| バージョン | nemo-toolkit 3.0.0（2026-08-07） |
| ライセンス | コード Apache-2.0・重み NVIDIA Open Model License |
| 保守状況 | アーカイブなし。後継に Nemotron-3-Diarization がある |

## 検証観点と成功条件

| 確認する項目 | 合格の線 |
| --- | --- |
| 話者の入れ替わりの正解率（音声 2） | 90% 以上 |
| 相づちの検出の割合（音声 2） | 正解の相づち（1 秒未満の発話）のうち、正しい話者の区間として出た割合が半数以上 |
| 相づちの誤検出 | 正解の相づちが無い位置に出た 1 秒未満の区間の数を記録する |
| Windows の CUDA での読み込みと推論 | Windows 11 の実機の GPU で、nemo-toolkit 3.0.0 で音声 2 の推論が完了する |
