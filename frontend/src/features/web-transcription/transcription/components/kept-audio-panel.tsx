import { Button, Group, Paper, Progress, Stack, Text } from "@mantine/core";
import { Download, RotateCw } from "lucide-react";

import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { downloadName, formatBytes, formatDateTime, formatDuration, formatName } from "@/shared/lib/format";

import { KEPT_ERROR_LABELS } from "../constants";
import { keptNeedsResend, optionsSuffix } from "../send-rules";
import { type SentWith, useTranscriptionStore } from "../store";
import classes from "./kept-audio-panel.module.css";
import { StatusText } from "./status-text";

type KeptAudioPanelProps = {
  /** 再送信 */
  onResend: () => void;
};

const ICON_SIZE = 18;

const keptMeta = (kept: KeptAudio, sentWith: SentWith | null): string => {
  const meta = `${formatDateTime(kept.recorded_at)} 録音・${formatDuration(kept.duration_sec)}・${formatName(kept.mime_type)}・${formatBytes(kept.size_bytes)}`;
  if (kept.state !== "sending" || sentWith === null) return meta;
  return `${meta}・プリセット「${sentWith.presetLabel}」${optionsSuffix(sentWith.options)}`;
};

const KeptState = ({ kept, percent }: { kept: KeptAudio; percent: number }) => {
  switch (kept.state) {
    case "sending":
      return <StatusText tone="busy" label={`送信中 ${String(percent)}%`} element="kept_state" />;
    case "sent":
      return <StatusText tone="ok" label="送信済み" element="kept_state" />;
    default:
      return <StatusText tone="error" label={KEPT_ERROR_LABELS[kept.state]} element="kept_state" />;
  }
};

/** 保存した Blob を、録った日時の名前でダウンロードさせる */
const download = (kept: KeptAudio): void => {
  const url = URL.createObjectURL(kept.blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = downloadName(kept.recorded_at, kept.mime_type);
  anchor.click();
  URL.revokeObjectURL(url);
};

/** 端末内の音声の行。端末内の音声が無ければ描かない */
export const KeptAudioPanel = ({ onResend }: KeptAudioPanelProps) => {
  const kept = useTranscriptionStore((state) => state.kept);
  const percent = useTranscriptionStore((state) => state.keptPercent);
  const sentWith = useTranscriptionStore((state) => state.keptSentWith);
  if (kept === null) return null;

  return (
    <Paper withBorder p="sm" data-element="kept">
      <Stack gap="xs">
        <Stack gap={4}>
          <Text size="sm" className={classes["label"]} data-element="kept_label">
            端末内の音声
          </Text>
          <Text size="xs" variant="dimmed" data-element="kept_meta">
            {keptMeta(kept, sentWith)}
          </Text>
          <KeptState kept={kept} percent={percent} />
        </Stack>
        <Group gap="sm">
          <Button
            size="md"
            variant="default"
            leftSection={<Download size={ICON_SIZE} aria-hidden />}
            onClick={() => {
              download(kept);
            }}
            data-element="download_button"
          >
            ダウンロード
          </Button>
          {keptNeedsResend(kept) && (
            <Button size="md" leftSection={<RotateCw size={ICON_SIZE} aria-hidden />} onClick={onResend} data-element="resend_button">
              再送信
            </Button>
          )}
        </Group>
        {kept.state === "sending" && (
          <Progress size="md" radius="xl" value={percent} aria-label="送信の進捗" data-element="kept_progress" />
        )}
      </Stack>
    </Paper>
  );
};
