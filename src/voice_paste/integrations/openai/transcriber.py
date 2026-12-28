"""録音を OpenAI API の文字起こし（POST {base_url}/audio/transcriptions）へ httpx で送信する。"""

from __future__ import annotations

import logging
import random
import time
from typing import TYPE_CHECKING, NoReturn, cast

import httpx

from voice_paste.shared.errors import EngineError, PromptError
from voice_paste.shared.prompts import render_prompt
from voice_paste.shared.settings import HINT_SEPARATOR

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from pydantic import SecretStr

    from voice_paste.integrations.openai.settings import OpenAISettings
    from voice_paste.shared.timeouts import TimeoutLimit
    from voice_paste.shared.types import ProgressFn

logger = logging.getLogger(__name__)

OPENAI_PROMPT_ID: str = "openai-transcribe"
"""keywords[] を受けないモデルへ prompt で渡す手がかりのプロンプトファイルの ID。"""

OPENAI_MAX_RETRIES: int = 2
"""429・5xx・タイムアウト・接続できないときに送信し直す上限（最初の 1 回を含まない）。"""

OPENAI_RETRY_BASE_SEC: float = 0.5
"""送信し直しの待ちの基数（秒）。n 回目の待ちは 0 から基数 × 2^n の間の一様な乱数。"""

OPENAI_RETRY_MAX_SEC: float = 8.0
"""送信し直す前に待つ秒数の上限（Retry-After にもかける）。"""

OPENAI_MAX_AUDIO_BYTES: int = 26_204_569
"""送信する前に確かめる音声の大きさの上限（25 MB から要求の本文の固定の消費分を引いた値）。"""

OPENAI_AUDIO_SUFFIXES: frozenset[str] = frozenset(
    {".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".wav", ".webm"}
)
"""OpenAI API が受ける音声の拡張子（小文字）。"""

OPENAI_MAX_AUDIO_MB: int = 25
"""音声の大きさの上限として利用者に示す MB 数。"""

OPENAI_KEYWORDS_MODEL_PREFIX: str = "gpt-transcribe"
"""設定のモデルの名前がこれで始まれば、手がかりを keywords[]、言語を languages[] で渡す（スナップショットの名前も含める）。"""

OPENAI_KEYWORD_FORBIDDEN_CHARS: tuple[str, ...] = ("<", ">")
"""含むと OpenAI API が要求ごと拒む文字。改行は手がかりの語に入らないため持たない。"""

HTTP_OK: int = 200
"""文字起こしに成功したときのステータス。"""

HTTP_TOO_MANY_REQUESTS: int = 429
"""レートリミットのステータス。"""

HTTP_SERVER_ERROR_MIN: int = 500
"""サーバーの失敗として送信し直すステータスの下限。"""

TRANSCRIPTIONS_PATH: str = "/audio/transcriptions"
"""ベース URL の後ろにつなぐ文字起こしのパス。"""


class OpenAITranscriber:
    """録音を OpenAI API で文字に起こす。API キーはヘッダーにだけ載せ、ログにも例外の文にも書かない。"""

    def __init__(
        self,
        *,
        settings: OpenAISettings,
        api_key: SecretStr,
        connect_timeout: TimeoutLimit,
        response_timeout: TimeoutLimit,
        sleep: Callable[[float], None] = time.sleep,
        uniform: Callable[[float, float], float] = random.uniform,  # noqa: S311 再試行の待ち時間の揺らぎで、暗号用途ではない
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """モデル・言語・ベース URL と API キーと、接続・応答を待つ上限を受ける。sleep・uniform・transport はテストで差し替える。"""
        self._settings = settings
        self._api_key = api_key
        self._connect_timeout = connect_timeout
        self._response_timeout = response_timeout
        self._sleep = sleep
        self._uniform = uniform
        self._transport = transport

    def transcribe(
        self,
        audio_path: Path,
        *,
        on_progress: ProgressFn | None = None,
        hint: str | None = None,
    ) -> list[str]:
        """録音を送信し、起こした文字を 1 区間の並びで返す。起こした文字が空なら空の並びを返す。

        on_progress は受けるが呼ばない（OpenAI API は途中の進みを返さない）。
        """
        # 1. 送信する前に、音声の大きさと形式が受けられるかを手元で確かめる
        audio_size = self._check_audio(audio_path)

        # 2. 録音を送信する。一時的な失敗は回数の上限まで待って送信し直す
        url = f"{self._settings.base_url.rstrip('/')}{TRANSCRIPTIONS_PATH}"
        form = {
            "model": self._settings.model,
            "response_format": "json",
            **self.build_form(hint),
        }
        files = {"file": (audio_path.name, audio_path.read_bytes())}
        headers = {"Authorization": f"Bearer {self._api_key.get_secret_value()}"}

        started = time.perf_counter()
        attempt = 0
        # 応答の上限は、読み込み・書き込み・接続のプールからの取得のそれぞれに掛かる
        timeout = httpx.Timeout(self._response_timeout.sec, connect=self._connect_timeout.sec)
        with httpx.Client(
            timeout=timeout, follow_redirects=False, transport=self._transport
        ) as client:
            while True:
                try:
                    response = client.post(url, headers=headers, data=form, files=files)
                except httpx.TransportError as error:
                    # タイムアウト・接続できない: 回数の上限までなら待って送信し直す
                    failure = self._describe_transport_error(error)
                    retry_after = None
                else:
                    if response.status_code == HTTP_OK:
                        text = self._read_text(response)
                        logger.info(
                            "OpenAI API で起こした（%s・%s バイト・%.1f 秒・%s 回）",
                            self._settings.model,
                            audio_size,
                            time.perf_counter() - started,
                            attempt + 1,
                        )
                        return [text] if text else []
                    failure = self._describe_failure(response)
                    if not self._is_retryable(response.status_code):
                        # 4xx（429 を除く）・リダイレクト: 送信し直さない
                        self._fail(failure)
                    retry_after = self._parse_retry_after(response.headers.get("Retry-After"))

                if attempt >= OPENAI_MAX_RETRIES:
                    # 回数の上限まで送信し直しても失敗した
                    self._fail(failure)
                wait_sec = self._wait_seconds(attempt, retry_after)
                logger.warning("OpenAI API へ送信し直す（%s・%s 秒待つ）", failure, wait_sec)
                self._sleep(wait_sec)
                attempt += 1

    def build_form(self, hint: str | None) -> dict[str, str | list[str]]:
        """設定のモデルに合わせて、言語と手がかりを載せる multipart の項目を返す。list の値は同じ項目名で繰り返す。"""
        # 設定のモデルが keywords[] と languages[] で受けるモデルか
        if self._settings.model.startswith(OPENAI_KEYWORDS_MODEL_PREFIX):
            # 受ける: 言語は languages[]、手がかりは語に分けて keywords[] に入れる（language・prompt は入れない）
            form: dict[str, str | list[str]] = {"languages[]": [self._settings.language]}
            if hint:
                words = hint.split(HINT_SEPARATOR)
                keywords = [
                    word
                    for word in words
                    if not any(char in word for char in OPENAI_KEYWORD_FORBIDDEN_CHARS)
                ]
                if len(keywords) < len(words):
                    logger.warning(
                        "keywords[] に入れない語がある（%s 語）", len(words) - len(keywords)
                    )
                if keywords:
                    form["keywords[]"] = keywords
            return form
        # 受けない: 言語は language、手がかりがあればプロンプトファイルで描いた本文を prompt に入れる
        form = {"language": self._settings.language}
        if hint is not None:
            try:
                form["prompt"] = render_prompt(OPENAI_PROMPT_ID, {"hint": hint})
            except PromptError as error:
                logger.exception("OpenAI API のプロンプトを描けなかった（%s）", OPENAI_PROMPT_ID)
                msg = "OpenAI API のプロンプトを描けません"
                raise EngineError(msg) from error
        return form

    @staticmethod
    def _check_audio(audio_path: Path) -> int:
        """音声の大きさと拡張子が OpenAI API の受けられるものかを確かめ、大きさを返す。外れれば EngineError。"""
        audio_size = audio_path.stat().st_size
        suffix = audio_path.suffix.lower()
        if audio_size > OPENAI_MAX_AUDIO_BYTES:
            logger.warning("OpenAI API へ送信しない音声（%s バイト・%s）", audio_size, suffix)
            msg = f"音声が OpenAI API の上限（{OPENAI_MAX_AUDIO_MB} MB）を超えています"
            raise EngineError(msg)
        if suffix not in OPENAI_AUDIO_SUFFIXES:
            logger.warning("OpenAI API へ送信しない音声（%s バイト・%s）", audio_size, suffix)
            msg = f"OpenAI API が受けられない形式です（{suffix}）"
            raise EngineError(msg)
        return audio_size

    @staticmethod
    def _read_text(response: httpx.Response) -> str:
        """成功の応答の JSON から、起こした文字の前後の空白を除いて返す。読めなければ EngineError。"""
        try:
            text = response.json()["text"]
        except ValueError, KeyError, TypeError:
            logger.exception("OpenAI API の応答を読めなかった")
            msg = "OpenAI API の応答を読めません"
            raise EngineError(msg) from None
        if not isinstance(text, str):
            logger.error("OpenAI API の応答の text が文字でない")
            msg = "OpenAI API の応答を読めません"
            raise EngineError(msg)
        return text.strip()

    def _describe_transport_error(self, error: httpx.TransportError) -> str:
        """届かなかった理由を例外の種類で表す。時間切れなら、待った側の上限値と設定のキーを添える。"""
        name = type(error).__name__
        if not isinstance(error, httpx.TimeoutException):
            return name
        is_connect = isinstance(error, httpx.ConnectTimeout)
        return f"{name}・{self._connect_timeout if is_connect else self._response_timeout}"

    @staticmethod
    def _describe_failure(response: httpx.Response) -> str:
        """失敗の応答を、ステータスと JSON の error.type・error.code で表す（API キー・本文は含めない）。"""
        details = [str(response.status_code)]
        try:
            body = response.json()
        except ValueError:
            return details[0]
        error = cast("dict[str, object]", body).get("error") if isinstance(body, dict) else None
        if isinstance(error, dict):
            fields = cast("dict[str, object]", error)
            details.extend(str(fields[name]) for name in ("type", "code") if fields.get(name))
        return "・".join(details)

    @staticmethod
    def _is_retryable(status_code: int) -> bool:
        """レートリミットかサーバーの失敗のステータスか（送信し直す対象）。"""
        return status_code == HTTP_TOO_MANY_REQUESTS or status_code >= HTTP_SERVER_ERROR_MIN

    @staticmethod
    def _parse_retry_after(value: str | None) -> float | None:
        """Retry-After の秒数を返す。無い・秒数でないときは None。"""
        if value is None:
            return None
        stripped = value.strip()
        if stripped.isascii() and stripped.isdigit():
            return float(stripped)
        return None

    def _wait_seconds(self, attempt: int, retry_after: float | None) -> float:
        """送信し直す前に待つ秒数。Retry-After があればそれ、無ければ指数バックオフのジッター。上限で頭打ちにする。"""
        if retry_after is None:
            retry_after = self._uniform(0, OPENAI_RETRY_BASE_SEC * 2**attempt)
        return min(retry_after, OPENAI_RETRY_MAX_SEC)

    @staticmethod
    def _fail(failure: str) -> NoReturn:
        """失敗をログに残し、EngineError を送出する。"""
        logger.error("OpenAI API の文字起こしに失敗した（%s）", failure)
        msg = f"OpenAI API の文字起こしに失敗しました（{failure}）"
        raise EngineError(msg)
