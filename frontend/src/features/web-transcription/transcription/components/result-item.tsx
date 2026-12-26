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
import { useEffect } from "react";

import { formatDateTime, formatDuration } from "@/shared/lib/format";
import { logger } from "@/shared/lib/logger";

import { COPIED_MS, COPY_FAILED_TEXT } from "../constants";
import type { ResultEntry } from "../store";
import classes from "./result-item.module.css";
import { StatusText } from "./status-text";

type ResultItemProps = {
  entry: ResultEntry;
  /** 削除ボタンを押した */
  onDelete: () => void;
};

const log = logger.create("web-transcription:result-item");

const ICON_SIZE = 16;
/** 起こした文字を折りたたむ高さ（`size="sm"` の 14px・行の高さ 1.55 で 5 行分） */
const COLLAPSED_HEIGHT_PX = Math.ceil(5 * 14 * 1.55);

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

const CopyButton = ({ text }: { text: string }) => {
  const clipboard = useClipboard({ timeout: COPIED_MS });
  const wide = useMediaQuery(WIDE_QUERY);
  const { error } = clipboard;

  useEffect(() => {
    if (error !== null) log.error("クリップボードへ書き込めない", { error });
  }, [error]);

  const icon = clipboard.copied ? (
    <Check size={ICON_SIZE} color="var(--mantine-color-green-text)" aria-hidden />
  ) : (
    <Copy size={ICON_SIZE} aria-hidden />
  );
  const copy = (): void => {
    clipboard.reset();
    clipboard.copy(text);
  };

  return (
    <>
      <Tooltip label="コピー">
        {wide === true ? (
          <Button variant="default" leftSection={icon} onClick={copy} data-element="copy_button">
            コピー
          </Button>
        ) : (
          <ActionIcon variant="default" size="input-sm" aria-label="コピー" onClick={copy} data-element="copy_button">
            {icon}
          </ActionIcon>
        )}
      </Tooltip>
      <VisuallyHidden aria-live="polite">{clipboard.copied ? "コピーしました" : ""}</VisuallyHidden>
      {error !== null && (
        <Text size="xs" className={classes["copyError"]} role="alert" data-element="copy_error">
          {COPY_FAILED_TEXT}
        </Text>
      )}
    </>
  );
};

/** 結果 1 件を状態ごとに描く */
export const ResultItem = ({ entry, onDelete }: ResultItemProps) => {
  const done = entry.state === "done";
  const text = entry.text ?? "";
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
              <CopyButton text={text} />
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
        {(entry.state === "queued" || entry.state === "running") && <PendingStatus entry={entry} />}
        {(entry.state === "failed" || entry.state === "not_found") && <FailedStatus entry={entry} />}
        {done && (
          <Spoiler
            maxHeight={COLLAPSED_HEIGHT_PX}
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
            attributes={{ control: { "data-element": "result_toggle" } }}
          >
            <Text size="sm" className={classes["text"]} data-element="result_text">
              {text === "" ? "文字なし" : text}
            </Text>
          </Spoiler>
        )}
      </Stack>
    </Paper>
  );
};
