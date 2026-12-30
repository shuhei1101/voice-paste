"""用語集の 4 つの MCP のツールの登録。

引数の説明は登録する関数の中の値を参照するため、注釈を文字列にしない（from __future__ import annotations を使用しない）。
ツールは同期の関数にする。SDK がワーカースレッドで実行し、API のイベントループを止めない（mcp 2.4.0 で確認）。
"""

import json
from contextlib import contextmanager
from typing import TYPE_CHECKING, Annotated, cast

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from pydantic import Field, JsonValue, TypeAdapter

from voice_paste.features.correction.editing import apply_changes, check_changes
from voice_paste.features.correction.markdown import (
    render_apply_result,
    render_check_result,
    render_overview,
    render_search_page,
)
from voice_paste.features.correction.query import list_glossaries, search_entries
from voice_paste.features.correction.schemas import ChangeInput, to_changes
from voice_paste.features.correction.types import (
    SEARCH_LIMIT_DEFAULT,
    GlossaryToolDeps,
    OutputFormat,
    SearchPage,
)
from voice_paste.shared.errors import GlossaryEditError, PromptError

if TYPE_CHECKING:
    from collections.abc import Callable, Generator

    from mcp.server.mcpserver import MCPServer
    from pydantic.fields import FieldInfo

    from voice_paste.shared.prompts import McpPrompt


def _to_json(result: object) -> dict[str, JsonValue]:
    """結果の DTO を JSON の値にする（日時は ISO 8601）。"""
    adapter: TypeAdapter[object] = TypeAdapter(type(result))
    # DTO は dataclass のため、JSON にすると項目の名前をキーにした表になる
    return cast("dict[str, JsonValue]", adapter.dump_python(result, mode="json"))


def _dump(value: dict[str, JsonValue]) -> str:
    """JSON の値を、日本語をそのまま残した文字にする。"""
    return json.dumps(value, ensure_ascii=False)


def to_tool_result[ResultT](
    result: ResultT, *, output_format: OutputFormat, render: Callable[[ResultT], str]
) -> CallToolResult:
    """結果を、指定した形式のツールの結果にする。"""
    # markdown: 文だけを返却する
    if output_format == "markdown":
        return CallToolResult(content=[TextContent(type="text", text=render(result))])
    # json: structuredContent と text に同じ内容を入れる
    value = _to_json(result)
    return CallToolResult(
        content=[TextContent(type="text", text=_dump(value))], structured_content=value
    )


def _describe(prompt: McpPrompt, tool: str, arg: str) -> FieldInfo:
    """引数の説明を、注釈に付ける値にする。無ければ PromptError にする。"""
    tool_prompt = prompt.tools.get(tool)
    if tool_prompt is None or arg not in tool_prompt.args:
        msg = f"MCP のツールの引数の説明が無い（{tool}・{arg}）"
        raise PromptError(msg)
    return cast("FieldInfo", Field(description=tool_prompt.args[arg]))


@contextmanager
def _as_tool_error() -> Generator[None]:
    """受け付けられない理由を、メッセージのままツールの実行エラーにする。"""
    try:
        yield
    except GlossaryEditError as error:
        raise ToolError(str(error)) from error


def register_glossary_tools(server: MCPServer, deps: GlossaryToolDeps, prompt: McpPrompt) -> None:
    """4 つのツールを、説明文を付けて MCP サーバーへ登録する。"""

    def add(name: str, title: str, tool: Callable[..., CallToolResult]) -> None:
        """参照だけのツールか書き込むツールかを付けて登録する。"""
        tool_prompt = prompt.tools.get(name)
        if tool_prompt is None:
            msg = f"MCP のツールの説明が無い（{name}）"
            raise PromptError(msg)
        server.add_tool(
            tool,
            name=name,
            title=title,
            description=tool_prompt.description,
            annotations=ToolAnnotations(destructive_hint=True)
            if name == "apply_glossary_changes"
            else ToolAnnotations(read_only_hint=True),
            structured_output=False,
        )

    # 1. ツールの関数を定義する。2. 断った理由は、メッセージのまま実行エラーにする
    list_format = _describe(prompt, "list_glossaries", "format")

    def run_list(
        format: Annotated[OutputFormat, list_format] = "markdown",
    ) -> CallToolResult:
        return to_tool_result(list_glossaries(deps), output_format=format, render=render_overview)

    search_query = _describe(prompt, "search_glossary_entries", "query")
    search_glossary = _describe(prompt, "search_glossary_entries", "glossary")
    search_limit = _describe(prompt, "search_glossary_entries", "limit")
    search_cursor = _describe(prompt, "search_glossary_entries", "cursor")
    search_format = _describe(prompt, "search_glossary_entries", "format")

    def run_search(
        query: Annotated[str | None, search_query] = None,
        glossary: Annotated[str | None, search_glossary] = None,
        limit: Annotated[int, search_limit] = SEARCH_LIMIT_DEFAULT,
        cursor: Annotated[str | None, search_cursor] = None,
        format: Annotated[OutputFormat, search_format] = "markdown",
    ) -> CallToolResult:
        def render(page: SearchPage) -> str:
            """字数を数えるために、返却する形式の text を作る。"""
            return render_search_page(page) if format == "markdown" else _dump(_to_json(page))

        with _as_tool_error():
            page = search_entries(
                deps, query=query, glossary=glossary, limit=limit, cursor=cursor, render=render
            )
        return to_tool_result(page, output_format=format, render=render_search_page)

    check_glossary = _describe(prompt, "check_glossary_changes", "glossary")
    check_items = _describe(prompt, "check_glossary_changes", "changes")
    check_format = _describe(prompt, "check_glossary_changes", "format")

    def run_check(
        glossary: Annotated[str, check_glossary],
        changes: Annotated[list[ChangeInput], check_items],
        format: Annotated[OutputFormat, check_format] = "markdown",
    ) -> CallToolResult:
        with _as_tool_error():
            result = check_changes(deps, glossary, to_changes(changes))
        return to_tool_result(result, output_format=format, render=render_check_result)

    apply_check_id = _describe(prompt, "apply_glossary_changes", "check_id")
    apply_confirmed = _describe(prompt, "apply_glossary_changes", "user_confirmed")
    apply_format = _describe(prompt, "apply_glossary_changes", "format")

    def run_apply(
        check_id: Annotated[str, apply_check_id],
        user_confirmed: Annotated[bool, apply_confirmed],
        format: Annotated[OutputFormat, apply_format] = "markdown",
    ) -> CallToolResult:
        with _as_tool_error():
            result = apply_changes(deps, check_id, user_confirmed=user_confirmed)
        return to_tool_result(result, output_format=format, render=render_apply_result)

    # 3. 名前・タイトル・説明文・性質を付けて登録する
    add("list_glossaries", "用語集の一覧", run_list)
    add("search_glossary_entries", "変換の検索", run_search)
    add("check_glossary_changes", "変更の影響の確認", run_check)
    add("apply_glossary_changes", "変更の書き込み", run_apply)
