/** ログの水準 */
type LogLevel = "debug" | "info" | "warn" | "error";

/** ログに添える値 */
type LogContext = Record<string, unknown>;

/** 1 つの水準の出力 */
type LogFn = (msg: string, ctx?: LogContext) => void;

/** 水準ごとの出力を持つロガー */
export type Logger = Record<LogLevel, LogFn>;

/** Error は JSON にすると空になるため、名前と本文にする */
const serializeValue = (value: unknown): unknown =>
  value instanceof Error ? { name: value.name, message: value.message } : value;

const serializeContext = (ctx: LogContext): LogContext =>
  Object.fromEntries(Object.entries(ctx).map(([key, value]) => [key, serializeValue(value)]));

const write = (level: LogLevel, component: string | undefined, msg: string, ctx?: LogContext): void => {
  if (level === "debug" && import.meta.env.PROD) return;
  const line = {
    ts: new Date().toISOString(),
    level,
    ...(component === undefined ? {} : { component }),
    msg,
    ...(ctx === undefined ? {} : { ctx: serializeContext(ctx) }),
  };
  console[level](JSON.stringify(line));
};

const createLogger = (component?: string): Logger => ({
  debug: (msg, ctx) => {
    write("debug", component, msg, ctx);
  },
  info: (msg, ctx) => {
    write("info", component, msg, ctx);
  },
  warn: (msg, ctx) => {
    write("warn", component, msg, ctx);
  },
  error: (msg, ctx) => {
    write("error", component, msg, ctx);
  },
});

/** 画面のログを 1 行 1 件の JSON でブラウザのコンソールへ出すロガー */
export const logger = {
  ...createLogger(),
  /** `component`（`{画面}:{部品}`）を付けて出すロガーを返却する */
  create: (component: string): Logger => createLogger(component),
};
