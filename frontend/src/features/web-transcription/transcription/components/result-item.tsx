import {
  ActionIcon,
  Alert,
  Button,
  Code,
  Group,
  Paper,
  Progress,
  Spoiler,
  Stack,
  Text,
  Tooltip,
  VisuallyHidden,
} from "@mantine/core";
import { useClipboard, useMediaQuery } from "@mantine/hooks";
import { Check, ChevronDown, ChevronUp, Copy, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { formatDateTime, formatDuration } from "@/shared/lib/format";
import { logger } from "@/shared/lib/logger";

import { COPIED_MS, COPY_FAILED_TEXT } from "../constants";
import type { ResultEntry } from "../store";
import classes from "./result-item.module.css";
import { StatusText } from "./status-text";

type ResultItemProps = {
  entry: ResultEntry;
  /** 結果の一覧を上から数えた順番（1 始まり） */
  position: number;
  /** 削除ボタンを押した */
  onDelete: () => void;
};

const log = logger.create("web-transcription:result-item");

const ICON_SIZE = 16;
/** 起こした文字を折りたたまずに出す行数 */
const COLLAPSED_LINES = 5;
/** Mantine が px を rem に変換する基準 */
const REM_BASE_PX = 16;

const sourceLabel = (entry: ResultEntry): string =>
  entry.durationSec === null ? entry.source : `${entry.source}・${formatDuration(entry.durationSec)}`;

const PendingStatus = ({ entry }: { entry: ResultEntry }) => {
  const running = entry.state === "running";
  const withProgress = running && entry.reportsProgress;
  return (
    <>
      <StatusText
        tone="busy"
        label={`${running ? "文字起こし中" : "文字起こし待ち"}${withProgress ? ` ${String(entry.progress)}%` : ""}`}
        element="result_status"
      />
      {withProgress && (
        <Progress size="md" radius="xl" value={entry.progress} aria-label="文字起こしの進捗" data-element="result_progress" />
      )}
    </>
  );
};

const FailedStatus = ({ entry }: { entry: ResultEntry }) => (
  <>
    <StatusText
      tone="error"
      label={entry.state === "failed" ? "文字起こし失敗" : "結果消失"}
      element="result_status"
    />
    <Alert variant="light" color="red" p="xs" role="status" data-element="result_detail">
      {entry.state === "failed" ? (
        <>
          PC の voice-paste で文字起こしが停止。端末内の音声から再送信可
          <br />
          詳細: <Code>{entry.error ?? ""}</Code>
        </>
      ) : (
        "PC の voice-paste の再起動で結果が消失。端末内の音声から再送信可"
      )}
    </Alert>
  </>
);

/** 768px 以上はボタンの文言を出し、未満はアイコンだけにする */
const WIDE_QUERY = "(min-width: 48em)";

type CopyButtonProps = {
  copied: boolean;
  onCopy: () => void;
};

const CopyButton = ({ copied, onCopy }: CopyButtonProps) => {
  const wide = useMediaQuery(WIDE_QUERY);
  const icon = copied ? (
    <Check size={ICON_SIZE} color="var(--mantine-color-green-text)" aria-hidden />
  ) : (
    <Copy size={ICON_SIZE} aria-hidden />
  );

  return (
    <>
      <Tooltip label="コピー">
        {wide === true ? (
          <Button variant="default" leftSection={icon} onClick={onCopy} data-element="copy_button">
            コピー
          </Button>
        ) : (
          <ActionIcon variant="default" size="input-sm" aria-label="コピー" onClick={onCopy} data-element="copy_button">
            {icon}
          </ActionIcon>
        )}
      </Tooltip>
      <VisuallyHidden aria-live="polite">{copied ? "コピーしました" : ""}</VisuallyHidden>
    </>
  );
};

type Collapse = {
  maxHeight: number;
  /** `Spoiler` が高さを 16px 基準の rem に変換する分を打ち消す倍率 */
  scale: number;
};

/** 高さを取得するまでの値（折りたたまない） */
const NOT_COLLAPSED: Collapse = { maxHeight: Number.MAX_SAFE_INTEGER, scale: 1 };

type ResultTextProps = {
  text: string;
  /** 文字を入れる領域の読み上げ名 */
  label: string;
};

/** 起こした文字。`COLLAPSED_LINES` 行を超えたら折りたたむ */
const ResultText = ({ text, label }: ResultTextProps) => {
  // 行の高さはテーマ、文字の大きさの既定はブラウザーが決めるため、描画した要素から求める
  const [collapse, setCollapse] = useState(NOT_COLLAPSED);
  // ref の関数が描画のたびに変わると、測定と再描画を繰り返すため固定する
  const measure = useCallback((element: HTMLParagraphElement | null) => {
    if (element === null) return;
    const lineHeight = Number.parseFloat(getComputedStyle(element).lineHeight);
    const rootFontSize = Number.parseFloat(getComputedStyle(document.documentElement).fontSize);
    if (Number.isFinite(lineHeight) && Number.isFinite(rootFontSize)) {
      setCollapse({ maxHeight: lineHeight * COLLAPSED_LINES, scale: REM_BASE_PX / rootFontSize });
    }
  }, []);

  return (
    <Spoiler
      maxHeight={collapse.maxHeight}
      styles={{ content: { "--mantine-scale": collapse.scale } }}
      showLabel={
        <Group component="span" gap={4} wrap="nowrap">
          続きを読む
          <ChevronDown size={ICON_SIZE} aria-hidden />
        </Group>
      }
      hideLabel={
        <Group component="span" gap={4} wrap="nowrap">
          折りたたむ
          <ChevronUp size={ICON_SIZE} aria-hidden />
        </Group>
      }
      transitionDuration={0}
      attributes={{ control: { "data-element": "result_toggle" }, content: { "aria-label": label } }}
    >
      <Text ref={measure} size="sm" className={classes["text"]} data-element="result_text">
        {text === "" ? "文字なし" : text}
      </Text>
    </Spoiler>
  );
};

/** 結果 1 件を状態ごとに描く */
export const ResultItem = ({ entry, position, onDelete }: ResultItemProps) => {
  const done = entry.state === "done";
  const text = entry.text ?? "";
  const clipboard = useClipboard({ timeout: COPIED_MS });
  const { error } = clipboard;

  useEffect(() => {
    if (error !== null) log.error("クリップボードへ書き込めない", { error });
  }, [error]);

  const copy = (): void => {
    clipboard.reset();
    clipboard.copy(text);
  };

  return (
    <Paper component="li" withBorder p="sm" data-element="result">
      <Stack gap="xs">
        <Group justify="space-between" wrap="nowrap">
          <Group gap="xs" wrap="nowrap" className={classes["meta"]}>
            <Text size="xs" variant="dimmed" className={classes["time"]} data-element="result_time">
              {formatDateTime(entry.sentAt)}
            </Text>
            <Text size="xs" variant="dimmed" truncate title={sourceLabel(entry)} data-element="result_source">
              {sourceLabel(entry)}
            </Text>
          </Group>
          {done && (
            <Group gap="xs" wrap="nowrap">
              <CopyButton copied={clipboard.copied} onCopy={copy} />
              <Tooltip label="この結果を削除">
                <ActionIcon
                  variant="light"
                  color="red"
                  size="input-sm"
                  aria-label="この結果を削除"
                  onClick={onDelete}
                  data-element="delete_button"
                >
                  <Trash2 size={ICON_SIZE} aria-hidden />
                </ActionIcon>
              </Tooltip>
            </Group>
          )}
        </Group>
        {error !== null && (
          <Text size="xs" className={classes["copyError"]} role="alert" data-element="copy_error">
            {COPY_FAILED_TEXT}
          </Text>
        )}
        {(entry.state === "queued" || entry.state === "running") && <PendingStatus entry={entry} />}
        {(entry.state === "failed" || entry.state === "not_found") && <FailedStatus entry={entry} />}
        {done && <ResultText text={text} label={`${String(position)} 件目の起こした文字`} />}
      </Stack>
    </Paper>
  );
};
