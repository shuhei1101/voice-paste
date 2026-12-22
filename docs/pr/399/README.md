# PoC: Haas-ja-v1.5 と Vocabulary・時刻・表記の切り替え・フォーカスモードの組み合わせ

## 概要

haas-asr 1.5.0（[e8764a8](https://github.com/third-intelligence/Haas-ASR/commit/e8764a8b01a3db66b1260eb43b424c3a3536828a)）と Haas-ja-v1.5 を WSL の RTX 5070 で動かし、サーバーの呼び出し順のまま表記とフォーカスモードを加えられるかを検証する。
方針と結論は [#398](https://github.com/shuhei1101/voice-paste/pull/398) の計画書に記載する。

## 実行方法

| ファイル | 中身 |
| --- | --- |
| `poc/haas_v15/make_audio.py` | 検証の音声と正解を作成する（フィラーの音声のみ OpenAI の音声合成を使用） |
| `poc/haas_v15/run_haas.py` | 音声・表記・話者の組み合わせごとに起こす |
| `poc/haas_v15/score.py` | CER・フィラーの数・文の始まりを採点する |
| `poc/haas_v15/start_server.sh` | 今のサーバーのコードを v1.5 で起動する |
| `poc/haas_v15/env_pyproject.toml` | 検証の環境の依存 |
| `poc/haas_v15/results/` | 起こした文字と採点の結果 |
