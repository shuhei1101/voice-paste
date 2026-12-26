# デザイン方針

voice-paste の画面全体に通すデザインの方向性

## 採用スタイル

<!-- table: {"kind": "data"} -->

| 項目 | 内容 | 補足 |
| --- | --- | --- |
| スタイル | 開発者ツール | - |
| 分類 | 業務系 | - |
| 明暗 | 両方 | 設定 `ui.theme` で選ぶ。既定は OS の明暗に従う |
| 見本（画面全体） | [docs/mock/styles/developer-tool/](./mock/styles/developer-tool/) | - |
| 見本（部品） | - | PySide6 の画面で、Storybook のストーリーとして描く部品を持たない |
| 値の配置先 | `content/tokens.toml`（Qt の画面）・`frontend/src/shared/styles/theme.ts`（外部の端末の画面） | QSS はこの値で組み立てる。外部の端末の画面は Mantine のテーマに値を集め、CSS Modules と部品の props から Mantine の CSS 変数（`--mantine-*`）で参照する |
| 選んだ理由 | ジャンルはプログラミング（手元の道具）。利用者は開発者本人で、ほかのアプリで作業している最中にホットキーで録音する。操作の中心がホットキーで、設定画面では `settings.toml` の項目と欄を突き合わせる | [決着のスレッド](https://github.com/shuhei1101/voice-paste/pull/37#discussion_r4166019242) |

<!-- /table -->

## 雰囲気のことば

理知的・手元の道具・控えめ

## モチーフ・装飾

| モチーフ・装飾 | 使用する場所 | 補足 |
| --- | --- | --- |
| 枠で囲んだ等幅のキー | ボタン・トレイのメニュー・設定画面のホットキーの表示 | 下の線だけを太くする |
| 等幅の設定のキー | 設定画面の欄の名前の横 | 設定のキーをそのまま出す |

## 色の役割

<!-- table: {"kind": "data"} -->

| 役割 | 使用する場所 | トークン | 補足 |
| --- | --- | --- | --- |
| 主 | 地・窓の面・本文・線 | `color.*.bg` / `color.*.surface` / `color.*.sunken` / `color.*.text` / `color.*.text_muted` / `color.*.border` | 窓の面は真っ白・真っ黒にしない |
| 窓の縁 | 枠なしの窓（録音の画面・文字起こし中の表示）とメニューの外側の線 | `color.*.frame` | 白・黒の背景のアプリに対して 3:1 以上 |
| 差し色 | 主の操作のボタン | `color.*.primary` / `color.*.primary_hover` / `color.*.on_primary` / `color.*.on_primary_line` | 1 画面に 1 か所 |
| リンク・選択 | リンクの文字・選択中のマーカー（オンのチェックボックスのインジケーター・選んだラジオボタンの点）・フォーカスの枠線 | `color.*.accent_fg` | オンのインジケーターのチェックは `color.*.surface` で描く。オフのインジケーターと丸の線は `color.*.text_muted`。使用できないマーカーは線とオンのインジケーターの塗りを `color.*.border`、チェック・点・名前を `color.*.text_muted` にする |
| 状態色 | 録音中・一時停止中・文字起こし中の表示、成功・エラーの表示だけ | `color.*.recording` / `color.*.paused` / `color.*.busy` / `color.*.success` / `color.*.danger` | - |
| 通知の地 | エラーの文の地・再起動が要る変更の通知 | `color.*.danger_bg` / `color.*.notice_bg` | - |
| 追加した行の地 | 追加してまだ保存していないショートカットの行 | `color.*.added_bg` | 保存すると通常の行の地に戻る |

<!-- /table -->

`*` は `light` か `dark`。

外部の端末の画面では、同じ役割を Mantine のトークンへ割り当てる。

<!-- table: {"kind": "data"} -->

| 役割 | Mantine のトークン | 補足 |
| --- | --- | --- |
| 主 | `--mantine-color-body` / `--mantine-color-default` / `--mantine-color-text` / `--mantine-color-dimmed` / `--mantine-color-default-border` | - |
| 窓の縁 | - | 枠なしの窓とメニューを持たない |
| 差し色 | `--mantine-primary-color-filled` / `--mantine-primary-color-filled-hover` / `--mantine-primary-color-contrast` | テーマの `primaryColor` は `color.*.primary` を 6 番にした 10 階調の `voice` |
| リンク・選択 | `--mantine-color-anchor` / `--mantine-color-blue-filled` | Mantine はリンクの文字とフォーカスの枠線を既定で主の色にするため、テーマの `cssVariablesResolver` で `--mantine-color-anchor` を `blue` に、`focusClassName` でフォーカスの枠線を `--mantine-color-blue-filled` にする。チェックボックスの既定の色も `blue` にする |
| 状態色 | `--mantine-color-red-text`（録音中・エラー）/ `--mantine-color-yellow-light-color`（一時停止中）/ `--mantine-color-blue-text`（送信中・文字起こし中）/ `--mantine-color-green-text`（成功） | - |
| 通知の地 | `--mantine-color-red-light` / `--mantine-color-yellow-light` | - |
| 追加した行の地 | - | 追加して保存する行を持たない |

<!-- /table -->

文字の大きさ・角丸・余白は Mantine の既定の階調を使用する。

## 文字の役割

| 役割 | 書体の方向 | 補足 |
| --- | --- | --- |
| 見出し・本文・ボタン | OS の UI 書体（`font.ui`） | - |
| 経過時間 | 等幅（`font.mono`） | 録音の画面で大きく出す（`size.time`） |
| ホットキー・設定のキー・エラーの詳細 | 等幅（`font.mono`） | 小さく出す（`size.text_key`） |

## 文言

| 要素 | 記載方法 | 例 |
| --- | --- | --- |
| ボタン・見出し・状態 | 短い漢語・カタカナ語にし、文にしない。ひらがなは極力入れない | 録音開始・ファイル送信・再送信・削除・キャンセル・送信済み |
| 確認のダイアログ | 見出しだけ「〜しますか」の質問にし、ボタンは「キャンセル」と操作名にする | 結果を削除しますか / キャンセル・削除 |
| エラー・通知 | 見出しは体言止めの 1 単語、本文は原因と対処を体言止めで並べる | 送信失敗 / PC の voice-paste に接続不可。PC の起動を確認後に再送信 |
| 文字起こしの状態 | 「文字起こし」の単語に統一する | 文字起こし待ち・文字起こし中・文字起こし完了・文字起こし失敗・文字起こし前 |

## 形状と奥行き

| 要素 | 区切り方 | 補足 |
| --- | --- | --- |
| 窓・ダイアログ・メニュー | 1px の線、角丸 `shape.radius` | 枠なしの窓とメニューの外側の線は `color.*.frame`。影は付けない |
| ボタン・入力欄・選択欄 | 1px の線、角丸 `shape.radius` | 高さを `shape.control_height` に統一する。録音の画面のホットキーを持つボタンは、名前の下にキーを出す 2 行の高さで統一する |
| 設定画面の欄 | 行の間を線で区切る | 欄ごとに枠で囲まない |
| まとまりの見出し | 下の線 | - |

## 動き

| 場所 | 動き | 補足 |
| --- | --- | --- |
| 文字起こし中の表示 | スピナーが回る（`motion.spinner_ms`） | 動きを減らす設定では止める |
| 切り替えのつまみ | 滑る（`motion.switch_ms`） | - |
| 録音中の波形 | 棒が右から左へ流れる | 一時停止中は止める。外部の端末の画面は、動きを減らす設定では棒を流さず、今の音量の分のみを左から塗る |

ほかの場所は動かさない。

## 使用しないもの

| 使用しないもの | 理由 | 補足 |
| --- | --- | --- |
| グラデーション・光る影 | 控えめな道具の見た目とぶつかる | - |
| 色を敷いた面での区切り | 色は操作と状態にだけ使用する | 区切りは線で行う |
| 絵文字のアイコン | 線の太さが揃わない | アイコンは線画の 1 セットに統一する |
