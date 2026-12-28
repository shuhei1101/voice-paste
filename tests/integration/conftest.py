"""結合テストの共通フィクスチャ。"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import Browser, sync_playwright

import voice_paste.server.app as app_module
from tests.integration.helpers import (
    BROWSER_ARGS,
    EngineReply,
    OutputStack,
    Stack,
    UploadReply,
    WebPage,
    build_output_stack,
    build_stack,
    open_web_page,
    stop_stack,
)
from tests.support.fixtures import glossary_stack as glossary_stack
from tests.support.fixtures import receiver as receiver
from tests.support.settings import make_settings
from voice_paste.features.web_transcription.service import (
    WEB_FINISHED_JOBS_KEPT,
    WEB_QUEUE_LIMIT,
)
from voice_paste.server.body_limit import BodyLimitMiddleware
from voice_paste.shared.settings import EdgePhraseSettings

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from voice_paste.features.transcription.types import EngineFn
    from voice_paste.shared.settings import Settings


WEB_TIMEOUT_SEC = 1.0
"""画面の時間切れを確かめるテストの、応答と送信のタイムアウト。"""


@pytest.fixture
def stack(tmp_path: Path) -> Iterator[Stack]:
    """本物の app を空きポートに立て、偽物のマイク・音量・エンジンとコールバック先の受信先を差した一式を返す。"""
    built = build_stack(tmp_path)
    yield built
    stop_stack(built)


@pytest.fixture
def linux_stack(tmp_path: Path) -> Iterator[Stack]:
    """外の端末のブラウザの機能を組み込まない app（Linux の常駐サービス）を空きポートに立てた一式を返す。ブラウザの音声のキューは始めない。"""
    built = build_stack(tmp_path, web_enabled=False)
    yield built
    stop_stack(built)


@pytest.fixture
def stack_with_settings(tmp_path: Path) -> Iterator[Callable[[Settings], Stack]]:
    """設定を受けて、その設定で本物の app を立てた一式を作る関数を返す。テストの後に立てた一式を止める。"""
    built: list[Stack] = []

    def _build(settings: Settings) -> Stack:
        """設定で一式を作り、後片付けの対象に覚える。"""
        stack = build_stack(tmp_path, settings=settings)
        built.append(stack)
        return stack

    yield _build
    for stack in built:
        stop_stack(stack)


@pytest.fixture
def output_stack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[Settings | None], OutputStack]]:
    """設定を受けて、配線した出力先へ届く一式を作る関数を返す。テストの後に残った録音セッションの録音を捨てる。"""
    built: list[OutputStack] = []

    def _build(settings: Settings | None = None) -> OutputStack:
        """設定（無ければ既定）で一式を作り、後片付けの対象に覚える。"""
        stack = build_output_stack(tmp_path, monkeypatch, settings)
        built.append(stack)
        return stack

    yield _build
    for stack in built:
        stack.manager.close()


@pytest.fixture
def web_stack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., Stack]]:
    """ブラウザの音声のキューの設定を差し替えた一式を作る関数を返す。worker が偽ならワーカースレッドを立てず、body_limit があれば本文の上限を差し替える。"""
    built: list[Stack] = []

    def _build(
        *,
        worker: bool = True,
        max_pending: int = WEB_QUEUE_LIMIT,
        max_finished: int = WEB_FINISHED_JOBS_KEPT,
        reports_progress: bool = True,
        body_limit: int | None = None,
        settings: Settings | None = None,
        engine_fn: EngineFn | None = None,
    ) -> Stack:
        """設定を差し替えた一式を作り、後片付けの対象に覚える。"""
        if body_limit is not None:

            class _LimitedBodyMiddleware(BodyLimitMiddleware):
                """本文の上限をテストの値にした BodyLimitMiddleware。"""

                def __init__(self, app: object) -> None:
                    super().__init__(app, limit=body_limit)  # pyright: ignore[reportArgumentType]

            monkeypatch.setattr(app_module, "BodyLimitMiddleware", _LimitedBodyMiddleware)
        stack = build_stack(
            tmp_path,
            web_worker=worker,
            web_max_pending=max_pending,
            web_max_finished=max_finished,
            web_reports_progress=reports_progress,
            settings=settings,
            engine_fn=engine_fn,
        )
        built.append(stack)
        return stack

    yield _build
    for stack in built:
        stop_stack(stack)


@pytest.fixture
def edge_phrase_stack(web_stack: Callable[..., Stack]) -> Stack:
    """文末から削除する文言を「ありがとうございました」の 1 行のみにした設定の一式を返す。"""
    return web_stack(
        settings=make_settings(
            edge_phrases=[EdgePhraseSettings(text="ありがとうございました", position="end")]
        )
    )


@pytest.fixture(scope="session")
def browser() -> Iterator[Browser]:
    """偽物のマイクで録音できる headless の Chromium を、テストの実行を通して 1 つ立てる。"""
    with sync_playwright() as playwright:
        launched = playwright.chromium.launch(args=list(BROWSER_ARGS))
        yield launched
        launched.close()


@pytest.fixture
def web_page(browser: Browser, stack: Stack) -> Iterator[Callable[..., WebPage]]:
    """エンジンの情報・音声の送信の応答と端末に覚えた値を受けて、立てた app の画面をブラウザで開く関数を返す。テストの後に開いたコンテキストを閉じる。"""
    yield from _open_pages(browser, stack)


@pytest.fixture
def short_timeout_web_page(
    browser: Browser, web_stack: Callable[..., Stack]
) -> Iterator[Callable[..., WebPage]]:
    """応答と送信のタイムアウトを 1 秒にした設定で app を立て、web_page と同じく画面を開く関数を返す。"""
    settings = make_settings(
        api={"web": {"timeouts": {"request_sec": WEB_TIMEOUT_SEC, "upload_sec": WEB_TIMEOUT_SEC}}}
    )
    yield from _open_pages(browser, web_stack(settings=settings))


def _open_pages(browser: Browser, stack: Stack) -> Iterator[Callable[..., WebPage]]:
    """stack の画面をブラウザで開く関数を渡し、使い終わったら開いたコンテキストを閉じる。"""
    opened: list[WebPage] = []

    def _open(
        *,
        engine: list[EngineReply] | None = None,
        upload: UploadReply | None = None,
        stored: dict[str, str] | None = None,
        hung: dict[str, int] | None = None,
    ) -> WebPage:
        """画面を開き、後片付けの対象に覚える。"""
        page = open_web_page(browser, stack, engine=engine, upload=upload, stored=stored, hung=hung)
        opened.append(page)
        return page

    yield _open
    for page in opened:
        page.page.context.close()
