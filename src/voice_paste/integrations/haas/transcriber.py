"""録音を Haas の文字起こしのサーバー（POST /transcriptions）へ httpx の multipart で送信する。"""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, cast

import httpx

from voice_paste.integrations.haas.focus_audio import FocusAudioError, read_focus_audio
from voice_paste.shared.errors import EngineError
from voice_paste.shared.types import Transcript, TranscriptLine

if TYPE_CHECKING:
    from collections.abc import Callable

    from voice_paste.integrations.haas.settings import HaasSettings
    from voice_paste.shared.settings import HintVocabularyWord
    from voice_paste.shared.timeouts import TimeoutLimit
    from voice_paste.shared.types import ProgressFn

logger = logging.getLogger(__name__)

UNREACHABLE_ERRORS: tuple[type[httpx.TransportError], ...] = (
    httpx.NetworkError,
    httpx.RemoteProtocolError,
    httpx.ConnectTimeout,
)
"""再送の対象にする、サーバーへ届かない失敗。応答のタイムアウトは、サーバーが動いているため含めない。"""

HTTP_OK: int = 200
"""文字起こしに成功したときのステータス。"""


class HaasTranscriber:
    """録音を Haas の文字起こしのサーバーへ送信し、起こした文字を返す。"""

    def __init__(
        self,
        *,
        port: int,
        get_vocabulary: Callable[[], list[HintVocabularyWord]],
        get_settings: Callable[[], HaasSettings],
        ensure_server: Callable[[], object],
        connect_timeout: TimeoutLimit,
        response_timeout: TimeoutLimit,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        """サーバーのポートと、送信するたびに表記と読みの組・調整の値を読む関数と、接続・応答を待つ上限を受ける。transport はテストで差し替える。

        ensure_server は、サーバーの応答を確認し、無ければ起動して待つ関数。起動できなければ EngineError を送出する。
        """
        self._port = port
        self._get_vocabulary = get_vocabulary
        self._get_settings = get_settings
        self._ensure_server = ensure_server
        self._connect_timeout = connect_timeout
        self._response_timeout = response_timeout
        self._transport = transport

    def transcribe(
        self,
        audio_path: Path,
        *,
        on_progress: ProgressFn | None = None,
        hint: str | None = None,
        allow_focus: bool = False,
    ) -> Transcript:
        """録音を送信し、起こした文字と文ごとの始まりの時刻を返却する。起こした文字が空なら空文字と空の配列。

        on_progress は受けるが呼ばない（サーバーは途中の進みを返さない）。
        hint は受けるが使わない（読みを持たないため、_get_vocabulary の組を送信する）。
        allow_focus が真で、設定に登録音声があるときだけ登録音声を送信する。
        """
        # 1. 語があれば、表記と読みの組を JSON にする
        words = self._get_vocabulary()
        settings = self._get_settings()
        form: dict[str, str] = _tuning_form(settings)
        if words:
            form["vocabulary"] = json.dumps(
                [{"written": word.written, "reading": word.reading} for word in words],
                ensure_ascii=False,
            )

        # 2. フォーカスモードを適用してよい録音なら、登録音声を読み込む（読み込めなければ使用せずに起こす）
        audio = audio_path.read_bytes()
        files = {"audio": (audio_path.name, audio)}
        if allow_focus and settings.focus_audio:
            try:
                focus_audio = read_focus_audio(settings.focus_audio)
            except FocusAudioError as error:
                logger.warning("登録音声を読み込めず、フォーカスモードを使用しない（%s）", error)
            else:
                files["speaker_audio"] = (Path(settings.focus_audio).name, focus_audio)

        # 3. 録音・語・登録音声を送信する。サーバーへ届かなければ、サーバーを確認して同じ本文を 1 回だけ再送する
        started = time.perf_counter()
        resent = ""
        try:
            try:
                response = self._post(files, form)
            except UNREACHABLE_ERRORS as error:
                logger.warning(
                    "Haas のサーバーへ録音が届かないため、サーバーを確認して再送する（%s）",
                    type(error).__name__,
                )
                try:
                    self._ensure_server()
                except EngineError:
                    logger.exception("Haas のサーバーを再起動できない")
                    raise
                resent = "・再送"
                response = self._post(files, form)
        except httpx.HTTPError as error:
            reason = describe_transport_error(error, self._connect_timeout, self._response_timeout)
            logger.exception("Haas の文字起こしに失敗した（%s%s）", reason, resent)
            msg = f"Haas のサーバーへ送信できない（{reason}）"
            raise EngineError(msg) from error

        # 4. 成功なら起こした文字と文を返却する。それ以外はステータスと detail を理由にする
        if response.status_code != HTTP_OK:
            reason = _describe_failure(response)
            logger.error("Haas の文字起こしに失敗した（%s%s）", reason, resent)
            msg = f"Haas の文字起こしに失敗した（{reason}）"
            raise EngineError(msg)
        transcript = _read_transcript(response.json())
        logger.info(
            "Haas で起こした（%s バイト・%.2f 秒）", len(audio), time.perf_counter() - started
        )
        return transcript

    def _post(self, files: dict[str, tuple[str, bytes]], form: dict[str, str]) -> httpx.Response:
        """録音と項目を POST /transcriptions へ 1 回送信し、応答を返却する（ステータスは確認しない）。"""
        timeout = httpx.Timeout(self._response_timeout.sec, connect=self._connect_timeout.sec)
        with httpx.Client(timeout=timeout, transport=self._transport) as client:
            return client.post(
                f"http://127.0.0.1:{self._port}/transcriptions", files=files, data=form
            )


def describe_transport_error(
    error: httpx.HTTPError, connect_timeout: TimeoutLimit, response_timeout: TimeoutLimit
) -> str:
    """送信の失敗を例外の種類で表す。時間切れなら、待った側の上限値と設定のキーを添える。"""
    name = type(error).__name__
    if not isinstance(error, httpx.TimeoutException):
        return name
    is_connect = isinstance(error, httpx.ConnectTimeout)
    return f"{name}・{connect_timeout if is_connect else response_timeout}"


def _read_transcript(body: object) -> Transcript:
    """200 の応答の text と sentences から Transcript を組む。構造が違えば EngineError を送出する。"""
    # 起動の前から動いていた更新前のサーバーは sentences を返却しない
    fields = _as_object(body, "本文")
    text = fields.get("text")
    sentences = fields.get("sentences")
    if not isinstance(text, str):
        _raise_invalid_body("text")
    if not isinstance(sentences, list):
        _raise_invalid_body("sentences")
    lines: list[TranscriptLine] = []
    for sentence in cast("list[object]", sentences):
        item = _as_object(sentence, "sentences の要素")
        sentence_text = item.get("text")
        start_sec = item.get("start_sec")
        if not isinstance(sentence_text, str) or not isinstance(start_sec, int | float):
            _raise_invalid_body("sentences の text・start_sec")
        # 空の文は行にしない
        if sentence_text.strip():
            lines.append(TranscriptLine(text=sentence_text.strip(), start_sec=float(start_sec)))
    return Transcript(text=text.strip(), lines=lines)


def _as_object(value: object, item: str) -> dict[str, object]:
    """JSON のオブジェクトなら辞書として返却し、違えば EngineError を送出する。"""
    if not isinstance(value, dict):
        _raise_invalid_body(item)
    return cast("dict[str, object]", value)


def _raise_invalid_body(item: str) -> NoReturn:
    """応答の構造が違うことを理由にした EngineError を送出する。"""
    logger.error("Haas の応答の構造が違う（%s）", item)
    msg = f"Haas の応答の構造が違う（{item} が無いか型が違う）"
    raise EngineError(msg)


def _tuning_form(settings: HaasSettings) -> dict[str, str]:
    """要求ごとの調整の値を multipart の項目の文字列にする（guard は true / false）。"""
    return {
        "short_audio_limit_sec": str(settings.short_audio_limit_sec),
        "batch_size": str(settings.batch_size),
        "alpha": str(settings.alpha),
        "guard": "true" if settings.guard else "false",
        "chunk_sec": str(settings.chunk_sec),
        "search_sec": str(settings.search_sec),
        "window_sec": str(settings.window_sec),
        "separator": settings.separator,
        "mode": settings.mode,
    }


def _describe_failure(response: httpx.Response) -> str:
    """失敗の応答のステータスと problem+json の detail を 1 行にする。読めなければステータスだけを返す。"""
    try:
        detail = response.json()["detail"]
    except ValueError, KeyError, TypeError:
        return str(response.status_code)
    return f"{response.status_code}: {detail}"
