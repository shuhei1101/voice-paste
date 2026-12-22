# MCP

Claude Code などの MCP クライアントが、用語集を参照・編集するツールの一覧

常駐サービスが起動している間、[API](./API.md) と同じ `127.0.0.1` のポートの `/mcp`（Streamable HTTP）で提供する。
導入の手順は [Claude Code から用語集を編集する](./Claude%20Code%20から用語集を編集する.md)。

要求には、API の `/sessions` と同じく `Authorization: Bearer {トークン}` を付ける。
`Host` と `Origin` の条件も同じで、合わない要求は `401`・`403` で断る。

どのツールも `format` を指定できる。
`markdown`（既定）は text のみで返却し、`json` は structuredContent と text に同じ内容を入れる。
断った場合と失敗した場合は、理由と次に行う操作を、ツールの実行エラー（`isError: true`）で返却する。

## 一覧

<!-- table: {"kind": "data"} -->

| 名前 | ツール | 説明 |
| --- | --- | --- |
| [用語集の一覧を取得する](#用語集の一覧を取得する) | `list_glossaries` | 用語集ごとの件数と、補正に使用中かを返却する |
| [変換を検索する](#変換を検索する) | `search_glossary_entries` | 用語集の変換を、オフの変換も含めて返却する |
| [変更の影響を確認する](#変更の影響を確認する) | `check_glossary_changes` | 変更を書き込まずに検査し、影響と確認の ID を返却する |
| [変更を書き込む](#変更を書き込む) | `apply_glossary_changes` | 確認した変更を用語集へ書き込む |

<!-- /table -->

## 用語集の一覧を取得する

引数は `format` のみ。
`active_preset`（選んでいるプリセットの名前）と、`glossaries`（設定の並びの用語集）を返却する。

<!-- table: {"kind": "data"} -->

| 項目 | 型 | 説明 |
| --- | --- | --- |
| `name` | str | 用語集の名前。ほかのツールの `glossary` に指定する |
| `in_use` | bool | 選んでいるプリセットが使用するか |
| `presets` | list[str] | この用語集を使用するプリセットの名前 |
| `entry_count`・`enabled_count` | int または null | 変換の件数と、オンの件数。読み込めない用語集は null |
| `error` | str または null | 読み込めない理由 |

<!-- /table -->

## 変換を検索する

<!-- table: {"kind": "data"} -->

| 引数 | 必須 / 任意 | 説明 |
| --- | --- | --- |
| `query` | 任意 | 誤変換か正しい表記に含む言葉。大文字と小文字・全角と半角は区別しない。省くと全ての変換 |
| `glossary` | 任意 | 絞り込む用語集の名前。省くと全ての用語集 |
| `limit` | 任意 | 返却する件数の上限（1〜100。既定 20） |
| `cursor` | 任意 | 続きを取得する場合に指定する、前回の `next_cursor` |

<!-- /table -->

`entries`・`total`（該当した総数）・`next_cursor`（無ければ null）・`skipped_glossaries`（読み込めずに飛ばした用語集の名前と理由）を返却する。
結果が 20,000 字を超える場合は、`limit` より少ない件数で区切る。

`entries[]` は `glossary`・`position`（用語集の中の行の順番。1 から）・`wrong`・`right`・`enabled` を持つ。

次の場合は断る。

- 一覧に無い用語集を指定した
- `limit` が範囲の外か、`cursor` がこのツールの返却した値でない

## 変更の影響を確認する

用語集へ書き込まずに、変更を検査する。

<!-- table: {"kind": "data"} -->

| 引数 | 必須 / 任意 | 説明 |
| --- | --- | --- |
| `glossary` | 必須 | 変更する用語集の名前。1 回に変えられる用語集は 1 つ |
| `changes` | 必須 | 変更の並び（1〜7 件） |

<!-- /table -->

`changes[]` は `op` ごとに次の項目を持つ。

<!-- table: {"kind": "data"} -->

| `op` | 項目 |
| --- | --- |
| `add` | `wrong`（誤変換）・`right`（正しい表記。空文字は誤変換を削除する）・`enabled`（既定 true） |
| `update` | `target`（対象の変換）・`set`（変える項目のみ。`wrong`・`right`・`enabled`） |
| `delete` | `target`（対象の変換） |

<!-- /table -->

`target` は `wrong`（今の誤変換）と `position` で指定する。`position` は、同じ誤変換の変換が 2 つ以上ある場合のみ必須。

```json
{
  "glossary": "共通",
  "changes": [{ "op": "add", "wrong": "デブの位置", "right": "dev1" }]
}
```

### 返却する内容

<!-- table: {"kind": "data"} -->

| 項目 | 説明 |
| --- | --- |
| `check_id` | 確認の ID。書き込みのツールに指定する |
| `glossary`・`applies_to_next_transcription` | 用語集の名前と、使用中の用語集のため次の文字起こしから適用されるか |
| `changes[]` | 変更の前と後（`before`・`after`）と、履歴への影響（`history_check`・`affected_count`・`examples[]`） |
| `history` | 確認した履歴の件数（`checked_count`。新しい順に 1,000 件まで）と期間（`oldest_at`・`newest_at`）、古い履歴を確認していないか（`truncated`） |
| `warnings[]` | 警告。項目は下の表のとおり |
| `skipped_glossaries` | 読み込めずに飛ばした、使用中の別の用語集 |

<!-- /table -->

`changes[]` の項目は次のとおり。

<!-- table: {"kind": "data"} -->

| 項目 | 型 | 説明 |
| --- | --- | --- |
| `op` | str | `add`・`update`・`delete` |
| `before`・`after` | object または null | 変更の前と後の変換（`position`・`wrong`・`right`・`enabled`）。追加の `before` と、削除の `after` は null。`after.position` は、全ての変更を適用した後の順番 |
| `history_check` | str | 履歴から影響を確認できたか（下の表） |
| `affected_count` | int または null | 置き換わる箇所がある履歴の件数 |
| `examples[]` | list | 置き換わる箇所の例（新しい履歴から 3 件まで）。`recorded_at`（履歴の日時）・`before`・`after`（置き換わる前と後の、前後 20 字を含む文）を持つ |

<!-- /table -->

`history_check` の値は次のとおり。

<!-- table: {"kind": "data"} -->

| 値 | 意味 |
| --- | --- |
| `checked` | 確認した（追加と、オフからオンへの変更） |
| `partial` | 新しい誤変換のみを確認した（オンの変換の誤変換を変える変更） |
| `unavailable` | 確認できない（それ以外の変更か、履歴が 0 件）。`affected_count` は null |

<!-- /table -->

`warnings[]` の項目は次のとおり。

<!-- table: {"kind": "data"} -->

| 項目 | 型 | 説明 |
| --- | --- | --- |
| `kind` | str | 警告の種類（下の表） |
| `change_index` | int または null | 対象の変更の順番（0 から）。`not_in_use` は null |
| `message` | str | 理由と勧めの文 |
| `related` | object または null | 関係する変換（`glossary`・`position`・`wrong`・`right`）のうち、適用される順で最初の 1 件 |
| `related_count` | int | 関係する変換の総数 |
| `is_effective` | bool または null | `duplicate` で、対象の変換が適用されるか。false なら `related` の変換が適用される。ほかの種類は null |
| `final_text` | str または null | `replaces_result`・`result_replaced`・`shadowed`・`shadows_other` で、全ての変換を適用した後の表記。ほかの種類は null |

<!-- /table -->

`warnings[].kind` の値は次のとおり。
対処は [警告の意味](./Claude%20Code%20から用語集を編集する.md#警告の意味) を参照する。

<!-- table: {"kind": "data"} -->

| 値 | 意味 |
| --- | --- |
| `short_wrong` | 誤変換が 4 字以下 |
| `duplicate` | 同じ誤変換の変換がある |
| `replaces_result` | ほかの変換の結果をさらに置き換える |
| `result_replaced` | この変換の結果が、ほかの変換で置き換わる |
| `shadowed` | 先に並ぶ変換のため、この変換が適用されない |
| `shadows_other` | この変換のため、後に並ぶ変換が適用されない |
| `deletes_text` | 誤変換を文字から削除する |
| `not_in_use` | 用語集が使用中でない |

<!-- /table -->

次の場合は断り、`check_id` を返却しない。

- 用語集が一覧に無いか、読み込めない
- 対象の変換が無いか、1 つに特定できない
- 変更が 0 件か、7 件を超える
- 誤変換が空・誤変換か正しい表記が 50 字を超えるか改行を含む・誤変換と正しい表記が同じ・変わる項目が無い・同じ変換への変更が 2 つある

## 変更を書き込む

<!-- table: {"kind": "data"} -->

| 引数 | 必須 / 任意 | 説明 |
| --- | --- | --- |
| `check_id` | 必須 | 影響の確認が返却した ID |
| `user_confirmed` | 必須 | 影響をユーザーに示し、書き込んでよいと回答を得たか。true のみを受け付ける |

<!-- /table -->

書き込む内容は、影響を確認した内容から変えられない。
書き込んだ変更（`glossary`・`applies_to_next_transcription`・`changes[]`）を返却する。

次の場合は断り、用語集を変えない。

- `user_confirmed` が true でない
- `check_id` が無効（使用済み・常駐サービスの再起動の前・その後の確認が 100 件を超えた）
- 影響の確認の後に、用語集かプリセットが変わった
- 設定画面を開いている
- 用語集のファイルへ書き込めない

設定画面を閉じた後と、ファイルへ書き込めない原因を除いた後は、同じ `check_id` で呼び直せる。
