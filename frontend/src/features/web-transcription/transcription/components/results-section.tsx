import { Group, Paper, Stack, Text, Title } from "@mantine/core";
import { useState } from "react";

import { MAX_RESULTS, RETENTION_MS } from "../constants";
import { type ResultEntry, useTranscriptionStore } from "../store";
import { DeleteResultDialog } from "./delete-result-dialog";
import { ResultItem } from "./result-item";
import classes from "./results-section.module.css";

const MS_PER_DAY = 24 * 60 * 60 * 1000;
const LIMITS_TEXT = `最大 ${String(MAX_RESULTS)} 件・保存 ${String(RETENTION_MS / MS_PER_DAY)} 日`;

/** 結果の区画。新しい順に並べ、削除は確認してから行う */
export const ResultsSection = () => {
  const results = useTranscriptionStore((state) => state.results);
  const removeResult = useTranscriptionStore((state) => state.removeResult);
  const [deleting, setDeleting] = useState<ResultEntry | null>(null);

  return (
    <Paper withBorder p="md" radius="md" component="section" aria-labelledby="results-heading">
      <Stack gap="sm">
        <Group justify="space-between">
          <Title order={2} size="h3" id="results-heading" data-element="results_heading">
            結果
          </Title>
          <Text size="xs" variant="dimmed" data-element="results_meta">
            {results.length === 0 ? LIMITS_TEXT : `${String(results.length)} 件・${LIMITS_TEXT}`}
          </Text>
        </Group>
        {results.length === 0 ? (
          <Text size="sm" variant="dimmed" data-element="results_empty">
            結果 0 件
          </Text>
        ) : (
          <Stack component="ul" gap="sm" className={classes["list"]} aria-live="polite" data-element="results_list">
            {results.map((entry, index) => (
              <ResultItem
                key={entry.jobId}
                entry={entry}
                position={index + 1}
                onDelete={() => {
                  setDeleting(entry);
                }}
              />
            ))}
          </Stack>
        )}
      </Stack>
      <DeleteResultDialog
        opened={deleting !== null}
        text={deleting?.text ?? ""}
        onClose={() => {
          setDeleting(null);
        }}
        onConfirm={() => {
          if (deleting !== null) removeResult(deleting.jobId);
          setDeleting(null);
        }}
      />
    </Paper>
  );
};
