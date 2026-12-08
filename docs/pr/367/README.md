# エンジン・プリセットの種類を登録の一覧から参照する構造にし、出力先の設定の既定値の二重持ちをなくす

## 概要

開発者が、文字起こしのエンジンとカスタムプリセットの種類を登録 1 か所と実装だけで追加できるようにし、出力先の設定の既定値の持ち場所を 1 か所にする。

## 背景

[#366](https://github.com/shuhei1101/voice-paste/issues/366) は、点検 [#360](https://github.com/shuhei1101/voice-paste/issues/360)（作業 PR [#361](https://github.com/shuhei1101/voice-paste/pull/361)）で見つかった次の 3 件の束。

| Issue | 困っていること |
| --- | --- |
| [#362](https://github.com/shuhei1101/voice-paste/issues/362) | エンジンの名前・画面の名前・タブの欄・起動の関数が `types.py`・`settings.py`・`settings_window.py`・`main.py` に分かれ、`main.py` の `_build_engine` は分岐の記載が漏れるとローカルの Whisper を起動する |
| [#363](https://github.com/shuhei1101/voice-paste/issues/363) | プリセットの種類の画面の名前を `PRESET_KINDS` と `PRESET_KIND_NAMES` の 2 か所に持ち、`transcribing_indicator.py` は出力先の ID（`COPY_ONLY_ID`）で案内の文言を分けている |
| [#365](https://github.com/shuhei1101/voice-paste/issues/365) | 出力先の設定のモデルが `enter_delay_sec`・`enter_modifiers`・`enabled` の既定を `config/defaults.yaml` と二重に持つ |

出力先は [#74](https://github.com/shuhei1101/voice-paste/issues/74) で `OUTPUTS` への登録だけで追加できる構造にし、`tests/nfr/test_output_extensibility.py` で守っている。
エンジンとプリセットの種類も同じ構造にそろえる。

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と子 Issue ごとの終了の条件 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
