"""Haas の文字起こしのサーバーの結合テストのフィクスチャ。"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from haas_server.app import create_app

from tests.integration.haas_server.helpers import PLAIN_MODEL_NAME, FakeAsrModel, FakeModel

if TYPE_CHECKING:
    from collections.abc import Iterator

PORT = 47824


@pytest.fixture
def model() -> FakeModel:
    """Haas のモデルの代わりを返す。"""
    return FakeModel()


@pytest.fixture
def client(model: FakeModel) -> Iterator[TestClient]:
    """偽のモデルを持つ app へ、許された Host で接続するクライアントを返す。"""
    app = create_app(model.engine(), port=PORT, request_shutdown=MagicMock())
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as test_client:
        yield test_client


@pytest.fixture
def plain_model() -> FakeModel:
    """表記の選択とフォーカスモードを持たない Haas のモデルの代わりを返却する。"""
    return FakeModel(asr=FakeAsrModel())


@pytest.fixture
def plain_client(plain_model: FakeModel) -> Iterator[TestClient]:
    """表記の選択とフォーカスモードを持たないモデル（Haas-ja-v1.0）の app へ接続するクライアントを返却する。"""
    engine = plain_model.engine(PLAIN_MODEL_NAME)
    app = create_app(engine, port=PORT, request_shutdown=MagicMock())
    with TestClient(app, base_url=f"http://127.0.0.1:{PORT}") as test_client:
        yield test_client
