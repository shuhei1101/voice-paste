import { logger } from "./logger";

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

// 時刻・レベル・出力元・メッセージ・補足の情報を JSON の 1 行で出力する（正常系）
test("test_logger_create", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-03-01T15:04:05.000Z"));
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});

  logger.create("t:x").warn("m", { a: 1 });

  expect(warn).toHaveBeenCalledTimes(1);
  expect(warn).toHaveBeenCalledWith(
    JSON.stringify({ ts: "2026-03-01T15:04:05.000Z", level: "warn", component: "t:x", msg: "m", ctx: { a: 1 } }),
  );
});

// 補足の情報の Error は、名前とメッセージに変換して出力する（正常系）
test("test_logger_when_ctx_has_error", () => {
  const error = vi.spyOn(console, "error").mockImplementation(() => {});

  logger.create("t:x").error("m", { cause: new Error("boom") });

  const line = JSON.parse(error.mock.calls[0]?.[0] as string) as { ctx: { cause: unknown } };
  expect(line.ctx.cause).toEqual({ name: "Error", message: "boom" });
});
