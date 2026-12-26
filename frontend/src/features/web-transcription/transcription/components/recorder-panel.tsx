import { Badge, Button, Group, Progress, Stack, Text } from "@mantine/core";
import { Circle, Pause, Play, Square, Trash2 } from "lucide-react";
import { useState } from "react";

import { formatClock, formatDuration } from "@/shared/lib/format";

import { LOW_REMAINING_SEC, RECORDING_LIMIT_SEC } from "../constants";
import { type Recording, useTranscriptionStore } from "../store";
import { DiscardRecordingDialog } from "./discard-recording-dialog";
import classes from "./recorder-panel.module.css";
import { RecordingWaveform } from "./recording-waveform";

type RecorderPanelProps = {
  /** 録音中の音声（波形に使用する） */
  stream: MediaStream | null;
  onStop: () => void;
  onTogglePause: () => void;
  /** 破棄の確認で「破棄」を押した */
  onDiscard: () => void;
};

const SECONDS_PER_MINUTE = 60;
const PERCENT = 100;
const MARKER_SIZE = 10;
const ICON_SIZE = 18;

const elapsedLabel = (elapsedSec: number): string =>
  `経過時間 ${String(Math.floor(elapsedSec / SECONDS_PER_MINUTE))} 分 ${String(elapsedSec % SECONDS_PER_MINUTE)} 秒`;

/** 録音中・一時停止中の表示と操作。録音していなければ描かない */
export const RecorderPanel = (props: RecorderPanelProps) => {
  const recording = useTranscriptionStore((state) => state.recording);
  // 録音が止まったら操作の部品ごと外し、破棄の確認の開閉を次の録音へ持ち越さない
  return recording === null ? null : <RecorderControls recording={recording} {...props} />;
};

const RecorderControls = ({ recording, stream, onStop, onTogglePause, onDiscard }: RecorderPanelProps & { recording: Recording }) => {
  const [discardOpened, setDiscardOpened] = useState(false);
  const { status, elapsedSec } = recording;
  const paused = status === "paused";
  const remainingSec = RECORDING_LIMIT_SEC - elapsedSec;
  const low = remainingSec < LOW_REMAINING_SEC;

  return (
    <Stack gap="sm" className={classes["recorder"]} data-element="recorder">
      <Group justify="space-between">
        <Badge
          variant="light"
          color={paused ? "yellow" : "red"}
          leftSection={
            paused ? (
              <Square size={MARKER_SIZE} fill="currentColor" aria-hidden />
            ) : (
              <Circle size={MARKER_SIZE} fill="currentColor" aria-hidden />
            )
          }
          data-element="recording_state"
        >
          {paused ? "一時停止中" : "録音中"}
        </Badge>
        <Text
          component="span"
          variant={paused ? "dimmed" : "text"}
          className={classes["elapsed"]}
          role="timer"
          aria-label={elapsedLabel(elapsedSec)}
          data-element="recording_elapsed"
        >
          {formatClock(elapsedSec)}
        </Text>
      </Group>
      {stream !== null && <RecordingWaveform stream={stream} paused={paused} />}
      <Progress
        size="md"
        radius="xl"
        value={(elapsedSec / RECORDING_LIMIT_SEC) * PERCENT}
        aria-label="上限までの録音時間"
        data-element="recording_progress"
      />
      <Group justify="space-between">
        <Text size="xs" variant="dimmed">{`上限 ${formatClock(RECORDING_LIMIT_SEC)}`}</Text>
        <Text
          size="xs"
          variant={low ? "text" : "dimmed"}
          className={classes["remaining"]}
          data-low={low || undefined}
          data-element="recording_remaining"
        >
          {`残り ${formatDuration(remainingSec)}${low ? "（上限で自動送信）" : ""}`}
        </Text>
      </Group>
      <div className={classes["actions"]}>
        <Button size="md" leftSection={<Square size={ICON_SIZE} fill="currentColor" aria-hidden />} onClick={onStop} data-element="stop_button">
          録音停止・送信
        </Button>
        <Button
          size="md"
          variant="default"
          leftSection={paused ? <Play size={ICON_SIZE} aria-hidden /> : <Pause size={ICON_SIZE} aria-hidden />}
          onClick={onTogglePause}
          data-element="pause_button"
        >
          {paused ? "再開" : "一時停止"}
        </Button>
        <Button
          size="md"
          variant="light"
          color="red"
          leftSection={<Trash2 size={ICON_SIZE} aria-hidden />}
          onClick={() => {
            setDiscardOpened(true);
          }}
          data-element="discard_button"
        >
          破棄
        </Button>
      </div>
      <DiscardRecordingDialog
        opened={discardOpened}
        elapsedSec={elapsedSec}
        onClose={() => {
          setDiscardOpened(false);
        }}
        onConfirm={() => {
          setDiscardOpened(false);
          onDiscard();
        }}
      />
    </Stack>
  );
};
