# PoC: Nemotron-3-Diarization

#376 のライブラリ選定（話者分離のモデル）の比較の PoC。比べる候補は #376 の[合格した案](https://github.com/shuhei1101/voice-paste/pull/376#discussion_r4886028180)のとおり。

## 検証対象

transformers 5.27 以上の `nemotron3_diarization` で `nvidia/Nemotron-3-Diarization` を読み込み、`extract_speaker_dict`（閾値 0.5）の区間を使用する。

## 調査結果

| 項目 | 内容 |
| --- | --- |
| バージョン | transformers 5.27 以上、モデルの最終更新 2026-11-10 |
| ライセンス | transformers Apache-2.0・重み OpenMDW-1.1 |
| 保守状況 | transformers 本体に取り込み済み。nemo-toolkit 3.0.0 では読み込めない |

## 検証観点と成功条件

| 確認する項目 | 合格の線 |
| --- | --- |
| 話者の入れ替わりの正解率（音声 2） | 90% 以上 |
| 相づちの検出の割合（音声 2） | 正解の相づち（1 秒未満の発話）のうち、正しい話者の区間として出た割合が半数以上 |
| 相づちの誤検出 | 正解の相づちが無い位置に出た 1 秒未満の区間の数を記録する |
| Windows の CUDA での読み込みと推論 | Windows 11 の実機の GPU で、transformers 経由で音声 2 の推論が完了する |
