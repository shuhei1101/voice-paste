import { Group, Progress, Stack, Text } from "@mantine/core";

import { formatBytes } from "@/shared/lib/format";

import { useTranscriptionStore } from "../store";
import classes from "./file-sending-row.module.css";
import { StatusText } from "./status-text";

/** 選んで送信中のファイルの行。送信中のファイルが無ければ描かない */
export const FileSendingRow = () => {
  const fileSending = useTranscriptionStore((state) => state.fileSending);
  if (fileSending === null) return null;
  return (
    <Stack gap={4} data-element="file_sending">
      <Group gap={0} wrap="nowrap" data-element="file_sending_name">
        <Text size="xs" variant="dimmed" truncate="end" title={fileSending.name}>
          {fileSending.name}
        </Text>
        <Text size="xs" variant="dimmed" className={classes["size"]}>
          {`・${formatBytes(fileSending.size)}`}
        </Text>
      </Group>
      <StatusText tone="busy" label={`送信中 ${String(fileSending.percent)}%`} element="file_sending_state" />
      <Text size="xs" variant="dimmed" data-element="file_sending_preset">
        {`プリセット「${fileSending.presetLabel}」`}
      </Text>
      <Progress
        size="md"
        radius="xl"
        value={fileSending.percent}
        aria-label="送信の進捗"
        data-element="file_sending_progress"
      />
    </Stack>
  );
};
