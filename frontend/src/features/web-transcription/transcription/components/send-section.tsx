import { Alert, Button, FileButton, Paper, SimpleGrid, Stack, Text, Title } from "@mantine/core";
import { Circle, CircleAlert, FileAudio, Info } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useRecorder } from "../hooks/use-recorder";
import { useSendAudio } from "../hooks/use-send-audio";
import { keptNeedsResend } from "../send-rules";
import { useTranscriptionStore } from "../store";
import { FileSendingRow } from "./file-sending-row";
import { KeptAudioPanel } from "./kept-audio-panel";
import { RecorderPanel } from "./recorder-panel";
import { ReplaceKeptDialog } from "./replace-kept-dialog";
import { SendOptions } from "./send-options";

const ICON_SIZE = 18;

/** 音声送信の区画。録音とファイルの送信を部品の操作へつなぐ */
export const SendSection = () => {
  const kept = useTranscriptionStore((state) => state.kept);
  const recording = useTranscriptionStore((state) => state.recording !== null);
  const sending = useTranscriptionStore((state) => state.fileSending !== null || state.kept?.state === "sending");
  const limitNotice = useTranscriptionStore((state) => state.limitNotice);
  const sendError = useTranscriptionStore((state) => state.sendError);
  const [replaceOpened, setReplaceOpened] = useState(false);
  const [focusRecordButton, setFocusRecordButton] = useState(false);
  const recordButtonRef = useRef<HTMLButtonElement>(null);
  const resetFileRef = useRef<() => void>(null);

  const { sendFile, sendRecorded, resendKept } = useSendAudio();
  const recorder = useRecorder({
    onFinished: (recorded) => {
      void sendRecorded(recorded);
    },
    onDiscarded: () => {
      setFocusRecordButton(true);
    },
  });

  // 破棄した後は、録音開始ボタンが描画されてからフォーカスを移す
  useEffect(() => {
    if (!focusRecordButton || recording) return;
    recordButtonRef.current?.focus();
    setFocusRecordButton(false);
  }, [focusRecordButton, recording]);

  const needsResend = keptNeedsResend(kept);

  return (
    <Paper withBorder p="md" radius="md" component="section" aria-labelledby="send-heading">
      <Stack gap="md">
        <Title order={2} size="h3" id="send-heading" data-element="send_heading">
          音声送信
        </Title>
        <SendOptions />
        {!recording && (
          <>
            {/* 狭い幅では縦に並べる */}
            <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="sm" data-element="send_actions">
              <Button
                ref={recordButtonRef}
                size="md"
                fullWidth
                variant={needsResend ? "default" : "filled"}
                leftSection={<Circle size={ICON_SIZE} fill="currentColor" aria-hidden />}
                disabled={sending}
                onClick={() => {
                  if (needsResend) {
                    setReplaceOpened(true);
                  } else {
                    void recorder.start();
                  }
                }}
                data-element="record_button"
              >
                録音開始
              </Button>
              <FileButton
                accept="audio/*"
                resetRef={resetFileRef}
                disabled={sending}
                onChange={(file) => {
                  if (file === null) return;
                  // 同じファイルをもう一度選べるよう、選択を戻す
                  resetFileRef.current?.();
                  void sendFile(file);
                }}
                inputProps={{ "data-element": "file_input" } as Record<string, string>}
              >
                {(props) => (
                  <Button
                    {...props}
                    size="md"
                    fullWidth
                    variant="default"
                    leftSection={<FileAudio size={ICON_SIZE} aria-hidden />}
                    disabled={sending}
                  >
                    ファイル送信
                  </Button>
                )}
              </FileButton>
            </SimpleGrid>
            <Text size="xs" variant="dimmed" data-element="send_hint">
              録音 最大 30 分・ファイル 100 MB 未満
            </Text>
          </>
        )}
        {recording && (
          <RecorderPanel
            stream={recorder.stream}
            onStop={recorder.stop}
            onTogglePause={recorder.togglePause}
            onDiscard={recorder.discard}
          />
        )}
        <FileSendingRow />
        {limitNotice && (
          <Alert variant="light" color="yellow" role="status" icon={<Info size={ICON_SIZE} />} data-element="limit_notice">
            上限 30 分に到達。録音停止・送信中
          </Alert>
        )}
        {sendError !== null && (
          <Alert
            variant="light"
            color="red"
            role="alert"
            title={sendError.title}
            icon={<CircleAlert size={ICON_SIZE} />}
            data-element="send_error"
          >
            {sendError.body}
          </Alert>
        )}
        <KeptAudioPanel
          onResend={() => {
            void resendKept();
          }}
        />
      </Stack>
      {kept !== null && (
        <ReplaceKeptDialog
          opened={replaceOpened}
          kept={kept}
          onClose={() => {
            setReplaceOpened(false);
          }}
          onConfirm={() => {
            setReplaceOpened(false);
            void recorder.start();
          }}
        />
      )}
    </Paper>
  );
};
