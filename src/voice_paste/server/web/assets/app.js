"use strict";
// 外の端末のブラウザで開く文字起こしの画面。
// 録音（MediaRecorder）かファイルを PC の常駐アプリへ送信し、結果を取りに行って端末に残す。
// 端末に残すのは、画面で録った直近 1 件の音声（IndexedDB）と、結果の一覧（localStorage）。
// ===== 定数 =====
/** 本文の上限（バイト。これ以上は送信しない）。常駐アプリの BodyLimitMiddleware と同じ値。 */
const BODY_LIMIT_BYTES = 100_000_000;
/** 画面の録音の上限時間（秒）。 */
const RECORDING_LIMIT_SEC = 1800;
/** MediaRecorder に渡すビットレート（bps）。 */
const AUDIO_BITS_PER_SECOND = 32000;
/** 残り時間をこの秒数より少なくなったら注意の色にする。 */
const LOW_REMAINING_SEC = 60;
/** MediaRecorder の形式の候補。先に isTypeSupported が真になったものを使う。 */
const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'];
/** 結果を取りに行く間隔（ミリ秒）。 */
const POLL_INTERVAL_MS = 2000;
/** 端末に残す期間（ミリ秒。保存日時から 7 日）。 */
const RETENTION_MS = 7 * 24 * 60 * 60 * 1000;
/** 結果を端末に残す件数。 */
const MAX_RESULTS = 10;
/** コピーした直後の表示を保つ時間（ミリ秒）。 */
const COPIED_MS = 2000;
/** コピーできたことを読み上げに伝える文。 */
const COPIED_TEXT = 'コピーしました';
/** クリップボードへ書き込めなかったときに頭の行の下に出す文。 */
const COPY_FAILED_TEXT = 'コピーできませんでした。ブラウザがクリップボードへの書き込みを許可していません。';
/** 音声と結果を送信する・取りに行く API の相対パス（画面は /web/ で開く）。 */
const API_PATH = 'transcriptions';
/** 用語集のプリセットの一覧を取りに行く API の相対パス（画面は /web/ で開く）。 */
const PRESETS_PATH = 'glossary-presets';
/** 選んだ用語集のプリセットの名前を残す localStorage のキー。 */
const PRESET_STORAGE_KEY = 'voice-paste.glossary_preset';
/** 文字起こしのエンジンの情報を取りに行く API の相対パス（画面は /web/ で開く）。 */
const ENGINE_PATH = 'engine';
/** 「話者分離」の選択を残す localStorage のキー（ER図『ブラウザの端末のデータ』）。値はオンが `1`、オフが `0`。 */
const DIARIZE_STORAGE_KEY = 'voice-paste.diarize';
/** 「改行」の選択を残す localStorage のキー（ER図『ブラウザの端末のデータ』）。値はオンが `1`、オフが `0`。 */
const LINE_BREAKS_STORAGE_KEY = 'voice-paste.line_breaks';
/** 話者分離・改行のオンを残す値（キーが無い・ほかの値はオフとして扱う）。 */
const OPTION_ON = '1';
/** 話者分離・改行のオフを残す値。 */
const OPTION_OFF = '0';
/** 話者分離・改行を送信するときの multipart の値。 */
const OPTION_FORM_TRUE = 'true';
/** エンジンが対応していない話者分離・改行の、画面に出す名前（422 の detail の名前から引く）。 */
const OPTION_LABELS = {
    diarize: '話者分離',
    line_breaks: '改行',
};
/** 「録音中は画面を暗くしない」の選択を残す localStorage のキー（ER図『ブラウザの端末のデータ』）。値はオンが `1`、オフが `0`。 */
const KEEP_SCREEN_STORAGE_KEY = 'voice-paste.keep_screen_on';
/** 「録音中は画面を暗くしない」のオフを残す値（キーが無い・ほかの値はオンとして扱う）。 */
const KEEP_SCREEN_OFF = '0';
/** 「録音中は画面を暗くしない」のオンを残す値。 */
const KEEP_SCREEN_ON = '1';
/** 選択欄の「設定に従う」の値。常駐アプリでは指定なしとして扱う。 */
const FOLLOW_SETTINGS = '';
/** IndexedDB の名前・ストア・固定のキー。 */
const DB_NAME = 'voice-paste';
const DB_STORE = 'kept_audio';
const DB_KEY = 'latest';
/** 結果の一覧を残す localStorage のキー。 */
const RESULTS_STORAGE_KEY = 'voice-paste.results';
/** 画面で録った音声の元の名前。 */
const RECORDED_SOURCE = '画面録音';
/** 日時の表示に使う時間帯。 */
const TIME_ZONE = 'Asia/Tokyo';
/** 送信できていない・文字にできていない端末内の音声の状態の表示文言。 */
const KEPT_ERROR_LABELS = {
    send_failed: '送信失敗',
    preset_not_found: '未送信',
    option_unsupported: '未送信',
    not_transcribed: '文字起こし前',
};
// ===== 状態 =====
const state = {
    recording: null,
    kept: null,
    keptPercent: 0,
    keptPresetLabel: '',
    presets: null,
    presetFetchFailed: false,
    selectedPreset: FOLLOW_SETTINGS,
    presetNotFound: null,
    engine: null,
    engineFetchFailed: false,
    diarize: false,
    lineBreaks: false,
    keptOptions: { diarize: false, lineBreaks: false },
    fileSending: null,
    sendError: null,
    limitNotice: false,
    keepScreenOn: true,
    wakeLock: null,
    results: [],
    pendingDelete: null,
    expandedResults: new Set(),
};
let pollTimer = null;
// ===== 要素 =====
/** 値があることを確かめる。無ければ画面の組み立ての誤りなので例外にする。 */
function present(value, name) {
    if (value === null || value === undefined)
        throw new Error(`画面に必要なものがありません: ${name}`);
    return value;
}
/** data-element の項目 ID で要素を引く。 */
const $ = (id) => present(document.querySelector(`[data-element="${id}"]`), id);
/** id 属性で要素を引く。 */
const byId = (id) => present(document.getElementById(id), id);
// ===== 整形 =====
const dateTimeFormat = new Intl.DateTimeFormat('ja-JP', {
    timeZone: TIME_ZONE,
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
});
const numberFormat = new Intl.NumberFormat('ja-JP', { maximumFractionDigits: 1 });
/** ISO 8601 の日時を `MM/DD HH:mm` にする。 */
function formatDateTime(iso) {
    return dateTimeFormat.format(new Date(iso));
}
/** 秒数を `m:ss` にする。 */
function formatDuration(totalSec) {
    const sec = Math.max(0, Math.floor(totalSec));
    return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`;
}
/** 秒数を `mm:ss` にする。 */
function formatClock(totalSec) {
    const sec = Math.max(0, Math.floor(totalSec));
    return `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(sec % 60).padStart(2, '0')}`;
}
/** バイト数を `540 KB`・`7.2 MB` の形式にする（1 MB = 1,000,000 バイト）。 */
function formatBytes(bytes) {
    if (bytes < 1_000_000) {
        return `${numberFormat.format(Math.round(bytes / 1000))} KB`;
    }
    return `${numberFormat.format(bytes / 1_000_000)} MB`;
}
/** MediaRecorder の形式から、形式の名前と拡張子（webm・mp4・ogg）を返す。 */
function formatName(mimeType) {
    if (mimeType.includes('webm'))
        return 'webm';
    if (mimeType.includes('mp4'))
        return 'mp4';
    if (mimeType.includes('ogg'))
        return 'ogg';
    return 'webm';
}
/** ダウンロードのファイル名 `voice-paste_YYYYMMDD-HHmmss.{拡張子}` を作る。 */
function downloadName(kept) {
    const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {
        timeZone: TIME_ZONE,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hourCycle: 'h23',
    })
        .formatToParts(new Date(kept.recorded_at))
        .map((part) => [part.type, part.value]));
    const stamp = `${parts.year}${parts.month}${parts.day}-${parts.hour}${parts.minute}${parts.second}`;
    return `voice-paste_${stamp}.${formatName(kept.mime_type)}`;
}
// ===== 端末への保存 =====
/** IndexedDB を開く。 */
function openDb() {
    return new Promise((resolve, reject) => {
        const request = indexedDB.open(DB_NAME, 1);
        request.onupgradeneeded = () => request.result.createObjectStore(DB_STORE);
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error ?? new Error('IndexedDB を開けません'));
    });
}
/** 端末内の音声のストアに対する 1 回の操作を実行して、その結果を返す。 */
async function withStore(mode, operation) {
    const db = await openDb();
    try {
        return await new Promise((resolve, reject) => {
            const transaction = db.transaction(DB_STORE, mode);
            const request = operation(transaction.objectStore(DB_STORE));
            transaction.oncomplete = () => resolve(request.result);
            transaction.onerror = () => reject(transaction.error ?? new Error('IndexedDB の操作に失敗しました'));
        });
    }
    finally {
        db.close();
    }
}
/** 端末内の音声を読む。無ければ undefined を返す。 */
const loadKept = () => withStore('readonly', (store) => store.get(DB_KEY));
/** 端末内の音声を置き換えて残す。 */
const saveKept = (kept) => withStore('readwrite', (store) => store.put(kept, DB_KEY));
/** 端末内の音声を削除する。 */
const deleteKept = () => withStore('readwrite', (store) => store.delete(DB_KEY));
/** localStorage の結果の一覧を読む。読めなければ空にする。 */
function loadStoredResults() {
    try {
        const stored = JSON.parse(localStorage.getItem(RESULTS_STORAGE_KEY) ?? '[]');
        return Array.isArray(stored) ? stored : [];
    }
    catch {
        return [];
    }
}
/** 終わっていない件と届いた件だけを localStorage に残す（失敗・結果消失の件は画面を開いている間だけ出す）。 */
function saveResults() {
    const persisted = state.results
        .filter((entry) => entry.state === 'queued' || entry.state === 'running' || entry.state === 'done')
        .map((entry) => ({
        job_id: entry.jobId,
        state: entry.state,
        source: entry.source,
        duration_sec: entry.durationSec,
        sent_at: entry.sentAt,
        text: entry.text,
    }));
    localStorage.setItem(RESULTS_STORAGE_KEY, JSON.stringify(persisted));
}
/** 保存日時から期限を過ぎているか。 */
function isExpired(iso) {
    return Date.now() - new Date(iso).getTime() > RETENTION_MS;
}
// ===== 用語集のプリセット =====
/** 端末に覚えた用語集のプリセットの名前を読む。無ければ「設定に従う」にする。 */
function loadStoredPreset() {
    return localStorage.getItem(PRESET_STORAGE_KEY) ?? FOLLOW_SETTINGS;
}
/** 選んだ用語集のプリセットの名前を端末に覚える。 */
function saveStoredPreset(name) {
    localStorage.setItem(PRESET_STORAGE_KEY, name);
}
/** 用語集のプリセットの一覧を取りに行く。取得できなければ null を返す。 */
async function fetchPresets() {
    try {
        const response = await fetch(PRESETS_PATH);
        if (!response.ok)
            return null;
        return (await response.json());
    }
    catch {
        return null;
    }
}
/**
 * 取りに行った一覧を取り込み、選択が一覧に無ければ「設定に従う」へ戻す。
 * 取得できなかったときは、端末に覚えた名前は残して画面の選択だけを「設定に従う」にする。
 */
function applyPresets(presets) {
    state.presets = presets;
    state.presetFetchFailed = presets === null;
    if (presets === null) {
        state.selectedPreset = FOLLOW_SETTINGS;
        return;
    }
    if (state.selectedPreset !== FOLLOW_SETTINGS && !presets.presets.includes(state.selectedPreset)) {
        state.selectedPreset = FOLLOW_SETTINGS;
        saveStoredPreset(FOLLOW_SETTINGS);
    }
}
/** 選択欄の表示文言。「設定に従う」には設定で選んでいるプリセットの名前を添える。 */
function presetLabel(name) {
    if (name !== FOLLOW_SETTINGS)
        return name;
    return state.presets === null ? '設定に従う' : `設定に従う（${state.presets.active}）`;
}
/** 今の選択を、送信に付ける値と表示文言にして返す。 */
function currentPreset() {
    return { value: state.selectedPreset, label: presetLabel(state.selectedPreset) };
}
/** 一覧に無いプリセットで送信が断られたか（「設定に従う」は指定なしなので断られない）。 */
function isPresetNotFound(status, preset) {
    return status === 400 && preset.value !== FOLLOW_SETTINGS;
}
/** 一覧に無いプリセットで断られたとき、選択を「設定に従う」へ戻して一覧を取り直し、エラーを出す。 */
async function handlePresetNotFound(notFound) {
    state.selectedPreset = FOLLOW_SETTINGS;
    saveStoredPreset(FOLLOW_SETTINGS);
    applyPresets(await fetchPresets());
    state.presetNotFound = notFound;
    renderPresetOptions();
}
/** 一覧に無いプリセットのエラーの本文を作る。 */
function presetNotFoundBody(notFound) {
    const deleted = `「${notFound.name}」は PC の設定から削除済みのため、`;
    const reset = '一覧を再取得し、「設定に従う」に戻しました。プリセットを確認して、';
    if (notFound.fileName === null) {
        return `${deleted}録った音声は未送信です。${reset}再送信してください。`;
    }
    return `${deleted}${notFound.fileName} は未送信です。${reset}ファイルをもう一度選択してください。`;
}
// ===== 話者分離と改行 =====
/** 端末に覚えた話者分離・改行の選択を読む。キーが無い・ほかの値はオフにする。 */
function loadStoredOption(key) {
    return localStorage.getItem(key) === OPTION_ON;
}
/** 話者分離・改行の選択を端末に覚える。 */
function saveStoredOption(key, on) {
    localStorage.setItem(key, on ? OPTION_ON : OPTION_OFF);
}
/** 文字起こしのエンジンの情報を取りに行く。取得できなければ null を返す。 */
async function fetchEngine() {
    try {
        const response = await fetch(ENGINE_PATH);
        if (!response.ok)
            return null;
        return (await response.json());
    }
    catch {
        return null;
    }
}
/** 取りに行ったエンジンの情報を取り込む。覚えた選択は変えない。 */
function applyEngine(engine) {
    state.engine = engine;
    state.engineFetchFailed = engine === null;
}
/** 「話者分離」のチェックを出すか（取得したエンジンが対応しているときだけ）。 */
function isDiarizeShown() {
    return state.engine?.supports_diarize === true;
}
/** 「改行」のチェックを出すか（取得したエンジンが対応しているときだけ）。 */
function isLineBreaksShown() {
    return state.engine?.supports_line_breaks === true;
}
/** 今の選択を、送信に付ける値にして返す。出していないチェックはオフにする。 */
function currentOptions() {
    return {
        diarize: isDiarizeShown() && state.diarize,
        lineBreaks: isLineBreaksShown() && state.lineBreaks,
    };
}
/** 送信中の音声の情報の末尾に添える、オンにして送信した話者分離・改行。 */
function optionsSuffix(options) {
    return `${options.diarize ? '・話者分離' : ''}${options.lineBreaks ? '・改行' : ''}`;
}
/**
 * 422 の本文の detail から、エンジンが対応していない話者分離・改行を引く。
 * detail から引けなければ、送信したオプションを対応していないものとして扱う。
 */
function unsupportedOptions(text, sent) {
    let detail = '';
    try {
        const parsed = JSON.parse(text);
        if (typeof parsed === 'object' && parsed !== null && 'detail' in parsed) {
            detail = String(parsed.detail);
        }
    }
    catch {
        detail = '';
    }
    const named = Object.keys(OPTION_LABELS).filter((name) => detail.includes(name));
    if (named.length > 0)
        return named;
    return [
        ...(sent.diarize ? ['diarize'] : []),
        ...(sent.lineBreaks ? ['line_breaks'] : []),
    ];
}
/** エンジンが対応していない話者分離・改行で断られたときのエラーを作る。 */
function optionUnsupportedError(options, fileName) {
    const names = options.map((name) => OPTION_LABELS[name]).join('と');
    const head = `今のエンジンは${names}に対応していないため、`;
    const body = fileName === null
        ? `${head}録った音声は未送信です。指定を確認して、再送信してください。`
        : `${head}${fileName} は未送信です。指定を確認して、ファイルをもう一度選択してください。`;
    return { title: '非対応のオプション', body };
}
/** エンジンが対応していない話者分離・改行で断られたとき、エンジンの情報を取り直してエラーを出す。 */
async function handleOptionUnsupported(params) {
    const { text, sent, fileName } = params;
    applyEngine(await fetchEngine());
    state.sendError = optionUnsupportedError(unsupportedOptions(text, sent), fileName);
}
// ===== 送信 =====
/**
 * 音声を multipart の audio と glossary_preset と、オンにした diarize・line_breaks で送信し、
 * ステータスと本文を返す。届かなければ status を 0 にする。
 */
function upload(params) {
    const { blob, filename, glossaryPreset, options, onProgress } = params;
    return new Promise((resolve) => {
        const request = new XMLHttpRequest();
        request.open('POST', API_PATH);
        request.upload.onprogress = (event) => {
            if (event.lengthComputable)
                onProgress(Math.round((event.loaded / event.total) * 100));
        };
        request.onload = () => {
            resolve({
                status: request.status,
                body: parseCreatedJob(request.responseText),
                text: request.responseText,
            });
        };
        request.onerror = () => resolve({ status: 0, body: null, text: '' });
        request.onabort = () => resolve({ status: 0, body: null, text: '' });
        const form = new FormData();
        form.append('audio', blob, filename);
        form.append('glossary_preset', glossaryPreset);
        // オフのオプションは項目を付けない（常駐アプリでは指定なしとして扱う）
        if (options.diarize)
            form.append('diarize', OPTION_FORM_TRUE);
        if (options.lineBreaks)
            form.append('line_breaks', OPTION_FORM_TRUE);
        request.send(form);
    });
}
/** 202 の本文を読む。JSON でなければ null を返す。 */
function parseCreatedJob(text) {
    try {
        return JSON.parse(text);
    }
    catch {
        return null;
    }
}
/** 送信の失敗のステータスから、画面に出すエラーの見出しと本文を作る。 */
function errorForStatus(status, name, size, isFile) {
    if (status === 415) {
        return {
            title: '非対応形式',
            body: `${name} は未送信。対応形式: WAV・MP3・webm・ogg・mp4`,
        };
    }
    if (status === 413) {
        return {
            title: 'ファイルサイズ超過',
            body: `${name}（${formatBytes(size)}）は未送信。上限: 100 MB 未満。MP3 等に圧縮して再選択`,
        };
    }
    const kept = isFile ? '' : '音声は端末内に保存済み。';
    return {
        title: '送信失敗',
        body: `PC の voice-paste に接続不可。${kept}PC の起動を確認後に再送信`,
    };
}
/** 結果の一覧の先頭に、受け付けられた件を待ちで追加する。10 件を超えたら古い件を削除する。 */
function addResult(added) {
    const { jobId, source, durationSec } = added;
    state.results.unshift({
        jobId,
        state: 'queued',
        source,
        durationSec,
        sentAt: new Date().toISOString(),
        text: null,
        progress: 0,
        reportsProgress: false,
        error: null,
    });
    state.results.length = Math.min(state.results.length, MAX_RESULTS);
    saveResults();
    ensurePolling();
}
/**
 * 端末内の音声を、送信した時点の用語集のプリセットと話者分離・改行の選択で送信する。
 * 成功で結果の一覧に待ちの件を追加し、一覧に無いプリセット・エンジンが対応していないオプションで断られたら未送信、
 * そのほかの失敗は送信失敗にする。
 */
async function sendKept() {
    const kept = present(state.kept, 'kept');
    const preset = currentPreset();
    const options = currentOptions();
    state.keptPercent = 0;
    state.keptPresetLabel = preset.label;
    state.keptOptions = options;
    state.presetNotFound = null;
    render();
    const { status, body, text } = await upload({
        blob: kept.blob,
        filename: `recording.${formatName(kept.mime_type)}`,
        glossaryPreset: preset.value,
        options,
        onProgress: (percent) => {
            state.keptPercent = percent;
            renderKept();
        },
    });
    state.limitNotice = false;
    if (status === 202 && body?.job_id) {
        kept.state = 'sent';
        kept.job_id = body.job_id;
        state.sendError = null;
        addResult({ jobId: body.job_id, source: RECORDED_SOURCE, durationSec: kept.duration_sec });
    }
    else if (isPresetNotFound(status, preset)) {
        kept.state = 'preset_not_found';
        state.sendError = null;
        await handlePresetNotFound({ name: preset.value, fileName: null });
    }
    else if (status === 422) {
        kept.state = 'option_unsupported';
        await handleOptionUnsupported({ text, sent: options, fileName: null });
    }
    else {
        kept.state = 'send_failed';
        state.sendError = errorForStatus(status, RECORDED_SOURCE, kept.size_bytes, false);
    }
    await saveKept(kept);
    render();
}
/** 選んだファイルを確かめずに、送信した時点の用語集のプリセットと話者分離・改行の選択ですぐ送信する。端末内の音声は置き換えない。 */
async function sendFile(file) {
    state.sendError = null;
    state.presetNotFound = null;
    // 本文の上限以上は送信せずに断る
    if (file.size >= BODY_LIMIT_BYTES) {
        state.sendError = errorForStatus(413, file.name, file.size, true);
        render();
        return;
    }
    const preset = currentPreset();
    const options = currentOptions();
    state.fileSending = { name: file.name, size: file.size, percent: 0, presetLabel: preset.label };
    render();
    const { status, body, text } = await upload({
        blob: file,
        filename: file.name,
        glossaryPreset: preset.value,
        options,
        onProgress: (percent) => {
            if (state.fileSending)
                state.fileSending.percent = percent;
            renderFileSending();
        },
    });
    state.fileSending = null;
    if (status === 202 && body?.job_id) {
        addResult({ jobId: body.job_id, source: file.name, durationSec: null });
    }
    else if (isPresetNotFound(status, preset)) {
        await handlePresetNotFound({ name: preset.value, fileName: file.name });
    }
    else if (status === 422) {
        await handleOptionUnsupported({ text, sent: options, fileName: file.name });
    }
    else {
        state.sendError = errorForStatus(status, file.name, file.size, true);
    }
    render();
}
// ===== 録音 =====
/** マイクを開いて録音を始める。開けなければエラーを出す。 */
async function startRecording() {
    state.sendError = null;
    state.presetNotFound = null;
    let stream;
    try {
        stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    }
    catch {
        state.sendError = { title: 'マイク使用不可', body: 'ブラウザのマイクの許可を確認' };
        render();
        return;
    }
    const mimeType = MIME_CANDIDATES.find((candidate) => MediaRecorder.isTypeSupported(candidate));
    const options = { audioBitsPerSecond: AUDIO_BITS_PER_SECOND };
    if (mimeType)
        options.mimeType = mimeType;
    const recorder = new MediaRecorder(stream, options);
    const chunks = [];
    recorder.ondataavailable = (event) => {
        if (event.data.size > 0)
            chunks.push(event.data);
    };
    recorder.onstop = () => {
        stream.getTracks().forEach((track) => track.stop());
        void finishRecording(recorder, chunks);
    };
    const recording = {
        recorder,
        recordedMs: 0,
        segmentStartedAt: Date.now(),
        elapsedSec: 0,
        timer: null,
        discarded: false,
    };
    recording.timer = window.setInterval(tickRecording, 1000);
    state.recording = recording;
    recorder.start();
    render();
    void acquireWakeLock();
}
/** 録った時間の合計（秒）。一時停止していた時間は含まず、上限で頭打ちにする。 */
function recordedSec(recording) {
    const segmentMs = recording.segmentStartedAt === null ? 0 : Date.now() - recording.segmentStartedAt;
    return Math.min(RECORDING_LIMIT_SEC, Math.floor((recording.recordedMs + segmentMs) / 1000));
}
/** 1 秒ごとに録った時間を進め、上限に達したら録音を止めて送信する。一時停止中は進めない。 */
function tickRecording() {
    const recording = state.recording;
    if (!recording || recording.segmentStartedAt === null)
        return;
    recording.elapsedSec = recordedSec(recording);
    if (recording.elapsedSec >= RECORDING_LIMIT_SEC) {
        state.limitNotice = true;
        stopRecording();
        return;
    }
    renderRecording();
}
/** 録音を一時停止する。録った時間はそこまでの分を加えて止める。 */
function pauseRecording() {
    const recording = state.recording;
    if (!recording || recording.recorder.state !== 'recording' || recording.segmentStartedAt === null)
        return;
    recording.recorder.pause();
    recording.recordedMs += Date.now() - recording.segmentStartedAt;
    recording.segmentStartedAt = null;
    recording.elapsedSec = recordedSec(recording);
    render();
}
/** 一時停止した録音を続きから再開する。 */
function resumeRecording() {
    const recording = state.recording;
    if (!recording || recording.recorder.state !== 'paused')
        return;
    recording.recorder.resume();
    recording.segmentStartedAt = Date.now();
    render();
}
/** 録音中なら一時停止し、一時停止中なら再開する。 */
function onPauseClick() {
    if (state.recording?.segmentStartedAt === null) {
        resumeRecording();
    }
    else {
        pauseRecording();
    }
}
/** 録音を止める（一時停止中も止められる）。止まった音声は finishRecording が端末に残して送信する。 */
function stopRecording() {
    const recording = state.recording;
    if (!recording || recording.recorder.state === 'inactive')
        return;
    recording.elapsedSec = recordedSec(recording);
    recording.recorder.stop();
}
/** 録音の破棄の確認を開く。開いている間も録音・一時停止は押す前のまま続く。 */
function openDiscardDialog() {
    const recording = present(state.recording, 'recording');
    byId('discard-body').textContent =
        `録った音声（${formatDuration(recordedSec(recording))}）は送信せず削除（復元不可）。端末内の前の音声は保持`;
    byId('discard-dialog').showModal();
}
/** 破棄の確認で「破棄」を押した。録音を止め、録った音声を送信も保存もせずに捨てる。 */
function confirmDiscard() {
    byId('discard-dialog').close();
    const recording = state.recording;
    if (!recording || recording.recorder.state === 'inactive')
        return;
    recording.discarded = true;
    recording.recorder.stop();
}
/** 止まった録音を端末（IndexedDB）に残して送信する。前の 1 件は置き換わる。破棄した録音は残さず送信もしない。 */
async function finishRecording(recorder, chunks) {
    const recording = present(state.recording, 'recording');
    releaseWakeLock();
    if (recording.timer !== null)
        clearInterval(recording.timer);
    // 上限で止まったときに破棄の確認が開いていれば閉じる
    const discardDialog = byId('discard-dialog');
    if (discardDialog.open)
        discardDialog.close();
    state.recording = null;
    if (recording.discarded) {
        render();
        $('record_button').focus();
        return;
    }
    const blob = new Blob(chunks, { type: recorder.mimeType });
    const kept = {
        blob,
        mime_type: recorder.mimeType,
        recorded_at: new Date().toISOString(),
        duration_sec: recording.elapsedSec,
        size_bytes: blob.size,
        state: 'sending',
        job_id: null,
    };
    state.kept = kept;
    await saveKept(kept);
    await sendKept();
}
// ===== 画面の消灯の抑止 =====
/** ブラウザが Screen Wake Lock に対応しているか。 */
function isWakeLockSupported() {
    return 'wakeLock' in navigator;
}
/** 端末に残した「録音中は画面を暗くしない」の選択を読む。キーが無ければオン、対応しないブラウザではオフ。 */
function loadStoredKeepScreen() {
    if (!isWakeLockSupported())
        return false;
    return localStorage.getItem(KEEP_SCREEN_STORAGE_KEY) !== KEEP_SCREEN_OFF;
}
/** 「録音中は画面を暗くしない」の選択を端末に残す。 */
function saveStoredKeepScreen(on) {
    localStorage.setItem(KEEP_SCREEN_STORAGE_KEY, on ? KEEP_SCREEN_ON : KEEP_SCREEN_OFF);
}
/**
 * オンで録音中・画面が見えていれば Screen Wake Lock を取得する（取得済みなら何もしない）。
 * 取得できなければ（拒否）抑止せずに録音を続け、コンソールに警告を出す。
 */
async function acquireWakeLock() {
    if (!state.keepScreenOn || !isWakeLockSupported())
        return;
    if (state.recording === null || document.visibilityState !== 'visible')
        return;
    if (state.wakeLock !== null && !state.wakeLock.released)
        return;
    let sentinel;
    try {
        sentinel = await navigator.wakeLock.request('screen');
    }
    catch (error) {
        console.warn('画面の消灯を抑止できなかった', error);
        return;
    }
    // 取得を待つ間に録音が終わっていれば、すぐ解放する
    if (state.recording === null) {
        void sentinel.release();
        return;
    }
    state.wakeLock = sentinel;
}
/** 取得している Screen Wake Lock を解放する（取得していなければ何もしない）。 */
function releaseWakeLock() {
    const sentinel = state.wakeLock;
    state.wakeLock = null;
    if (sentinel === null || sentinel.released)
        return;
    sentinel.release().catch((error) => {
        console.warn('画面の消灯の抑止を解除できなかった', error);
    });
}
// ===== 結果の取得 =====
/** 終わっていない件があれば、取りに行く間隔の後に結果を取りに行く。 */
function ensurePolling() {
    if (pollTimer !== null)
        return;
    if (!state.results.some(isPending))
        return;
    pollTimer = window.setTimeout(() => void pollResults(), POLL_INTERVAL_MS);
}
/** 終わっていない件か。 */
function isPending(entry) {
    return entry.state === 'queued' || entry.state === 'running';
}
/** 終わっていない件の結果を取りに行く。届かない・5xx の件は次の間隔で取りに行く。 */
async function pollResults() {
    pollTimer = null;
    for (const entry of state.results.filter(isPending)) {
        await fetchResult(entry);
    }
    saveResults();
    render();
    ensurePolling();
}
/** 1 件の結果を取りに行き、状態を反映する。 */
async function fetchResult(entry) {
    let response;
    try {
        response = await fetch(`${API_PATH}/${encodeURIComponent(entry.jobId)}`);
    }
    catch {
        return;
    }
    if (response.status === 404) {
        entry.state = 'not_found';
        await markNotTranscribed(entry.jobId);
        return;
    }
    if (!response.ok)
        return;
    const job = (await response.json());
    entry.state = job.state;
    entry.progress = Math.round(job.progress * 100);
    entry.reportsProgress = job.reports_progress;
    if (job.state === 'done') {
        entry.text = job.text;
    }
    else if (job.state === 'failed') {
        entry.error = job.error;
        await markNotTranscribed(entry.jobId);
    }
}
/** そのジョブの音声が端末内に残っていれば、文字起こし前にする。 */
async function markNotTranscribed(jobId) {
    if (state.kept === null || state.kept.job_id !== jobId)
        return;
    state.kept.state = 'not_transcribed';
    await saveKept(state.kept);
}
// ===== 描画 =====
/** 画面全体を状態に合わせて描き直す。 */
function render() {
    renderSend();
    renderPreset();
    renderOptions();
    renderKeepScreen();
    renderRecording();
    renderFileSending();
    renderKept();
    renderError();
    renderResults();
}
/** 端末内の音声が、送信できていない・文字にできていない状態か。 */
function keptNeedsResend() {
    return (state.kept !== null &&
        ['send_failed', 'preset_not_found', 'option_unsupported', 'not_transcribed'].includes(state.kept.state));
}
/** 送信中（選んだファイル・端末内の音声）か。 */
function isSending() {
    return state.fileSending !== null || state.kept?.state === 'sending';
}
/** 録る・ファイルを選ぶのボタンと、録音中の表示の出し分けを描く。 */
function renderSend() {
    const recording = state.recording !== null;
    const sending = isSending();
    $('send_actions').hidden = recording;
    byId('send-hint').hidden = recording;
    byId('recorder').hidden = !recording;
    byId('limit-notice').hidden = !state.limitNotice;
    renderPause();
    const recordButton = $('record_button');
    recordButton.disabled = sending;
    recordButton.classList.toggle('btn--primary', !keptNeedsResend());
    const fileInput = $('file_input');
    fileInput.disabled = sending;
    byId('file-label').setAttribute('aria-disabled', String(sending));
}
/** 録音中・一時停止中の状態の表示と、一時停止・再開ボタンの文言とマーカーを描く。 */
function renderPause() {
    const paused = state.recording?.segmentStartedAt === null;
    byId('recorder').classList.toggle('recorder--paused', paused);
    const stateElement = byId('recording-state');
    stateElement.classList.toggle('state--rec', !paused);
    stateElement.classList.toggle('state--paused', paused);
    byId('recording-state-text').textContent = paused ? '一時停止中' : '録音中';
    byId('pause-label').textContent = paused ? '再開' : '一時停止';
    byId('pause-icon').toggleAttribute('hidden', paused);
    byId('resume-icon').toggleAttribute('hidden', !paused);
}
/** 「録音中は画面を暗くしない」のチェックの値・押せるか・対応しないことの補足を描く。 */
function renderKeepScreen() {
    const check = $('keep_screen_check');
    const supported = isWakeLockSupported();
    check.checked = state.keepScreenOn;
    check.disabled = state.recording !== null || !supported;
    $('keep_screen_unsupported').hidden = supported;
    if (supported) {
        check.removeAttribute('aria-describedby');
    }
    else {
        check.setAttribute('aria-describedby', 'keep-screen-unsupported');
    }
}
/** 選択欄の選択肢を、取得した一覧に合わせて並べ直す。先頭は「設定に従う」。 */
function renderPresetOptions() {
    const names = state.presets?.presets ?? [];
    $('preset_select').replaceChildren(...[FOLLOW_SETTINGS, ...names].map((name) => new Option(presetLabel(name), name)));
    renderPreset();
}
/**
 * 選択欄の選択・押せるか・補足と知らせを描く。
 * 選択肢は並べ直さない（開いている途中の選択欄を、結果の取得の描き直しで閉じないため）。
 */
function renderPreset() {
    const select = $('preset_select');
    const recording = state.recording !== null;
    select.value = state.selectedPreset;
    select.disabled = recording;
    byId('preset-help').hidden = !recording;
    byId('preset-fetch-notice').hidden = !state.presetFetchFailed;
    const notFound = state.presetNotFound;
    byId('preset-not-found-error').hidden = notFound === null;
    if (notFound)
        byId('preset-not-found-body').textContent = presetNotFoundBody(notFound);
    // 押せない理由・取得失敗の知らせ・エラーを、選択欄の読み上げにも伝える
    const describedBy = [
        recording ? 'preset-help' : null,
        state.presetFetchFailed ? 'preset-fetch-notice' : null,
        notFound ? 'preset-not-found-error' : null,
    ].filter((id) => id !== null);
    if (describedBy.length === 0) {
        select.removeAttribute('aria-describedby');
    }
    else {
        select.setAttribute('aria-describedby', describedBy.join(' '));
    }
}
/** 話者分離・改行のチェックの出し分け・値・押せるかと、エンジンの情報の取得失敗の知らせを描く。 */
function renderOptions() {
    const recording = state.recording !== null;
    const diarizeShown = isDiarizeShown();
    const lineBreaksShown = isLineBreaksShown();
    byId('option-row').hidden = !diarizeShown && !lineBreaksShown;
    byId('diarize-label').hidden = !diarizeShown;
    byId('line-breaks-label').hidden = !lineBreaksShown;
    $('engine_fetch_notice').hidden = !state.engineFetchFailed;
    const checks = [
        [$('diarize_check'), state.diarize],
        [$('line_breaks_check'), state.lineBreaks],
    ];
    for (const [check, on] of checks) {
        check.checked = on;
        check.disabled = recording;
        // 押せない理由を、用語集のプリセットの選択欄と同じ補足で読み上げにも伝える
        if (recording) {
            check.setAttribute('aria-describedby', 'preset-help');
        }
        else {
            check.removeAttribute('aria-describedby');
        }
    }
}
/** 録音中の経過時間・上限までのバー・残り時間を描く。 */
function renderRecording() {
    const recording = state.recording;
    if (!recording)
        return;
    const elapsed = recording.elapsedSec;
    const remaining = RECORDING_LIMIT_SEC - elapsed;
    const elapsedElement = $('recording_elapsed');
    elapsedElement.textContent = formatClock(elapsed);
    elapsedElement.setAttribute('aria-label', `経過時間 ${Math.floor(elapsed / 60)} 分 ${elapsed % 60} 秒`);
    $('recording_progress').value = elapsed;
    const remainingElement = $('recording_remaining');
    const low = remaining < LOW_REMAINING_SEC;
    remainingElement.classList.toggle('recorder__left--low', low);
    remainingElement.textContent = `残り ${formatDuration(remaining)}${low ? '（上限で自動送信）' : ''}`;
}
/** 選んだファイルの送信中の行を描く。 */
function renderFileSending() {
    const sending = state.fileSending;
    byId('file-sending').hidden = sending === null;
    if (!sending)
        return;
    $('file_sending_name').textContent = `${sending.name}・${formatBytes(sending.size)}`;
    $('file_sending_preset').textContent = `プリセット「${sending.presetLabel}」`;
    byId('file-sending-text').textContent = `送信中 ${sending.percent}%`;
    $('file_sending_progress').value = sending.percent;
}
/** 端末内の音声の行（日時・長さ・形式・大きさ、状態、操作）を描く。 */
function renderKept() {
    const kept = state.kept;
    byId('kept').hidden = kept === null;
    if (!kept)
        return;
    // 送信中は、送信した時点の用語集のプリセットと話者分離・改行を添えて、次に送信する音声の選択と分ける
    const sendingPreset = kept.state === 'sending'
        ? `・プリセット「${state.keptPresetLabel}」${optionsSuffix(state.keptOptions)}`
        : '';
    $('kept_meta').textContent =
        `${formatDateTime(kept.recorded_at)} 録音・${formatDuration(kept.duration_sec)}・` +
            `${formatName(kept.mime_type)}・${formatBytes(kept.size_bytes)}${sendingPreset}`;
    const stateElement = $('kept_state');
    stateElement.replaceChildren();
    stateElement.className = 'kept__state';
    if (kept.state === 'sending') {
        stateElement.classList.add('kept__state--busy');
        stateElement.setAttribute('role', 'status');
        stateElement.append(spinnerElement(), `送信中 ${state.keptPercent}%`);
    }
    else if (kept.state === 'sent') {
        stateElement.classList.add('kept__state--ok');
        stateElement.removeAttribute('role');
        stateElement.append(iconElement('M5 12l5 5 9-10'), '送信済み');
    }
    else {
        stateElement.classList.add('kept__state--error');
        stateElement.removeAttribute('role');
        stateElement.append(iconElement('M12 8v5M12 16v.01', true), KEPT_ERROR_LABELS[kept.state]);
    }
    const progress = $('kept_progress');
    progress.hidden = kept.state !== 'sending';
    progress.value = state.keptPercent;
    $('resend_button').hidden = !keptNeedsResend();
}
/** 回るマーカーを作る。 */
function spinnerElement() {
    const spinner = document.createElement('span');
    spinner.className = 'spinner';
    spinner.setAttribute('aria-hidden', 'true');
    return spinner;
}
/** 線画のマーカー（svg）を作る。circle を付けると丸で囲む。 */
function iconElement(path, circled = false) {
    const namespace = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(namespace, 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    if (circled) {
        const circle = document.createElementNS(namespace, 'circle');
        circle.setAttribute('cx', '12');
        circle.setAttribute('cy', '12');
        circle.setAttribute('r', '9');
        svg.append(circle);
    }
    const line = document.createElementNS(namespace, 'path');
    line.setAttribute('d', path);
    svg.append(line);
    return svg;
}
/** 直前の送信か録音の開始の失敗を描く。 */
function renderError() {
    const error = state.sendError;
    byId('send-error').hidden = error === null;
    if (!error)
        return;
    byId('send-error-title').textContent = error.title;
    byId('send-error-body').textContent = error.body;
}
/** 結果の件数と、結果の一覧を描く。 */
function renderResults() {
    const count = state.results.length;
    $('results_meta').textContent =
        count === 0 ? '最大 10 件・保存 7 日' : `${count} 件・最大 10 件・保存 7 日`;
    byId('results-empty').hidden = count > 0;
    const list = byId('results');
    list.hidden = count === 0;
    list.replaceChildren(...state.results.map(resultElement));
    applyCollapse();
}
/**
 * 表示が 5 行を超える起こした文字だけを折りたたみ、続きを読む・折りたたむのボタンを出す。
 * 行数は描いた後の高さで測るため、一覧を描いた後と画面の幅が変わった後に呼ぶ。
 */
function applyCollapse() {
    for (const item of byId('results').querySelectorAll('.result')) {
        const text = item.querySelector('[data-element="result_text"]');
        const toggle = item.querySelector('[data-element="result_toggle"]');
        if (!text || !toggle || text.hidden)
            continue;
        const jobId = present(item.dataset.jobId, 'job_id');
        const expanded = state.expandedResults.has(jobId);
        // 折りたたんだ高さで測り、5 行に収まる件はボタンを出さずに全文のまま出す
        text.dataset.collapsed = 'true';
        const overflows = text.scrollHeight > text.clientHeight;
        text.dataset.collapsed = String(overflows && !expanded);
        toggle.hidden = !overflows;
        toggle.setAttribute('aria-expanded', String(overflows && expanded));
        present(toggle.querySelector('.result__toggle-label'), 'toggle-label').textContent =
            overflows && expanded ? '折りたたむ' : '続きを読む';
    }
}
/** 続きを読む・折りたたむのボタン。その件の全文と先頭の 5 行を切り替える。 */
function toggleResult(jobId) {
    if (state.expandedResults.has(jobId)) {
        state.expandedResults.delete(jobId);
    }
    else {
        state.expandedResults.add(jobId);
    }
    applyCollapse();
}
/** 結果 1 件の要素を雛形から作る。 */
function resultElement(entry) {
    const template = byId('result-template');
    const item = present(template.content.firstElementChild, 'result-template').cloneNode(true);
    const field = (id) => present(item.querySelector(`[data-element="${id}"]`), id);
    item.dataset.jobId = entry.jobId;
    field('result_time').textContent = formatDateTime(entry.sentAt);
    const source = field('result_source');
    source.textContent =
        entry.durationSec === null ? entry.source : `${entry.source}・${formatDuration(entry.durationSec)}`;
    // 頭の行で省いた元の音声の全文を出す
    source.title = source.textContent;
    const status = field('result_status');
    const statusText = present(status.querySelector('.result__status-text'), 'status-text');
    const percent = present(status.querySelector('.result__pct'), 'pct');
    const spinner = present(status.querySelector('.spinner'), 'spinner');
    const icon = present(status.querySelector('.result__icon'), 'icon');
    const progress = field('result_progress');
    const text = field('result_text');
    const detail = field('result_detail');
    const actions = present(item.querySelector('.result__actions'), 'actions');
    if (entry.state === 'queued') {
        status.hidden = false;
        spinner.hidden = false;
        statusText.textContent = '文字起こし待ち';
    }
    else if (entry.state === 'running') {
        status.hidden = false;
        spinner.hidden = false;
        statusText.textContent = '文字起こし中';
        // 進みを返すエンジンか: 返さないエンジンは % と進みのバーを出さず「文字起こし中」だけにする
        if (entry.reportsProgress) {
            percent.hidden = false;
            percent.textContent = `${entry.progress}%`;
            progress.hidden = false;
            progress.value = entry.progress;
        }
    }
    else if (entry.state === 'done') {
        text.hidden = false;
        text.textContent = entry.text === null || entry.text === '' ? '文字なし' : entry.text;
        text.id = `result-text-${entry.jobId}`;
        const toggle = field('result_toggle');
        toggle.setAttribute('aria-controls', text.id);
        toggle.addEventListener('click', () => {
            toggleResult(entry.jobId);
        });
        actions.hidden = false;
        const copyError = field('copy_error');
        field('copy_button').addEventListener('click', (event) => {
            void copyResult(entry, event.currentTarget, copyError);
        });
        field('delete_button').addEventListener('click', () => {
            openDeleteDialog(entry);
        });
    }
    else {
        status.hidden = false;
        status.classList.add('result__status--error');
        icon.removeAttribute('hidden');
        detail.hidden = false;
        if (entry.state === 'failed') {
            statusText.textContent = '文字起こし失敗';
            detail.replaceChildren('PC の voice-paste で文字起こしが停止。端末内の音声から再送信可', document.createElement('br'), '詳細: ', codeElement(entry.error ?? ''));
        }
        else {
            statusText.textContent = '結果消失';
            detail.textContent = 'PC の voice-paste の再起動で結果が消失。端末内の音声から再送信可';
        }
    }
    return item;
}
/** 等幅の文字の要素を作る。 */
function codeElement(value) {
    const code = document.createElement('code');
    code.textContent = value;
    return code;
}
// ===== 操作 =====
/**
 * 起こした文字をクリップボードへ入れる。
 *
 * 入れられたら押した直後の 2 秒だけアイコンをチェックに替え（文言は「コピー」のまま）、読み上げに「コピーしました」を伝える。
 * 入れられなかったら頭の行の下に失敗の文を出す。前に出した失敗の文は押すたびに隠す。
 */
async function copyResult(entry, button, error) {
    const status = present(button.querySelector('[data-copy-status]'), 'copy-status');
    error.hidden = true;
    error.textContent = '';
    try {
        await navigator.clipboard.writeText(entry.text ?? '');
    }
    catch (cause) {
        // 書き込めなかった（ブラウザが許可していない）: アイコンと文言は替えずに失敗の文を出す
        console.error('クリップボードへ書き込めませんでした', cause);
        error.textContent = COPY_FAILED_TEXT;
        error.hidden = false;
        return;
    }
    button.dataset.copied = 'true';
    status.textContent = COPIED_TEXT;
    setTimeout(() => {
        button.dataset.copied = 'false';
        status.textContent = '';
    }, COPIED_MS);
}
/** 結果の削除の確認を開く。 */
function openDeleteDialog(entry) {
    state.pendingDelete = entry;
    byId('delete-quote').textContent = entry.text ?? '';
    byId('delete-dialog').showModal();
}
/** 確認のあとに、その結果を端末と一覧から削除する。 */
function confirmDelete() {
    const target = state.pendingDelete;
    state.pendingDelete = null;
    byId('delete-dialog').close();
    state.results = state.results.filter((entry) => entry !== target);
    saveResults();
    render();
}
/** 文字起こし前の音声を置き換える確認を開く。 */
function openReplaceDialog() {
    const kept = present(state.kept, 'kept');
    byId('replace-body').textContent =
        `端末内の文字起こし前の音声（${formatDateTime(kept.recorded_at)}・${formatDuration(kept.duration_sec)}）` +
            'を削除して録音（復元不可）。保存する場合: キャンセル後にダウンロード';
    byId('replace-dialog').showModal();
}
/** 録音開始ボタン。文字にできていない音声があれば置換の確認へ、無ければ録音を始める。 */
function onRecordClick() {
    if (keptNeedsResend()) {
        openReplaceDialog();
        return;
    }
    void startRecording();
}
/** 端末内の音声を、録った日時の名前で端末へ保存する。 */
function downloadKept() {
    const kept = present(state.kept, 'kept');
    const url = URL.createObjectURL(kept.blob);
    const anchor = document.createElement('a');
    anchor.href = url;
    anchor.download = downloadName(kept);
    anchor.click();
    URL.revokeObjectURL(url);
}
/** 端末内の音声をもう一度送信する。失敗した前の件は一覧から外す。 */
async function resendKept() {
    const kept = present(state.kept, 'kept');
    state.sendError = null;
    state.results = state.results.filter((entry) => entry.jobId !== kept.job_id);
    saveResults();
    kept.state = 'sending';
    kept.job_id = null;
    await saveKept(kept);
    await sendKept();
}
// ===== 起動 =====
/** 操作を受け付けてから、期限を過ぎた音声と結果を削除して読み込み、描く。 */
async function init() {
    $('record_button').addEventListener('click', onRecordClick);
    $('stop_button').addEventListener('click', stopRecording);
    $('pause_button').addEventListener('click', onPauseClick);
    $('discard_button').addEventListener('click', openDiscardDialog);
    $('discard_cancel').addEventListener('click', () => byId('discard-dialog').close());
    $('discard_confirm').addEventListener('click', confirmDiscard);
    // 破棄せずに閉じたら（キャンセル・Esc・戻る操作）、録音中の表示の破棄ボタンへフォーカスを戻す
    byId('discard-dialog').addEventListener('close', () => {
        if (state.recording !== null && !state.recording.discarded)
            $('discard_button').focus();
    });
    // 画面の幅で起こした文字の行数が変わるため、折りたたむかを測り直す
    window.addEventListener('resize', applyCollapse);
    $('file_input').addEventListener('change', (event) => {
        const input = event.currentTarget;
        const file = input.files?.[0];
        input.value = '';
        if (file)
            void sendFile(file);
    });
    $('preset_select').addEventListener('change', (event) => {
        state.selectedPreset = event.currentTarget.value;
        saveStoredPreset(state.selectedPreset);
    });
    state.diarize = loadStoredOption(DIARIZE_STORAGE_KEY);
    state.lineBreaks = loadStoredOption(LINE_BREAKS_STORAGE_KEY);
    $('diarize_check').addEventListener('change', (event) => {
        state.diarize = event.currentTarget.checked;
        saveStoredOption(DIARIZE_STORAGE_KEY, state.diarize);
    });
    $('line_breaks_check').addEventListener('change', (event) => {
        state.lineBreaks = event.currentTarget.checked;
        saveStoredOption(LINE_BREAKS_STORAGE_KEY, state.lineBreaks);
    });
    state.keepScreenOn = loadStoredKeepScreen();
    $('keep_screen_check').addEventListener('change', (event) => {
        state.keepScreenOn = event.currentTarget.checked;
        saveStoredKeepScreen(state.keepScreenOn);
    });
    // 画面が隠れるとブラウザが Screen Wake Lock を解放するため、録音中に画面へ戻ったら取得し直す
    document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible')
            void acquireWakeLock();
    });
    $('download_button').addEventListener('click', downloadKept);
    $('resend_button').addEventListener('click', () => void resendKept());
    $('delete_cancel').addEventListener('click', () => byId('delete-dialog').close());
    $('delete_confirm').addEventListener('click', confirmDelete);
    $('replace_cancel').addEventListener('click', () => byId('replace-dialog').close());
    $('replace_confirm').addEventListener('click', () => {
        byId('replace-dialog').close();
        void startRecording();
    });
    const kept = await loadKept();
    if (kept && isExpired(kept.recorded_at)) {
        await deleteKept();
    }
    else if (kept) {
        // 送信の途中で画面を閉じた音声は、送信できていないものとして扱う
        if (kept.state === 'sending') {
            kept.state = 'send_failed';
            await saveKept(kept);
        }
        state.kept = kept;
    }
    state.results = loadStoredResults()
        .filter((stored) => !isExpired(stored.sent_at))
        .map((stored) => ({
        jobId: stored.job_id,
        state: stored.state,
        source: stored.source,
        durationSec: stored.duration_sec,
        sentAt: stored.sent_at,
        text: stored.text,
        progress: 0,
        reportsProgress: false,
        error: null,
    }));
    saveResults();
    render();
    ensurePolling();
    // 用語集のプリセットの一覧とエンジンの情報を取りに行き、端末に覚えた選択を戻す（待つ間も録音とファイル送信は始められる）
    state.selectedPreset = loadStoredPreset();
    const [presets, engine] = await Promise.all([fetchPresets(), fetchEngine()]);
    applyPresets(presets);
    renderPresetOptions();
    applyEngine(engine);
    renderOptions();
}
void init();
