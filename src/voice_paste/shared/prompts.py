"""content/prompts/ のプロンプトファイルを読み、変数を入れて注入する本文を描く。MCP の説明文を読み込む。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import jinja2

from voice_paste.shared.constants import REPO_ROOT
from voice_paste.shared.errors import PromptError, SettingsError
from voice_paste.shared.yaml_document import read_yaml_mapping

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from pydantic import JsonValue

PROMPTS_DIR: Path = REPO_ROOT / "content" / "prompts"
"""プロンプトファイルを置くリポジトリの直下の content/prompts/。"""

_FALSE_WHEN_RESULTS: frozenset[str] = frozenset({"", "False"})
"""when の式を描いた結果のうち、部品を使わない値。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class McpToolPrompt:
    """MCP のツール 1 つの説明文。"""

    description: str
    """ツールの説明。"""

    args: Mapping[str, str]
    """引数の名前 → 説明。"""


@dataclass(frozen=True, slots=True, kw_only=True)
class McpPrompt:
    """MCP サーバー 1 つの説明文。"""

    instructions: str
    """サーバーの instructions。"""

    tools: Mapping[str, McpToolPrompt]
    """ツールの名前 → 説明文。"""


def _mappings(value: JsonValue) -> list[dict[str, JsonValue]]:
    """一覧のうち表の要素だけを返す。一覧でなければ空。"""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _mapping(value: JsonValue) -> dict[str, JsonValue]:
    """表をそのまま返す。表でなければ空。"""
    return value if isinstance(value, dict) else {}


def _read_prompt(prompt_id: str) -> dict[str, JsonValue]:
    """プロンプトファイルを ID で読む。無い・読めないものは PromptError にする。"""
    # ファイルがあるかを確かめる
    path = PROMPTS_DIR / f"{prompt_id}.yaml"
    if not path.is_file():
        msg = f"プロンプトファイルが無い（{prompt_id}）"
        raise PromptError(msg)

    # 素の dict として読む
    try:
        # プロンプトファイルは YAML の生の文書で、検証せずにキーを引く
        return read_yaml_mapping(path)
    except (SettingsError, OSError) as error:
        msg = f"プロンプトファイルを読めない（{prompt_id}）"
        raise PromptError(msg) from error


def _pick_text(texts: JsonValue, lang: JsonValue, label: str) -> str:
    """注入する言語の本文を選ぶ。無ければ PromptError にする。label はプロンプトの ID と部品の名前。"""
    body = next((text.get("text") for text in _mappings(texts) if text.get("lang") == lang), None)
    if not isinstance(body, str):
        msg = f"注入する言語の本文が無い（{label}・{lang}）"
        raise PromptError(msg)
    return body


def render_prompt(prompt_id: str, values: Mapping[str, object]) -> str:
    """プロンプトファイルを ID で読み、使う部品の注入する言語の本文に変数を入れて、改行でつないで返す。"""
    # 1. ファイルがあるかを確かめ、2. 素の dict として読む
    prompt = _read_prompt(prompt_id)

    # 3. 未定義の変数を例外にする環境を作る
    env = jinja2.Environment(undefined=jinja2.StrictUndefined, autoescape=False)  # noqa: S701 HTML ではなく LLM に注入する文字を描くため、エスケープしない
    lang = prompt.get("lang")
    texts: list[str] = []
    for part in _mappings(prompt.get("parts")):
        part_id = part.get("id")
        try:
            # 4. when があれば、描いた結果が空・False でない部品だけを使う
            when = part.get("when")
            if when is not None and not isinstance(when, str):
                msg = f"when が文字列でない（{prompt_id}・{part_id}）"
                raise PromptError(msg)
            if (
                when is not None
                and env.from_string(when).render(values).strip() in _FALSE_WHEN_RESULTS
            ):
                continue

            # 5. 注入する言語の本文を選んで描く
            body = _pick_text(part.get("texts"), lang, f"{prompt_id}・{part_id}")
            texts.append(env.from_string(body).render(values))
        except jinja2.TemplateError as error:
            msg = f"プロンプトを描けない（{prompt_id}・{part_id}: {error}）"
            raise PromptError(msg) from error

    # 6. 描いた本文を改行でつなぐ
    return "\n".join(texts)


def load_mcp_prompt(prompt_id: str) -> McpPrompt:
    """`kind: mcp` のプロンプトファイルを ID で読み、注入する言語の説明文を返す。"""
    # 1. ファイルを読む
    prompt = _read_prompt(prompt_id)

    # 2. MCP の説明文のファイルかを確かめる
    if prompt.get("kind") != "mcp":
        msg = f"MCP の説明文のファイルではない（{prompt_id}）"
        raise PromptError(msg)

    # 3. instructions・ツールごと・引数ごとに、注入する言語の本文を選ぶ
    lang = prompt.get("lang")
    instructions = _mapping(prompt.get("instructions"))
    return McpPrompt(
        instructions=_pick_text(instructions.get("texts"), lang, f"{prompt_id}・instructions"),
        tools={
            name: _load_tool_prompt(_mapping(tool), lang, f"{prompt_id}・{name}")
            for name, tool in _mapping(prompt.get("tools")).items()
        },
    )


def _load_tool_prompt(tool: dict[str, JsonValue], lang: JsonValue, label: str) -> McpToolPrompt:
    """ツール 1 つの説明と、引数ごとの説明を選ぶ。"""
    return McpToolPrompt(
        description=_pick_text(tool.get("texts"), lang, label),
        args={
            name: _pick_text(_mapping(arg).get("texts"), lang, f"{label}・{name}")
            for name, arg in _mapping(tool.get("args")).items()
        },
    )
