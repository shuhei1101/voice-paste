"""haas_server/sentences.py（list_sentences）の単体テスト。"""

from __future__ import annotations

import pytest


def test_list_sentences() -> None:
    """文末の文字で区切り、区切りの始まりを加算する（正常系）。"""
    from haas_server.sentences import CharTimes, list_sentences

    # 準備
    times = CharTimes(text="晴れ。雨。", starts=[0.4, 0.6, 0.8, 2.0, 2.2, 2.4])

    # 実行
    sentences = list_sentences("晴れ。雨。", times, 30.0)

    # 検証
    assert [(sentence.text, sentence.start_sec) for sentence in sentences] == [
        ("晴れ。", pytest.approx(30.4)),
        ("雨。", pytest.approx(32.0)),
    ]


def test_list_sentences_when_vocabulary_changed() -> None:
    """Vocabulary で置き換わった文字で始まる文は、置き換わった範囲の先頭の文字の時刻にする（正常系）。"""
    from haas_server.sentences import CharTimes, list_sentences

    # 準備（Vocabulary 無しでは「入り口」、Vocabulary ありでは「入口」）
    times = CharTimes(text="待つ。入り口で。", starts=[0.1, 0.3, 0.5, 1.0, 1.2, 1.4, 1.6, 1.8])

    # 実行
    sentences = list_sentences("待つ。入口で。", times, 0.0)

    # 検証
    assert [(sentence.text, sentence.start_sec) for sentence in sentences] == [
        ("待つ。", pytest.approx(0.1)),
        ("入口で。", pytest.approx(1.0)),
    ]


def test_list_sentences_when_no_sentence_end() -> None:
    """文末の文字が無ければ末尾までを 1 文にする（正常系）。"""
    from haas_server.sentences import CharTimes, list_sentences

    # 準備
    times = CharTimes(text="こんにちは", starts=[0.2, 0.3, 0.4, 0.5, 0.6])

    # 実行
    sentences = list_sentences("こんにちは", times, 0.0)

    # 検証
    assert [(sentence.text, sentence.start_sec) for sentence in sentences] == [
        ("こんにちは", pytest.approx(0.2))
    ]


def test_list_sentences_when_times_empty() -> None:
    """Vocabulary 無しの文字が空なら区切りの始まりにする（正常系）。"""
    from haas_server.sentences import CharTimes, list_sentences

    # 準備
    times = CharTimes(text="", starts=[])

    # 実行
    sentences = list_sentences("Haas。", times, 12.0)

    # 検証
    assert [(sentence.text, sentence.start_sec) for sentence in sentences] == [
        ("Haas。", pytest.approx(12.0))
    ]


def test_list_sentences_when_blank() -> None:
    """空白だけの文字は文を持たない（正常系）。"""
    from haas_server.sentences import CharTimes, list_sentences

    # 準備
    times = CharTimes(text="", starts=[])

    # 実行
    sentences = list_sentences(" ", times, 0.0)

    # 検証
    assert [(sentence.text, sentence.start_sec) for sentence in sentences] == []
