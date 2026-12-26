"""用語集の一覧の解決、CSV の読み書き、誤変換の置き換え。"""

from __future__ import annotations

import csv
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

from voice_paste.shared.constants import SPEAKER_LABEL_PATTERN
from voice_paste.shared.errors import GlossaryReadError
from voice_paste.shared.settings import (
    DEFAULT_GLOSSARY_PRESET_NAME,
    EDGE_PHRASE_WILDCARD,
    EdgePhraseSettings,
    GlossaryPresetSettings,
    GlossarySettings,
    Settings,
)
from voice_paste.shared.types import GlossaryEntry, TranscriptLine

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

logger = logging.getLogger(__name__)

WRONG_COLUMN: str = "誤変換"
"""用語集の CSV の、誤変換の列の名前。"""

RIGHT_COLUMN: str = "正しい表記"
"""用語集の CSV の、正しい表記の列の名前。"""

ENABLED_COLUMN: str = "使う"
"""用語集の CSV の、行を補正に使うかの列の名前。"""

ENABLED_VALUE: str = "1"
"""列 `使う` で、オンを書く値。"""

DISABLED_VALUE: str = "0"
"""列 `使う` で、オフの値（列が無い・空・ほかの値はオン）。"""

DEFAULT_GLOSSARY_FILE_NAME: str = "yogo.csv"
"""`glossaries` も `glossary_path` も無いときに読む、settings.yaml と同じフォルダの用語集のファイル名。"""

GLOSSARY_FILE_PATTERN: str = "glossary_{number}.csv"
"""設定画面で追加した用語集の CSV のファイル名。number は 1 からの連番。"""

DELETED_MARK: str = "（削除）"
"""正しい表記が空の行で誤変換を削除したことを、置き換えのログの「→」の右に出す表示。"""

EDGE_TRAILING_CHARS: str = "。、，．,.!?！？ 　\t"
"""一致した文言の後ろに続くとき、文言と一緒に削除する句読点と空白。"""

EDGE_START_LABEL: str = "文頭"
"""文頭から削除したことを、削除した文言のログに出す表示。"""

EDGE_END_LABEL: str = "文末"
"""文末から削除したことを、削除した文言のログに出す表示。"""


def read_glossary_rows(path: Path) -> list[GlossaryEntry]:
    """用語集の CSV の行を、オン・オフと片方が空の行も含めて読む。ファイルが無ければ空を返す。

    開けない・UTF-8 でない・見出しの列が無い・csv が解釈できない CSV は、理由を持つ GlossaryReadError にする。
    """
    # 1. ファイルが無ければ空を返す
    if not path.exists():
        logger.warning("用語集が無い（%s）", path)
        return []

    # 2. UTF-8（BOM ありも）の CSV を列名で読み、前後の空白を除く
    rows: list[GlossaryEntry] = []
    try:
        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            # 見出しに誤変換と正しい表記の列が無ければ読めない
            if not {WRONG_COLUMN, RIGHT_COLUMN} <= set(reader.fieldnames or []):
                msg = "見出しに「誤変換」「正しい表記」の列がありません"
                raise GlossaryReadError(msg)
            for row in reader:
                wrong = (row.get(WRONG_COLUMN) or "").strip()
                right = (row.get(RIGHT_COLUMN) or "").strip()
                # 両方が空の行は飛ばす（片方だけが空の行は返す）
                if not wrong and not right:
                    continue
                # 3. 列 `使う` の値が 0 の行だけをオフにする
                enabled = (row.get(ENABLED_COLUMN) or "").strip() != DISABLED_VALUE
                rows.append(GlossaryEntry(wrong=wrong, right=right, enabled=enabled))
    except OSError as error:
        msg = f"ファイルを開けません（{error}）"
        raise GlossaryReadError(msg) from error
    except UnicodeDecodeError as error:
        msg = "文字コードが UTF-8 ではありません"
        raise GlossaryReadError(msg) from error
    except csv.Error as error:
        msg = f"CSV の書式が正しくありません（{error}）"
        raise GlossaryReadError(msg) from error
    return rows


def load_glossary(path: Path) -> list[GlossaryEntry]:
    """用語集の CSV から、補正に使う行（オンで、誤変換がある行。正しい表記が空の行は誤変換を削除する行）を読む。読めなければ空を返す。"""
    # 1. 行を読む（読めない CSV は補正せずに届けるため、空にする）
    try:
        rows = read_glossary_rows(path)
    except GlossaryReadError as error:
        logger.warning("用語集を読めなかった（%s: %s）", path, error)
        return []

    # 2. オフの行と、誤変換が空の行を飛ばす（正しい表記が空の行は、誤変換を削除する行として残す）
    entries = [row for row in rows if row.enabled and row.wrong]
    logger.info("用語集を読んだ（%s・%s 行・補正に使う %s 行）", path, len(rows), len(entries))
    return entries


def save_glossary(path: Path, entries: Sequence[GlossaryEntry]) -> None:
    """用語集の行を CSV へ書く。親のフォルダが無ければ作り、書けなければ元の CSV を変えずに OSError にする。"""
    # 1. 親のフォルダを作る
    path.parent.mkdir(parents=True, exist_ok=True)

    # 2. 同じフォルダの一時ファイルに、UTF-8（BOM あり）で見出しと行を書く（両方が空の行は書かない）
    written = [entry for entry in entries if entry.wrong or entry.right]
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8-sig",
        newline="",
        dir=path.parent,
        prefix=f"{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as temp_file:
        writer = csv.writer(temp_file)
        writer.writerow([WRONG_COLUMN, RIGHT_COLUMN, ENABLED_COLUMN])
        for entry in written:
            writer.writerow(
                [entry.wrong, entry.right, ENABLED_VALUE if entry.enabled else DISABLED_VALUE]
            )
        temp_path = Path(temp_file.name)

    # 3. 置き換える（置き換えられなければ一時ファイルを削除する）
    try:
        os.replace(temp_path, path)
    except OSError:
        temp_path.unlink(missing_ok=True)
        raise
    logger.info("用語集を書いた（%s・%s 行）", path, len(written))


def resolve_glossaries(settings: Settings, settings_dir: Path) -> list[GlossarySettings]:
    """設定から、CSV の場所を絶対パスにした用語集の一覧を返す。glossaries が空なら、今までの glossary_path の CSV を 1 つ目にする。"""
    # 1. glossaries が空なら、今までの用語集の CSV を 1 つ目の用語集にする
    if not settings.glossaries:
        # 相対パスの glossary_path は、今までと同じく起動したフォルダからの絶対パスにする
        legacy_path = (
            settings.glossary_path or settings_dir / DEFAULT_GLOSSARY_FILE_NAME
        ).absolute()
        return [GlossarySettings(name=legacy_path.stem, path=legacy_path)]

    # 2. glossaries の並びのまま、相対パスを settings_dir からのパスにする
    return [
        GlossarySettings(
            name=glossary.name,
            path=glossary.path if glossary.path.is_absolute() else settings_dir / glossary.path,
        )
        for glossary in settings.glossaries
    ]


def resolve_glossary_presets(
    settings: Settings, settings_dir: Path
) -> list[GlossaryPresetSettings]:
    """設定から用語集のプリセットの一覧を返す。glossary_presets が空なら、active_glossary の用語集だけを使う「既定」のプリセット 1 件にする。用語集の一覧に無い名前はプリセットから外す。"""
    # 1. 用語集の一覧を引き、名前の並びにする
    names = [glossary.name for glossary in resolve_glossaries(settings, settings_dir)]

    # 2. glossary_presets が空なら、active_glossary（無い・一覧に無ければ 1 つ目）の用語集だけを使う「既定」の 1 件にする
    if not settings.glossary_presets:
        legacy_name = settings.active_glossary if settings.active_glossary in names else names[0]
        return [GlossaryPresetSettings(name=DEFAULT_GLOSSARY_PRESET_NAME, glossaries=[legacy_name])]

    # 3. glossary_presets の並びのまま、各プリセットの用語集から一覧に無い名前を外す
    presets: list[GlossaryPresetSettings] = []
    for preset in settings.glossary_presets:
        kept = [name for name in preset.glossaries if name in names]
        removed = [name for name in preset.glossaries if name not in names]
        if removed:
            logger.warning(
                "用語集の一覧に無い名前をプリセットから外した（%s・%s）",
                preset.name,
                "、".join(removed),
            )
        presets.append(GlossaryPresetSettings(name=preset.name, glossaries=kept))
    return presets


def pick_glossary_preset(
    settings: Settings, settings_dir: Path, *, requested: str | None = None
) -> GlossaryPresetSettings:
    """用語集のプリセットの一覧から、補正に使うプリセットを返す。指定した名前があればそれ、無ければ active_glossary_preset、それも無い・一覧に無いときは 1 件目を返す。"""
    presets = resolve_glossary_presets(settings, settings_dir)

    # 指定した名前が一覧にあればそのプリセットを返す
    if requested is not None:
        found = next((preset for preset in presets if preset.name == requested), None)
        if found is not None:
            return found
        # 開始の後に設定でそのプリセットを削除した: 設定で選んでいるプリセットで補正する
        logger.warning(
            "指定された用語集のプリセットが無いため、設定で選んでいるプリセットで補正する（%s）",
            requested,
        )

    return next(
        (preset for preset in presets if preset.name == settings.active_glossary_preset),
        presets[0],
    )


def list_preset_glossaries(
    preset: GlossaryPresetSettings, glossaries: Sequence[GlossarySettings]
) -> list[GlossarySettings]:
    """用語集のプリセットが使う用語集を、プリセットに並べた順で返す。一覧に無い名前は飛ばす。"""
    by_name = {glossary.name: glossary for glossary in glossaries}
    return [by_name[name] for name in preset.glossaries if name in by_name]


def next_glossary_path(taken: Collection[Path], *, directory: Path) -> Path:
    """設定画面で追加する用語集の CSV の場所を、今あるファイルとも一覧の用語集とも重ならない連番で決める。ファイルは作らない。"""
    number = 1
    while True:
        candidate = directory.absolute() / GLOSSARY_FILE_PATTERN.format(number=number)
        # directory に無く、一覧にも無い最初の番号を使う（削除した用語集の CSV が残っていれば、その番号は使わない）
        if not candidate.exists() and candidate not in taken:
            return candidate
        number += 1


def apply_glossary(text: str, entries: list[GlossaryEntry]) -> str:
    """用語集の行の順に、前の行で置き換えた結果へ次の行を当てて誤変換を置き換える（正しい表記が空の行は誤変換を削除する）。行の頭の話者のラベルは置き換えない。"""
    # 1. 文字を改行で行に分け、始まりを持たない行にして補正する
    lines = [TranscriptLine(text=line, start_sec=None) for line in text.split("\n")]
    # 2. 補正した行の文字を改行でつなぐ
    return "\n".join(line.text for line in apply_glossary_lines(lines, entries))


def apply_glossary_lines(
    lines: list[TranscriptLine], entries: list[GlossaryEntry]
) -> list[TranscriptLine]:
    """行ごとの文字の誤変換を正しい表記へ置き換え、行の始まりの時刻をそのまま残す（置き換えの決まりは apply_glossary と同じ）。"""
    # 1. 0 行（話し声の無い音声・文言の削除で全ての行が消えた）なら、置き換えずに 0 行のまま返却する
    if not lines:
        return []

    # 2. 行ごとに、頭の話者のラベルを除いた文字を置き換えの対象にする
    labels, bodies = _split_line_labels(lines)

    # 3. 用語集の行の順に置き換え、4. 行の頭へ話者のラベルを戻して始まりの時刻をそのまま残す
    replaced = _replace_glossary_lines(bodies, entries)
    return [
        TranscriptLine(text=label + body, start_sec=line.start_sec)
        for line, label, body in zip(lines, labels, replaced, strict=True)
    ]


def split_speaker_label(text: str) -> tuple[str, str]:
    """1 行の文字を、頭の話者のラベル（無ければ空文字）と、残りの文字に分ける。"""
    matched = SPEAKER_LABEL_PATTERN.match(text)
    label = matched.group() if matched else ""
    return label, text[len(label) :]


def _split_line_labels(lines: list[TranscriptLine]) -> tuple[list[str], list[str]]:
    """行ごとの頭の話者のラベル（無ければ空文字）と、ラベルを除いた文字に分ける。"""
    labels: list[str] = []
    bodies: list[str] = []
    for line in lines:
        label, body = split_speaker_label(line.text)
        labels.append(label)
        bodies.append(body)
    return labels, bodies


def replace_glossary(
    text: str, entries: Sequence[GlossaryEntry]
) -> tuple[str, list[GlossaryEntry]]:
    """用語集の行の順に、誤変換を正しい表記へ置き換えた文字と、適用した行を返却する（正しい表記が空の行は誤変換を削除する）。ログは出さない。"""
    applied: list[GlossaryEntry] = []
    for entry in entries:
        # 誤変換を含むなら全て正しい表記へ置き換える（正しい表記が空なら誤変換が消える）
        if entry.wrong in text:
            text = text.replace(entry.wrong, entry.right)
            applied.append(entry)
    return text, applied


def _replace_glossary_lines(bodies: list[str], entries: list[GlossaryEntry]) -> list[str]:
    """全ての行の誤変換を正しい表記へ置き換え、適用した変換をログに残す。"""
    result, applied = replace_glossary("\n".join(bodies), entries)
    if applied:
        logger.info(
            "用語集で置き換えた（%s）",
            ", ".join(f"{entry.wrong}→{entry.right or DELETED_MARK}" for entry in applied),
        )
    # 用語集の行は改行を含まないので、行の数は変わらない
    return result.split("\n")


def _compile_edge_phrase(text: str) -> re.Pattern[str]:
    """文言を正規表現にする。`*` は改行をまたがない任意の文字列で、末尾の `*` は行の末尾まで、それ以外は最も短い一致にする。後ろに続く EDGE_TRAILING_CHARS は一緒に一致させる。"""
    parts = text.split(EDGE_PHRASE_WILDCARD)
    source = ""
    for index, part in enumerate(parts):
        source += re.escape(part)
        # 最後の部分の後ろには `*` が無い
        if index == len(parts) - 1:
            continue
        # 末尾の `*`（その後ろの部分が空）は行の末尾まで、途中・先頭の `*` は最短にする
        is_trailing = index == len(parts) - 2 and not parts[-1]
        source += ".*" if is_trailing else ".*?"
    return re.compile(f"{source}[{re.escape(EDGE_TRAILING_CHARS)}]*")


def _strip_start(
    lines: list[str],
    labels: list[str],
    starts: list[float | None],
    pattern: re.Pattern[str],
    removed: list[str],
) -> None:
    """1 行目の先頭に文言が一致する間、一致した文字を削除する。1 行目が空になったらその行を除いて次の行で続ける。

    lines は話者のラベルを除いた行、labels は行ごとの話者のラベル（無ければ空文字）、starts は行ごとの始まりの時刻で、
    行を除くときは全てから除く。
    """
    while lines:
        matched = pattern.match(lines[0])
        # 一致しないか、何も削除しない一致なら終える
        if matched is None or matched.end() == 0:
            return
        removed.append(f"{EDGE_START_LABEL}: {matched.group()}")
        lines[0] = lines[0][matched.end() :]
        # 1 行目が空になったら、その行を除く
        if not lines[0]:
            lines.pop(0)
            starts.pop(0)
            label = labels.pop(0)
            # 次の行がラベルの無い同じ話者の続きなら、除いた行のラベルを引き継ぐ
            if labels and not labels[0]:
                labels[0] = label


def _strip_end(
    lines: list[str],
    labels: list[str],
    starts: list[float | None],
    pattern: re.Pattern[str],
    removed: list[str],
    *,
    from_line_start: bool,
) -> None:
    """最後の行の末尾に文言が一致する間、一致した文字を削除する。最後の行が空になったらその行を除いて前の行で続ける。

    lines は話者のラベルを除いた行、labels は行ごとの話者のラベル（無ければ空文字）、starts は行ごとの始まりの時刻で、
    行を除くときは全てから除く。
    """
    while lines:
        line = lines[-1]
        # 先頭が `*` の文言は行の先頭から、それ以外は最も後ろから始まる一致を探す
        candidates = [0] if from_line_start else range(len(line) - 1, -1, -1)
        start = next((index for index in candidates if pattern.fullmatch(line, index)), None)
        if start is None:
            return
        removed.append(f"{EDGE_END_LABEL}: {line[start:]}")
        # 削除した後の行の末尾の空白も除く
        lines[-1] = line[:start].rstrip()
        # 最後の行が空になったら、その行を除く
        if not lines[-1]:
            lines.pop()
            labels.pop()
            starts.pop()


def strip_edge_phrases(text: str, phrases: Sequence[EdgePhraseSettings]) -> str:
    """一覧の行を上から順に、前の行で削除した結果へ当て、起こした文字の文頭・文末に一致した文言だけを削除する。全て消えたら空文字を返す。行の頭の話者のラベルは文頭に含めない。"""
    # 1. 文字を改行で行に分け、始まりを持たない行にして削除する
    lines = [TranscriptLine(text=line, start_sec=None) for line in text.split("\n")]
    # 2. 残った行の文字を改行でつなぐ
    return "\n".join(line.text for line in strip_edge_phrase_lines(lines, phrases))


def strip_edge_phrase_lines(
    lines: list[TranscriptLine], phrases: Sequence[EdgePhraseSettings]
) -> list[TranscriptLine]:
    """一覧の行を上から順に当て、最初の行の先頭・最後の行の末尾に一致した文言だけを削除し、残った行の始まりの時刻をそのまま残す。"""
    # 1. 行ごとに、頭の話者のラベルを除く（文頭は話者のラベルの後ろから数える）
    labels, bodies = _split_line_labels(lines)
    starts = [line.start_sec for line in lines]

    # 2. 一覧の行を上から順に当て、3. 行の頭へ話者のラベルを戻して始まりの時刻とともに返却する
    _strip_edges(bodies, labels, starts, phrases)
    return [
        TranscriptLine(text=label + body, start_sec=start)
        for label, body, start in zip(labels, bodies, starts, strict=True)
    ]


def _strip_edges(
    lines: list[str],
    labels: list[str],
    starts: list[float | None],
    phrases: Sequence[EdgePhraseSettings],
) -> None:
    """一覧の行を上から順に、前の行で削除した結果へ当てて文頭・文末の文言を削除する（lines・labels・starts を書き換える）。"""
    removed: list[str] = []
    for phrase in phrases:
        # 文言が空の行は飛ばす
        if not phrase.text:
            continue
        pattern = _compile_edge_phrase(phrase.text)
        # 位置が文頭か両方なら、1 行目の先頭から削除する
        if phrase.position in ("start", "both"):
            _strip_start(lines, labels, starts, pattern, removed)
        # 位置が文末か両方なら、最後の行の末尾から削除する
        if phrase.position in ("end", "both"):
            _strip_end(
                lines,
                labels,
                starts,
                pattern,
                removed,
                from_line_start=phrase.text.startswith(EDGE_PHRASE_WILDCARD),
            )

    # 削除したものがあればログに残す
    if removed:
        logger.info("文頭・文末の文言を削除した（%s）", ", ".join(removed))
