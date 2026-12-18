import { Blockquote, Button, Group, Modal, Stack, Text } from "@mantine/core";

import { useCloseWatcher } from "../hooks/use-close-watcher";

type DeleteResultDialogProps = {
  opened: boolean;
  /** キャンセル・Esc・戻る操作・外側の押下 */
  onClose: () => void;
  onConfirm: () => void;
  /** 削除する結果の起こした文字 */
  text: string;
};

/** 結果の削除の確認 */
export const DeleteResultDialog = ({ opened, onClose, onConfirm, text }: DeleteResultDialogProps) => {
  const hasCloseWatcher = useCloseWatcher(opened, onClose);
  return (
    <Modal
      opened={opened}
      onClose={onClose}
      centered
      withCloseButton={false}
      radius="md"
      shadow="md"
      closeOnEscape={!hasCloseWatcher}
      title={<span data-element="delete_title">結果を削除しますか</span>}
    >
      <Stack gap="md">
        <Text size="sm" data-element="delete_body">
          この端末から削除（復元不可）。PC の履歴は保持
        </Text>
        <Blockquote p="sm" data-element="delete_quote">
          <Text size="sm" lineClamp={3}>
            {text}
          </Text>
        </Blockquote>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose} data-autofocus data-element="delete_cancel">
            キャンセル
          </Button>
          <Button color="red" onClick={onConfirm} data-element="delete_confirm">
            削除
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
};
