import { downloadName, formatBytes, formatClock, formatDateTime, formatDuration, formatName } from "./format";

test("test_format_date_time", () => {
  expect(formatDateTime("2026-03-01T15:04:00Z")).toBe("03/02 00:04");
});

test("test_format_duration", () => {
  expect(formatDuration(125.9)).toBe("2:05");
  expect(formatDuration(-1)).toBe("0:00");
});

test("test_format_clock", () => {
  expect(formatClock(65)).toBe("01:05");
});

test("test_format_bytes", () => {
  expect(formatBytes(540_000)).toBe("540 KB");
  expect(formatBytes(7_200_000)).toBe("7.2 MB");
});

test("test_format_name", () => {
  expect(formatName("audio/mp4")).toBe("mp4");
  expect(formatName("audio/ogg;codecs=opus")).toBe("ogg");
  expect(formatName("")).toBe("webm");
});

test("test_download_name", () => {
  expect(downloadName("2026-03-01T15:04:05Z", "audio/webm;codecs=opus")).toBe("voice-paste_20260302-000405.webm");
});
