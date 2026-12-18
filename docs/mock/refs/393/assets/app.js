// 外部の端末の文字起こしの画面のモックの動き（場面とデータの量の切り替え・結果の一覧を行ごとの発話の始まりの時刻つきで描く・折りたたみ・コピーした直後の表示）

const COPIED_MS = 2000;
const RESULTS_MAX = 10;
const DATA_NAMES = ["normal", "long", "many", "over", "empty"];
// 未確定の論点の案の切り替え（モック専用）: 時刻が無い結果の表示（?none=a|b）・時刻の表記（?format=a|b）・文字が空の行の表示（?blank=a|b）
const NONE_NAMES = ["a", "b"];
const FORMAT_NAMES = ["a", "b"];
const BLANK_NAMES = ["a", "b"];
const HOUR_SEC = 3600;
// 長い場面の時刻の始まり: 100 MB 未満の MP3 の最長に近い、7 時間の手前
const LONG_START_SEC = 25131.4;
const LINE_STEP_SEC = 7.13;

const LONG_NAME = "2026-10-22_定例ミーティング_議事メモ用の録音_最終版_確認済み_共有用_外の端末から送信_第二部.mp3";
const URL_TEXT = "https://voice-paste.example.com/web/transcriptions/3f9c2a7e5b1d4c8a9e0f6b2d7c1a5e8f3f9c2a7e5b1d4c8a";
const LONG_WORD = "SupercalifragilisticexpialidociousTranscriptionWorkerIdentifier";

const SHORT_TEXT = "ホットキーの録音中でもブラウザから送れるかを確認する。";
const MIDDLE_TEXT = "定例の議題は三つです。一つ目はリリースの日程、二つ目は外の端末からの文字起こし、三つ目は用語集の見直しです。";
const MEETING_LINES = [
  [0.52, "来週の打ち合わせは火曜日の午後に移します。資料は月曜日までに共有フォルダへ配置してください。"],
  [6.84, "voice-paste の API は今のままで、外の端末からはゲートウェイを通して使用します。"],
  [13.1, "録音の上限は 30 分のままにし、長い会議は区切って送信します。"],
  // 用語集の補正で文字が空になった行: 時刻だけを持つ
  [16.2, ""],
  [19.42, "用語集のプリセットは会議用を既定にして、固有名詞の補正を確認します。"],
  [25.03, "次回までに、スマホの幅で結果をコピーしやすいかを確認しておきます。"],
  [31.77, "以上です。質問があればチャットに記載してください。"],
];
const DIARIZED_LINES = [
  [0.31, "話者A: ホットキーの録音中でもブラウザから送れますか。"],
  [4.12, "話者B: 送れます。録音中の表示は PC の側に出ます。"],
  [9.86, "話者A: 分かりました。結果はこの画面でコピーします。"],
];
// 1 時間を超える音声ファイル: 結果の中に 1 時間以上の時刻があれば、全ての行を h:mm:ss にそろえる
const HOUR_LINES = [
  [3541.2, "後半は質疑応答です。最初の質問は録音の上限についてです。"],
  [3602.9, "ファイルの送信は 100 MB 未満なら、録音の長さによらず受け付けます。"],
  [3725.4, "次の質問は用語集のプリセットの切り替えについてです。"],
];

/** 長い・上限を超える場面の行: 切れ目の無い URL・長い英単語・桁の多い数・負の数を入れ、行を重ねる */
const longLines = (repeat, startSec) => {
  const paragraph = [
    ...MEETING_LINES.map(([, text]) => text),
    `議事録は ${URL_TEXT} に保存しました。`,
    `識別子 ${LONG_WORD} の件は、差分が -12,345,678 件から 98,765,432,100 件に増えた原因を調べます。`,
  ];
  return Array.from({ length: repeat }, () => paragraph).flat().map((text, i) => [startSec + i * LINE_STEP_SEC, text]);
};

/** データの量ごとの結果の一覧（最新の件が先頭）。lines を持つ件は行ごとに描き、持たない件（行を記録する前に残した件）は text を描く */
const DATA = {
  normal: [
    { time: "10/23 14:05", src: "画面録音・2:14", lines: MEETING_LINES },
    { time: "10/23 13:52", src: "画面録音・0:41", lines: DIARIZED_LINES },
    { time: "10/23 11:20", src: "定例_後半.m4a", lines: HOUR_LINES },
    // OpenAI のエンジンで話者分離・改行を指定しない依頼: 全ての行の時刻が null
    { time: "10/22 18:30", src: "2026-10-22_定例ミーティング_議事メモ用の録音_最終版.mp3", lines: [[null, MIDDLE_TEXT]] },
    // 行を記録する前に端末へ残した件
    { time: "10/22 09:10", src: "画面録音・0:12", text: SHORT_TEXT },
  ],
  long: [
    { time: "10/23 14:05", src: LONG_NAME, lines: longLines(3, LONG_START_SEC) },
    { time: "10/23 13:52", src: LONG_NAME, lines: [[0.4, SHORT_TEXT]] },
  ],
  many: Array.from({ length: RESULTS_MAX }, (_, i) => ({
    time: `10/${String(23 - Math.floor(i / 3)).padStart(2, "0")} ${String(14 - i).padStart(2, "0")}:05`,
    src: i % 2 === 0 ? "画面録音・2:14" : "interview-part2.m4a",
    lines: i % 3 === 0 ? MEETING_LINES : i % 3 === 1 ? DIARIZED_LINES : [[null, MIDDLE_TEXT]],
  })),
  // 上限の 10 件を超えた分は保存日時の最も前の件から削除するため、一覧は 10 件のまま。先頭の件は 30 分の録音に近い行の数
  over: Array.from({ length: RESULTS_MAX }, (_, i) => ({
    time: `10/${String(23 - Math.floor(i / 3)).padStart(2, "0")} ${String(14 - i).padStart(2, "0")}:05`,
    src: LONG_NAME,
    lines: i === 0 ? longLines(24, MEETING_LINES[0][0]) : longLines(2, MEETING_LINES[0][0]),
  })),
  empty: [],
};

/** データの量ごとの録音中の経過時間（長い・上限を超える場面は上限の直前） */
const TIMER = {
  normal: { elapsed: "02:14", label: "経過時間 2 分 14 秒", value: 134, left: "27:46", low: false },
  long: { elapsed: "29:12", label: "経過時間 29 分 12 秒", value: 1752, left: "0:48", low: true },
  many: { elapsed: "02:14", label: "経過時間 2 分 14 秒", value: 134, left: "27:46", low: false },
  over: { elapsed: "29:59", label: "経過時間 29 分 59 秒", value: 1799, left: "0:01", low: true },
  empty: { elapsed: "00:03", label: "経過時間 0 分 3 秒", value: 3, left: "29:57", low: false },
};

const params = new URLSearchParams(location.search);
const dataName = DATA_NAMES.includes(params.get("data")) ? params.get("data") : "normal";
const noneName = NONE_NAMES.includes(params.get("none")) ? params.get("none") : "a";
const formatName = FORMAT_NAMES.includes(params.get("format")) ? params.get("format") : "a";
const blankName = BLANK_NAMES.includes(params.get("blank")) ? params.get("blank") : "a";

const pad2 = (n) => String(n).padStart(2, "0");

/** 秒を時・分・秒に分ける（秒未満は切り捨てる） */
const split = (sec) => {
  const whole = Math.floor(sec);
  return { whole, h: Math.floor(whole / HOUR_SEC), m: Math.floor((whole % HOUR_SEC) / 60), s: whole % 60 };
};

/** 時刻の表記。案 A は m:ss（結果に 1 時間以上の行があれば h:mm:ss）、案 B は mm:ss.s（1 時間以上は h:mm:ss.s） */
const formatTime = (sec, withHours) => {
  const { whole, h, m, s } = split(sec);
  if (formatName === "b") {
    const tenth = Math.floor((sec - whole) * 10);
    return withHours ? `${h}:${pad2(m)}:${pad2(s)}.${tenth}` : `${pad2(m)}:${pad2(s)}.${tenth}`;
  }
  return withHours ? `${h}:${pad2(m)}:${pad2(s)}` : `${m}:${pad2(s)}`;
};

/** 読み上げの名前（「1 分 6 秒から」） */
const spokenTime = (sec) => {
  const { h, m, s } = split(sec);
  return `${h > 0 ? `${h} 時間 ` : ""}${m} 分 ${s} 秒から`;
};

/** 1 件の本文: 時刻を持つ行があれば行ごとの一覧、無ければ（案 A）起こした文字を描く */
const renderBody = (body, row) => {
  const lines = row.lines ?? null;
  const hasTime = lines !== null && lines.some(([sec]) => sec !== null);
  if (lines === null || (!hasTime && noneName === "a")) {
    const p = document.createElement("p");
    p.className = "result__text";
    p.textContent = lines === null ? row.text : lines.map(([, text]) => text).join("\n");
    body.append(p);
    return;
  }
  const withHours = lines.some(([sec]) => sec !== null && sec >= HOUR_SEC);
  const list = document.createElement("ol");
  list.className = "result__lines";
  // 文字が空の行は、案 A では行ごと出さず、案 B では時刻だけの行を出す
  const shown = blankName === "a" ? lines.filter(([, text]) => text !== "") : lines;
  shown.forEach(([sec, text]) => {
    const li = document.createElement("li");
    li.className = "result__line";
    const time = document.createElement(sec === null ? "span" : "time");
    if (sec === null) {
      time.className = "result__line-time result__line-time--none";
      time.textContent = "—";
      time.setAttribute("aria-hidden", "true");
    } else {
      time.className = "result__line-time";
      time.textContent = formatTime(sec, withHours);
      time.dateTime = `PT${sec.toFixed(2)}S`;
      time.setAttribute("aria-label", spokenTime(sec));
    }
    const span = document.createElement("span");
    span.className = "result__line-text";
    span.textContent = text;
    li.append(time, span);
    list.append(li);
  });
  body.append(list);
};

/** 結果の一覧を、テンプレートからデータの量の場面の件数だけ描く */
const renderResults = () => {
  const list = document.querySelector("[data-results]");
  const template = document.querySelector("#result-template");
  const rows = DATA[dataName];
  rows.forEach((row) => {
    const item = template.content.firstElementChild.cloneNode(true);
    item.querySelector("[data-time]").textContent = row.time;
    item.querySelector("[data-src]").textContent = row.src;
    item.querySelector("[data-src]").title = row.src;
    renderBody(item.querySelector("[data-text]"), row);
    list.append(item);
  });
  list.hidden = rows.length === 0;
  document.querySelector("[data-results-empty]").hidden = rows.length !== 0;
  document.querySelector("[data-results-count]").textContent = rows.length === 0
    ? `最大 ${RESULTS_MAX} 件・保存 7 日`
    : `${rows.length} 件・最大 ${RESULTS_MAX} 件・保存 7 日`;
};

/** 5 行分の高さを超える本文だけを折りたたみ、続きを読む・折りたたむのボタンを出す */
const setupCollapse = () => {
  document.querySelectorAll("[data-results] .result").forEach((item, i) => {
    const body = item.querySelector("[data-text]");
    const toggle = item.querySelector("[data-toggle]");
    const label = toggle.querySelector("[data-toggle-label]");
    body.id = `result-text-${i}`;
    toggle.setAttribute("aria-controls", body.id);
    body.dataset.collapsed = "true";
    // 折りたたんで高さが変わらない件はボタンを出さず、全文のまま出す
    if (body.scrollHeight <= body.clientHeight) {
      body.dataset.collapsed = "false";
      toggle.hidden = true;
      return;
    }
    toggle.hidden = false;
    toggle.addEventListener("click", () => {
      const expanded = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!expanded));
      body.dataset.collapsed = String(expanded);
      label.textContent = expanded ? "続きを読む" : "折りたたむ";
    });
  });
};

/** コピーのボタンを押したら、少しの間アイコンだけをチェックに替える（文言は「コピー」のまま。読み上げには「コピーしました」を伝える） */
const setupCopy = () => {
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    const status = btn.querySelector("[data-copy-status]");
    btn.addEventListener("click", () => {
      btn.dataset.copied = "true";
      status.textContent = "コピーしました";
      setTimeout(() => {
        btn.dataset.copied = "false";
        status.textContent = "";
      }, COPIED_MS);
    });
  });
};

/** 録音中・一時停止中の経過時間と残り時間を、データの量の場面の値にする */
const renderTimer = () => {
  const timer = TIMER[dataName];
  document.querySelectorAll("[data-elapsed]").forEach((el) => {
    el.textContent = timer.elapsed;
    el.setAttribute("aria-label", timer.label);
  });
  document.querySelectorAll("[data-progress]").forEach((el) => { el.value = timer.value; });
  document.querySelectorAll("[data-left]").forEach((el) => {
    el.textContent = timer.left;
    el.closest("[data-left-row]").classList.toggle("recorder__left--low", timer.low);
  });
  document.querySelectorAll("[data-left-note]").forEach((el) => { el.hidden = !timer.low; });
};

/** 場面（?scene=）・データの量（?data=）・案（?none=・?format=・?blank=）を、モック専用の操作列のボタン・リンクと URL にそろえる */
const setupScenes = () => {
  const buttons = [...document.querySelectorAll(".mock-bar [data-scene]")];
  const panels = document.querySelectorAll("[data-scene-panel]");
  const links = document.querySelectorAll(".mock-bar [data-data], .mock-bar [data-none], .mock-bar [data-format], .mock-bar [data-blank]");
  const show = (name) => {
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.scene === name)));
    panels.forEach((p) => { p.hidden = !p.dataset.scenePanel.split(" ").includes(name); });
    links.forEach((a) => {
      const data = a.dataset.data ?? dataName;
      const none = a.dataset.none ?? noneName;
      const format = a.dataset.format ?? formatName;
      const blank = a.dataset.blank ?? blankName;
      a.href = `?scene=${name}&data=${data}&none=${none}&format=${format}&blank=${blank}`;
      if (data === dataName && none === noneName && format === formatName && blank === blankName) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    const url = new URL(location.href);
    url.searchParams.set("scene", name);
    url.searchParams.set("data", dataName);
    url.searchParams.set("none", noneName);
    url.searchParams.set("format", formatName);
    url.searchParams.set("blank", blankName);
    history.replaceState(null, "", url);
  };
  buttons.forEach((b) => b.addEventListener("click", () => show(b.dataset.scene)));
  // 画面の中の一時停止・再開のボタンでも場面を切り替える
  document.querySelectorAll("[data-go-scene]").forEach((b) => b.addEventListener("click", () => show(b.dataset.goScene)));
  const asked = params.get("scene");
  const first = buttons.find((b) => b.dataset.scene === asked) ?? buttons[0];
  show(first.dataset.scene);
};

renderResults();
renderTimer();
setupScenes();
setupCollapse();
setupCopy();
