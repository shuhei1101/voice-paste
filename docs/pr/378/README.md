# PoC: pyannote speaker-diarization-community-1

#376 のライブラリ選定（話者分離のモデル）の比較の PoC。比べる候補は #376 の[合格した案](https://github.com/shuhei1101/voice-paste/pull/376#discussion_r4886028180)のとおり。

## 検証対象

pyannote-audio 4.2.0 の `pyannote/speaker-diarization-community-1`。exclusive 出力・非 exclusive 出力・`num_speakers=2` の指定を分けて測る。テレメトリは `PYANNOTE_METRICS_ENABLED=0` で止める。

## 調査結果

| 項目 | 内容 |
| --- | --- |
| バージョン | pyannote-audio 4.2.0（2026-12-03） |
| ライセンス | コード MIT・重み CC-BY-4.0（gated） |
| 保守状況 | アーカイブなし。直近 3 か月で 3 回のリリース |

## 検証観点と成功条件

| 確認する項目 | 合格の線 |
| --- | --- |
| 話者の入れ替わりの正解率（音声 2） | 90% 以上 |
| 相づちの検出の割合（音声 2） | 正解の相づち（1 秒未満の発話）のうち、正しい話者の区間として出た割合が半数以上 |
| 相づちの誤検出 | 正解の相づちが無い位置に出た 1 秒未満の区間の数を記録する |
| Windows の CUDA での読み込みと推論 | Windows 11 の実機の GPU で音声 2 の推論が完了する |
