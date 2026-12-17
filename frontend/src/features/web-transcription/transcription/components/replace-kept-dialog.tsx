import { Button, Group, Modal, Stack, Text } from "@mantine/core";

import type { KeptAudio } from "@/shared/adapters/kept-audio-db";
import { formatDateTime, formatDuration } from "@/shared/lib/format";

import { useCloseWatcher } from "../hooks/use-close-watcher";

type ReplaceKeptDialogProps = {
  opened: boolean;
  /** キャンセル・Esc・戻る操作・外側の押下 */
  onClose: () => void;
  onConfirm: () => void;
  /** 置き換える端末内の音声 */
  kept: KeptAudio;
};

/** 文字起こし前の端末内の音声を置き換えて録音するかの確認 */
export const ReplaceKeptDialog = ({ opened, onClose, onConfirm, kept }: ReplaceKeptDialogProps) => {
  const hasCloseWatcher = useCloseWatcher(opened, onClose);
  const recorded = `${formatDateTime(kept.recorded_at)}・${formatDuration(kept.duration_sec)}`;
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      centered
      withCloseButton={false}
      radius="md"
      shadow="md"
      closeOnEscape={!hasCloseWatcher}
      title={<span data-element="replace_title">文字起こし前の音声を置換しますか</span>}
    >
      <Stack gap="md">
        <Text size="sm" data-element="replace_body">
          {`端末内の文字起こし前の音声（${recorded}）を削除して録音（復元不可）。保存する場合: キャンセル後にダウンロード`}
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} data-autofocus data-element="replace_cancel">
            キャンセル
          </Button>
          <Button color="red" onClick={onConfirm} data-element="replace_confirm">
            置換して録音
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
};
