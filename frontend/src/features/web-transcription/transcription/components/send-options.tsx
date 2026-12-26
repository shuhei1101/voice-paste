import { Alert, Checkbox, Group, Select, Stack, Text } from "@mantine/core";
import { useQuery } from "@tanstack/react-query";
import { CircleAlert, Info } from "lucide-react";
import { useId } from "react";

import { FOLLOW_SETTINGS } from "../constants";
import { useGlossaryPresets } from "../hooks/use-glossary-presets";
import { engineQueryOptions } from "../queries";
import { presetLabel, presetNotFoundBody } from "../send-rules";
import { useTranscriptionStore } from "../store";

const ICON_SIZE = 18;

/** 空の id を除いて `aria-describedby` の値にする */
const describedBy = (ids: (string | false)[]): string | undefined => {
  const present = ids.filter((id): id is string => id !== false);
  return present.length === 0 ? undefined : present.join(" ");
};

/**
 * 入力欄の `aria-describedby` を付ける ref。
 * Mantine の Input は props の `aria-describedby` を説明・エラーの id で上書きするため、描画の後に付ける
 */
const describeInput = (value: string | undefined) => (input: HTMLInputElement | null) => {
  if (input === null) return;
  if (value === undefined) {
    input.removeAttribute("aria-describedby");
  } else {
    input.setAttribute("aria-describedby", value);
  }
};

/** 送信の指定（用語集のプリセット・話者分離・改行・画面を暗くしないか）と、取得失敗・一覧に無いプリセットのメッセージ */
export const SendOptions = () => {
  const presets = useGlossaryPresets();
  const engine = useQuery(engineQueryOptions());
  const selectedPreset = useTranscriptionStore((state) => state.selectedPreset);
  const diarize = useTranscriptionStore((state) => state.diarize);
  const lineBreaks = useTranscriptionStore((state) => state.lineBreaks);
  const keepScreenOn = useTranscriptionStore((state) => state.keepScreenOn);
  const recording = useTranscriptionStore((state) => state.recording !== null);
  const presetNotFound = useTranscriptionStore((state) => state.presetNotFound);
  const selectPreset = useTranscriptionStore((state) => state.selectPreset);
  const setDiarize = useTranscriptionStore((state) => state.setDiarize);
  const setLineBreaks = useTranscriptionStore((state) => state.setLineBreaks);
  const setKeepScreenOn = useTranscriptionStore((state) => state.setKeepScreenOn);

  const helpId = useId();
  const fetchNoticeId = useId();
  const notFoundId = useId();
  const unsupportedId = useId();

  const wakeLockSupported = "wakeLock" in navigator;
  const showDiarize = engine.data?.supports_diarize === true;
  const showLineBreaks = engine.data?.supports_line_breaks === true;
  const helpDescribedBy = recording && helpId;

  const presetOptions = [
    { value: FOLLOW_SETTINGS, label: presetLabel(FOLLOW_SETTINGS, presets.data) },
    ...(presets.data?.presets ?? []).map((name) => ({ value: name, label: name })),
  ];

  return (
    <Stack gap="sm">
      <Stack gap={4}>
        <Select
          label="用語集のプリセット"
          size="md"
          data={presetOptions}
          value={presets.isError ? FOLLOW_SETTINGS : selectedPreset}
          onChange={(value) => {
            if (value !== null) selectPreset(value);
          }}
          allowDeselect={false}
          disabled={recording}
          ref={describeInput(
            describedBy([helpDescribedBy, presets.isError && fetchNoticeId, presetNotFound !== null && notFoundId]),
          )}
          data-element="preset_select"
        />
        {recording && (
          <Text size="xs" variant="dimmed" id={helpId} data-element="preset_help">
            録音中は変更不可
          </Text>
        )}
      </Stack>
      {(showDiarize || showLineBreaks) && (
        <Group gap="lg" data-element="option_row">
          {showDiarize && (
            <Checkbox
              label="話者分離"
              checked={diarize}
              disabled={recording}
              aria-describedby={describedBy([helpDescribedBy])}
              onChange={(event) => {
                setDiarize(event.currentTarget.checked);
              }}
              data-element="diarize_check"
            />
          )}
          {showLineBreaks && (
            <Checkbox
              label="改行"
              checked={lineBreaks}
              disabled={recording}
              aria-describedby={describedBy([helpDescribedBy])}
              onChange={(event) => {
                setLineBreaks(event.currentTarget.checked);
              }}
              data-element="line_breaks_check"
            />
          )}
        </Group>
      )}
      <Stack gap={4}>
        <Checkbox
          label="録音中は画面を暗くしない"
          checked={keepScreenOn}
          disabled={!wakeLockSupported || recording}
          aria-describedby={describedBy([!wakeLockSupported && unsupportedId])}
          onChange={(event) => {
            setKeepScreenOn(event.currentTarget.checked);
          }}
          data-element="keep_screen_check"
        />
        {!wakeLockSupported && (
          <Text size="xs" variant="dimmed" id={unsupportedId} data-element="keep_screen_unsupported">
            このブラウザでは使えません。録音はできます
          </Text>
        )}
      </Stack>
      {engine.isError && (
        <Alert variant="light" color="yellow" role="status" icon={<Info size={ICON_SIZE} />} data-element="engine_fetch_notice">
          エンジンの情報を取得できませんでした。話者分離と改行は指定せずに送信します。
        </Alert>
      )}
      {presets.isError && (
        <Alert
          variant="light"
          color="yellow"
          role="status"
          icon={<Info size={ICON_SIZE} />}
          id={fetchNoticeId}
          data-element="preset_fetch_notice"
        >
          プリセットの一覧を取得できませんでした。送信した音声は、PC の設定で選択中のプリセットで補正します。
        </Alert>
      )}
      {presetNotFound !== null && (
        <Alert
          variant="light"
          color="red"
          title="選択したプリセットが見つかりません"
          icon={<CircleAlert size={ICON_SIZE} />}
          id={notFoundId}
          data-element="preset_not_found_error"
        >
          {presetNotFoundBody(presetNotFound)}
        </Alert>
      )}
    </Stack>
  );
};
