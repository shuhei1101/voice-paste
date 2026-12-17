import { ActionIcon, Button, Code, Group, Paper, Progress, Spoiler, Stack, Text, VisuallyHidden } from "@mantine/core";
import { useClipboard } from "@mantine/hooks";
import { Check, Copy, Trash2 } from "lucide-react";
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
        <Progress size="sm" value={entry.progress} aria-label="文字起こしの進捗" data-element="result_progress" />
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
    <Text size="xs" c="dimmed" data-element="result_detail">
      {entry.state === "failed" ? (
        <>
          PC の voice-paste で文字起こしが停止。端末内の音声から再送信可
          <br />
          詳細: <Code>{entry.error ?? ""}</Code>
        </>
      ) : (
        "PC の voice-paste の再起動で結果が消失。端末内の音声から再送信可"
      )}
    </Text>
  </>
);

const CopyButton = ({ text }: { text: string }) => {
  const clipboard = useClipboard({ timeout: COPIED_MS });
  const { error } = clipboard;

  useEffect(() => {
    if (error !== null) log.error("クリップボードへ書き込めない", { error });
  }, [error]);

  return (
    <>
      <Button
        variant="default"
        size="xs"
        aria-label="コピー"
        title="コピー"
        leftSection={clipboard.copied ? <Check size={ICON_SIZE} aria-hidden /> : <Copy size={ICON_SIZE} aria-hidden />}
        onClick={() => {
          clipboard.reset();
          clipboard.copy(text);
        }}
        data-element="copy_button"
      >
        <Text span inherit visibleFrom="sm" aria-hidden>
          コピー
        </Text>
        <VisuallyHidden aria-live="polite">{clipboard.copied ? "コピーしました" : ""}</VisuallyHidden>
      </Button>
      {error !== null && (
        <Text size="xs" c="red" role="alert" data-element="copy_error">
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
          <Group gap="xs" wrap="nowrap" miw={0}>
            <Text size="xs" c="dimmed" className={classes.time} data-element="result_time">
              {formatDateTime(entry.sentAt)}
            </Text>
            <Text size="xs" c="dimmed" truncate title={sourceLabel(entry)} data-element="result_source">
              {sourceLabel(entry)}
            </Text>
          </Group>
          {done && (
            <Group gap="xs" wrap="nowrap">
              <CopyButton text={text} />
              <ActionIcon
                variant="subtle"
                color="red"
                aria-label="この結果を削除"
                title="この結果を削除"
                onClick={onDelete}
                data-element="delete_button"
              >
                <Trash2 size={ICON_SIZE} aria-hidden />
              </ActionIcon>
            </Group>
          )}
        </Group>
        {(entry.state === "queued" || entry.state === "running") && <PendingStatus entry={entry} />}
        {(entry.state === "failed" || entry.state === "not_found") && <FailedStatus entry={entry} />}
        {done && (
          <Spoiler
            maxHeight={COLLAPSED_HEIGHT_PX}
            showLabel="続きを読む"
            hideLabel="折りたたむ"
            attributes={{ control: { "data-element": "result_toggle" } }}
          >
            <Text size="sm" className={classes.text} data-element="result_text">
              {text === "" ? "文字なし" : text}
            </Text>
          </Spoiler>
        )}
      </Stack>
    </Paper>
  );
};
