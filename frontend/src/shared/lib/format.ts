/** 日時とダウンロードのファイル名の時間帯 */
export const TIME_ZONE = "Asia/Tokyo";

const dateTimeFormat = new Intl.DateTimeFormat("ja-JP", {
  timeZone: TIME_ZONE,
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
});

const stampFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: TIME_ZONE,
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
});

const numberFormat = new Intl.NumberFormat("ja-JP", { maximumFractionDigits: 1 });

const BYTES_PER_KB = 1000;
const BYTES_PER_MB = 1_000_000;
const SECONDS_PER_MINUTE = 60;

const wholeSeconds = (totalSec: number): number => Math.max(0, Math.floor(totalSec));

const twoDigits = (value: number): string => String(value).padStart(2, "0");

/** ISO 8601 の日時を `MM/DD HH:mm` にする */
export const formatDateTime = (iso: string): string => dateTimeFormat.format(new Date(iso));

/** 秒数を `m:ss` にする（負は 0、端数は切り捨て） */
export const formatDuration = (totalSec: number): string => {
  const sec = wholeSeconds(totalSec);
  return `${String(Math.floor(sec / SECONDS_PER_MINUTE))}:${twoDigits(sec % SECONDS_PER_MINUTE)}`;
};

/** 秒数を `mm:ss` にする */
export const formatClock = (totalSec: number): string => {
  const sec = wholeSeconds(totalSec);
  return `${twoDigits(Math.floor(sec / SECONDS_PER_MINUTE))}:${twoDigits(sec % SECONDS_PER_MINUTE)}`;
};

/** バイト数を `540 KB`・`7.2 MB` にする（1 MB = 1,000,000 バイト、小数は 1 桁） */
export const formatBytes = (bytes: number): string =>
  bytes < BYTES_PER_MB
    ? `${numberFormat.format(Math.round(bytes / BYTES_PER_KB))} KB`
    : `${numberFormat.format(bytes / BYTES_PER_MB)} MB`;

/** MediaRecorder の形式から `webm`・`mp4`・`ogg` を返却する（どれも含まなければ `webm`） */
export const formatName = (mimeType: string): string => {
  if (mimeType.includes("webm")) return "webm";
  if (mimeType.includes("mp4")) return "mp4";
  if (mimeType.includes("ogg")) return "ogg";
  return "webm";
};

/** `voice-paste_YYYYMMDD-HHmmss.{形式の名前}` を作る（東京の時間帯、24 時間制） */
export const downloadName = (recordedAt: string, mimeType: string): string => {
  const parts = Object.fromEntries(
    stampFormat.formatToParts(new Date(recordedAt)).map((part) => [part.type, part.value]),
  ) as Partial<Record<Intl.DateTimeFormatPartTypes, string>>;
  const date = `${parts.year ?? ""}${parts.month ?? ""}${parts.day ?? ""}`;
  const time = `${parts.hour ?? ""}${parts.minute ?? ""}${parts.second ?? ""}`;
  return `voice-paste_${date}-${time}.${formatName(mimeType)}`;
};
