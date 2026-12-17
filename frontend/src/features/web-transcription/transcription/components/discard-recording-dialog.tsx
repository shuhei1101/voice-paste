import { Button, Group, Modal, Stack, Text } from "@mantine/core";

import { formatDuration } from "@/shared/lib/format";

import { useCloseWatcher } from "../hooks/use-close-watcher";

type DiscardRecordingDialogProps = {
  opened: boolean;
  /** キャンセル・Esc・戻る操作 */
  onClose: () => void;
  onConfirm: () => void;
  /** 録った秒数 */
  elapsedSec: number;
};

/** 録音の破棄の確認。録音中の誤操作で閉じないよう、外側の押下では閉じない */
export const DiscardRecordingDialog = ({ opened, onClose, onConfirm, elapsedSec }: DiscardRecordingDialogProps) => {
  const hasCloseWatcher = useCloseWatcher(opened, onClose);
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      centered
      withCloseButton={false}
      radius="md"
      shadow="md"
      closeOnClickOutside={false}
      closeOnEscape={!hasCloseWatcher}
      title={<span data-element="discard_title">録音を破棄しますか</span>}
    >
      <Stack gap="md">
        <Text size="sm" data-element="discard_body">
          {`録った音声（${formatDuration(elapsedSec)}）は送信せず削除（復元不可）。端末内の前の音声は保持`}
        </Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} data-autofocus data-element="discard_cancel">
            キャンセル
          </Button>
          <Button color="red" onClick={onConfirm} data-element="discard_confirm">
            破棄
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
};
