import { Group, Loader, Text } from "@mantine/core";
import { Check, CircleAlert } from "lucide-react";

import classes from "./status-text.module.css";

type StatusTextProps = {
  tone: "busy" | "error" | "ok";
  label: string;
  /** 根の `data-element` */
  element: string;
};

const ICON_SIZE = 14;

const Marker = ({ tone }: Pick<StatusTextProps, "tone">) => {
  switch (tone) {
    case "busy":
      return <Loader type="oval" size="xs" color="blue" aria-hidden />;
    case "error":
      return <CircleAlert size={ICON_SIZE} aria-hidden />;
    case "ok":
      return <Check size={ICON_SIZE} aria-hidden />;
    default: {
      const unreachable: never = tone;
      return unreachable;
    }
  }
};

/** 送信中・失敗・済みの状態を、色つきの文字とマーカーで出す */
export const StatusText = ({ tone, label, element }: StatusTextProps) => (
  <Group
    gap={4}
    wrap="nowrap"
    className={classes["status"]}
    role={tone === "busy" ? "status" : undefined}
    data-tone={tone}
    data-element={element}
  >
    <Marker tone={tone} />
    <Text size="xs" className={classes["label"]}>
      {label}
    </Text>
  </Group>
);
