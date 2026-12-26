// PR 450 のモックの場面（?scene=）とデータの量（?data=）の切り替えと、長さ・件数が変わる値の描画

const params = new URLSearchParams(location.search);
const pick = (key, names, fallback) => (names.includes(params.get(key)) ? params.get(key) : fallback);

/** 切れ目の無い文字を、指定した長さまで繰り返す */
const fill = (seed, length) => seed.repeat(Math.ceil(length / seed.length)).slice(0, length);

const PRESET = "customer-support_2026Q4-weekly-meeting_glossary_";
const FILE = "2026-10-22_weekly-meeting_recording_final_reviewed_";
const DETAIL = "C:/Users/voice/AppData/Local/voice-paste/worker/logs/";
const BODY = "https://voice-paste.example.com/web/transcriptions/3f9c2a7e5b1d4c8a9e0f6b2d7c1a5e8f/";
const LINES = ["来週の打ち合わせは火曜日の午後に移します。", "資料は月曜日までに配置してください。", "録音の上限は 30 分のままにします。", "長い会議は区切って送信します。", "用語集のプリセットは会議用にします。", "次回までに画面を確認します。"];

/** データの量ごとの値。長い（200 字）は画面設計の最大の長さ、上限を超える（600 字）はその 3 倍 */
const longData = (length, results) => ({
  active: fill(PRESET, length),
  preset: fill(PRESET, length),
  file: `${fill(FILE, length)}.m4a`,
  size: "99.9 MB",
  error: `${fill(DETAIL, length)}.log`,
  text: fill(BODY, length * 3),
  presets: [fill(PRESET, length), "会議"],
  results,
});
const DATA = {
  normal: { active: "会議", preset: "会議", file: "interview-part2.m4a", size: "38.4 MB", error: "文字起こしワーカー無応答", text: LINES.join("\n"), presets: ["既定", "会議", "下書き"], results: 4 },
  long: longData(200, 4),
  many: { active: "会議", preset: "会議", file: "interview-part2.m4a", size: "38.4 MB", error: "文字起こしワーカー無応答", text: LINES.join("\n"), presets: Array.from({ length: 500 }, (_, i) => `会議 ${String(i + 1)}`), results: 10 },
  over: longData(600, 10),
  empty: { active: "既定", preset: "設定に従う（既定）", file: "a.m4a", size: "1 KB", error: "", text: "", presets: [], results: 0 },
};

const dataName = pick("data", Object.keys(DATA), "normal");
const data = DATA[dataName];
const buttons = [...document.querySelectorAll(".mock-bar [data-scene]")];
let scene = pick("scene", buttons.map((b) => b.dataset.scene), "idle");

document.querySelectorAll("[data-value]").forEach((e) => {
  e.textContent = data[e.dataset.value];
});
document.querySelectorAll("[data-value-title]").forEach((e) => {
  e.title = e.textContent.trim();
});

// 選択欄と、開いた一覧
const options = [`設定に従う（${data.active}）`, ...data.presets];
const selected = data.presets.includes(data.preset) ? data.preset : options[0];
document.querySelectorAll("[data-preset-select]").forEach((select) => {
  select.replaceChildren(...options.map((name) => new Option(name, name, false, name === selected)));
  select.title = selected;
});
const listbox = document.querySelector("[data-preset-list]");
listbox?.replaceChildren(
  ...options.map((name) => {
    const row = document.querySelector("#option-template").content.firstElementChild.cloneNode(true);
    row.querySelector(".option-label").textContent = name;
    row.setAttribute("aria-selected", String(name === selected));
    row.toggleAttribute("data-combobox-selected", name === selected);
    if (document.documentElement.dataset.presetOverflow === "truncate") row.title = name;
    return row;
  }),
);

/** 結果の 1 件。2 件目は 5 行ちょうど、3 件目は失敗にする */
const resultRow = (index) => {
  const failed = index === 2;
  const row = document.querySelector(failed ? "#failed-template" : "#result-template").content.firstElementChild.cloneNode(true);
  const source = index === 1 && dataName === "normal" ? "画面録音・2:14" : data.file;
  const src = row.querySelector("[data-src]");
  src.textContent = source;
  src.title = source;
  if (failed) {
    row.querySelector("[data-error]").textContent = data.error;
    return row;
  }
  const text = row.querySelector("[data-text]");
  text.textContent = index === 1 ? LINES.slice(0, 5).join("\n") : data.text;
  text.id = `text-${String(index)}`;
  row.querySelector(".copy-error").dataset.first = String(index === 0);
  row.querySelector("[data-delete]").addEventListener("click", () => {
    scene = "delete";
    apply();
  });
  const toggle = row.querySelector("[data-toggle]");
  toggle.setAttribute("aria-controls", text.id);
  toggle.addEventListener("click", () => {
    const open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", String(open));
    toggle.querySelector("[data-toggle-label]").textContent = open ? "折りたたむ" : "続きを読む";
    text.dataset.collapsed = String(!open);
  });
  return row;
};
const results = document.querySelector("[data-results]");
if (results !== null) {
  results.replaceChildren(...Array.from({ length: data.results }, (_, i) => resultRow(i)));
  document.querySelector("[data-results-empty]").hidden = data.results > 0;
  document.querySelector("[data-results-count]").textContent = `${data.results > 0 ? `${String(data.results)} 件・` : ""}最大 10 件・保存 7 日`;
}

const dialog = document.querySelector("#delete-dialog");

const apply = () => {
  if (scene === "delete" && !dialog.open) dialog.showModal();
  if (scene !== "delete" && dialog.open) dialog.close();
  document.querySelectorAll("[data-scene-panel]").forEach((panel) => {
    panel.hidden = !panel.dataset.scenePanel.split(" ").includes(scene);
  });
  document.querySelectorAll(".copy-error").forEach((e) => {
    e.hidden = !(scene === "copy-failed" && e.dataset.first === "true");
  });
  buttons.forEach((b) => {
    b.setAttribute("aria-pressed", String(b.dataset.scene === scene));
  });
  document.querySelectorAll(".mock-bar [data-data], .mock-bar [data-keep]").forEach((a) => {
    const url = new URL(a.href);
    url.searchParams.set("scene", scene);
    url.searchParams.set("data", a.dataset.data ?? dataName);
    a.href = url.href;
    if (a.dataset.data === dataName) a.setAttribute("aria-current", "page");
  });
  const url = new URL(location.href);
  url.searchParams.set("scene", scene);
  history.replaceState(null, "", url);
  // 5 行を超える結果にのみ「続きを読む」を出す
  document.querySelectorAll(".result__text").forEach((text) => {
    const row = text.closest(".result");
    if (text.dataset.collapsed === "true") row.querySelector("[data-toggle]").hidden = text.scrollHeight <= text.clientHeight + 1;
  });
};
buttons.forEach((b) => {
  b.addEventListener("click", () => {
    scene = b.dataset.scene;
    apply();
  });
});
dialog.querySelectorAll("button").forEach((b) => {
  b.addEventListener("click", () => {
    dialog.close();
  });
});
// Esc・外側の押下でも、閉じたら既定の場面へ戻す
dialog.addEventListener("close", () => {
  if (scene !== "delete") return;
  scene = "idle";
  apply();
});
apply();
