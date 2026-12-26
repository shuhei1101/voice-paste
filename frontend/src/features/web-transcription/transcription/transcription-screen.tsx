import { Container, Group, Stack, Text, Title } from "@mantine/core";

import { ResultsSection } from "./components/results-section";
import { SendSection } from "./components/send-section";
import { useKeptAudioRestore } from "./hooks/use-kept-audio-restore";
import { useResultPolling } from "./hooks/use-result-polling";
import { useWakeLock } from "./hooks/use-wake-lock";
import { useTranscriptionStore } from "./store";

/** 外の端末の文字起こしの画面 */
export const TranscriptionScreen = () => {
  useKeptAudioRestore();
  useResultPolling();
  const keepScreenOn = useTranscriptionStore((state) => state.keepScreenOn);
  const recording = useTranscriptionStore((state) => state.recording !== null);
  useWakeLock(keepScreenOn && recording);

  return (
    <Container component="main" size="sm" py="md">
      <Stack gap="md">
        <Group component="header" gap="xs" align="baseline" data-element="page_title">
          <Title order={1} size="h2">
            voice-paste
          </Title>{" "}
          <Text variant="dimmed">文字起こし</Text>
        </Group>
        <SendSection />
        <ResultsSection />
      </Stack>
    </Container>
  );
};
