# Linux でだけ失敗する単体テストと結合テストを、OS によらず通るようにする

## 概要

Linux でだけ失敗する単体テスト 1 件と結合テスト 1 件を、Windows と Linux のどちらでも合格させる。

## 背景

[Issue #373](https://github.com/shuhei1101/voice-paste/issues/373) の要望で、次の 2 件の子 Issue をまとめる。どちらも作業 PR [#370](https://github.com/shuhei1101/voice-paste/pull/370) の Linux（Ubuntu 24.04 の検証環境の VM）でのテストの実行で見つかり、#370 の base でも失敗するため #370 のスコープ外に記録した。GitHub Actions のランナー（Windows）では合格する。

- [Issue #371](https://github.com/shuhei1101/voice-paste/issues/371): 単体テスト `test_find_hotkey_overlaps_when_glossary_preset_hotkey` が、録音開始のキーを Windows の既定（`<ctrl>+<alt>+d`）に決め打ちしているため、Linux の既定（`os_overrides.linux.hotkeys.start` の `<cmd>+<alt>+d`）と重ならず失敗する
- [Issue #372](https://github.com/shuhei1101/voice-paste/issues/372): 結合テスト `test_group_menu_width_when_vertical_scroll_bar` で、縦のスクロールバーを出してもまとまりのメニューの幅がスクロールバーの幅だけ広がらない。テストと `group_menu_width()` は Linux の不具合 [#218](https://github.com/shuhei1101/voice-paste/issues/218) の修正（[#238](https://github.com/shuhei1101/voice-paste/pull/238)）で入った

## 計画書

| ファイル | 中身 |
| --- | --- |
| [要件](./要件.mark.md) | 要望の整理と変更箇所の由来 |
| [常駐アプリ](./常駐アプリ.mark.md) | 常駐アプリの計画書 |
