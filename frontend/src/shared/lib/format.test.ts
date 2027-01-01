import { downloadName, formatBytes, formatClock, formatDateTime, formatDuration, formatName } from "./format";

// UTC の日時を日本時間の月日と時刻にする（正常系）
test("test_format_date_time", () => {
  // 実行・検証
  expect(formatDateTime("2026-03-01T15:04:00Z")).toBe("03/02 00:04");
});

// 秒の端数を切り捨てて分と秒にし、負の値は 0 秒にする（正常系）
test("test_format_duration", () => {
  // 実行・検証
  expect(formatDuration(125.9)).toBe("2:05");
  expect(formatDuration(-1)).toBe("0:00");
});

// 秒を 2 桁ずつの分と秒にする（正常系）
test("test_format_clock", () => {
  // 実行・検証
  expect(formatClock(65)).toBe("01:05");
});

// 大きさに応じて KB と MB の単位で表記する（正常系）
test("test_format_bytes", () => {
  // 実行・検証
  expect(formatBytes(540_000)).toBe("540 KB");
  expect(formatBytes(7_200_000)).toBe("7.2 MB");
});

// MIME タイプから形式の名前を取り出し、空なら webm にする（正常系）
test("test_format_name", () => {
  // 実行・検証
  expect(formatName("audio/mp4")).toBe("mp4");
  expect(formatName("audio/ogg;codecs=opus")).toBe("ogg");
  expect(formatName("")).toBe("webm");
});

// 録音した日時の日本時間と形式から、ファイル名を作成する（正常系）
test("test_download_name", () => {
  // 実行・検証
  expect(downloadName("2026-03-01T15:04:05Z", "audio/webm;codecs=opus")).toBe("voice-paste_20260302-000405.webm");
});
