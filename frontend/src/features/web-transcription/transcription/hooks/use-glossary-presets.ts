import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";

import { FOLLOW_SETTINGS } from "../constants";
import { glossaryPresetsQueryOptions } from "../queries";
import { useTranscriptionStore } from "../store";

/** プリセットの一覧を取得し、一覧に無い選択を「設定に従う」へ戻す（取得の失敗では記録した名前を残す） */
export const useGlossaryPresets = () => {
  const query = useQuery(glossaryPresetsQueryOptions());
  const selectedPreset = useTranscriptionStore((state) => state.selectedPreset);
  const selectPreset = useTranscriptionStore((state) => state.selectPreset);
  const { data } = query;

  useEffect(() => {
    if (data === undefined || selectedPreset === FOLLOW_SETTINGS || data.presets.includes(selectedPreset)) return;
    selectPreset(FOLLOW_SETTINGS);
  }, [data, selectedPreset, selectPreset]);

  return query;
};
