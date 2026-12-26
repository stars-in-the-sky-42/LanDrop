(function () {
  "use strict";

  const CRED_KEY = "landrop.credentials.v1";
  const NAME_KEY = "landrop.name.v1";
  const MAX_QUEUE_FILES = 1000;
  const ZIP_OVERHEAD_PER_FILE = 256;
  const ZIP_OVERHEAD_BASE = 4096;
  const CLIENT_ZIP_LIMIT_PHONE = 128 * 1024 * 1024;
  const CLIENT_ZIP_LIMIT_DESKTOP = 512 * 1024 * 1024;
  const CLIENT_ZIP_LIMIT_OVERRIDE = Number(window.__LANDROP_CLIENT_ZIP_LIMIT__) || 0;

  const EXPIRY_OPTIONS = [
    ["300", "5 分钟"],
    ["3600", "1 小时"],
    ["86400", "24 小时"],
    ["604800", "7 天"],
    ["2592000", "30 天"],
    ["until_shutdown", "直到服务器关闭"],
  ];

  const REMOVAL_TEXT = {
    owner_stopped: "分享者已结束分享",
    owner_cancelled: "分享已取消",
    admin_stopped: "主机管理员已中断该分享",
    expired: "分享已到期，缓存已清理",
    limit_reached: "下载次数已用完，分享已自动结束",
    access_revoked: "你已不在该分享的可见范围内",
    shutdown: "主机已关闭分享服务",
    upload_expired: "上传超时，未完成的分享已清理",
    packaging_failed: "主机打包失败，分享已取消",
  };

  const EXT_CATEGORIES = {
    pdf: "pdf", png: "image", jpg: "image", jpeg: "image", gif: "image", webp: "image",
    svg: "image", heic: "image", heif: "image", bmp: "image", tif: "image", tiff: "image",
    mp4: "video", mov: "video", mkv: "video", webm: "video", avi: "video", m4v: "video", wmv: "video",
    mp3: "audio", wav: "audio", flac: "audio", m4a: "audio", aac: "audio", ogg: "audio",
    zip: "archive", rar: "archive", "7z": "archive", tar: "archive", gz: "archive", bz2: "archive", xz: "archive",
    doc: "doc", docx: "doc", xls: "doc", xlsx: "doc", ppt: "doc", pptx: "doc", odt: "doc", ods: "doc", rtf: "doc",
    txt: "text", md: "text", csv: "text", log: "text",
    json: "code", xml: "code", yaml: "code", yml: "code", js: "code", ts: "code", jsx: "code", tsx: "code",
    py: "code", java: "code", c: "code", cpp: "code", h: "code", hpp: "code", cs: "code", go: "code",
    rs: "code", html: "code", css: "code", scss: "code", sh: "code", bat: "code", ps1: "code", sql: "code",
  };

  const $ = (id) => document.getElementById(id);
  const els = {
    connPill: $("connPill"), connText: $("connText"), inviteTopBtn: $("inviteTopBtn"),
    meBtn: $("meBtn"), meAvatar: $("meAvatar"), meName: $("meName"),
    deviceCount: $("deviceCount"), deviceGrid: $("deviceGrid"), deviceEmpty: $("deviceEmpty"),
    emptyInviteBtn: $("emptyInviteBtn"),
    targetBar: $("targetBar"), targetContent: $("targetContent"),
    dropzone: $("dropzone"), pickFilesBtn: $("pickFilesBtn"), pickFolderBtn: $("pickFolderBtn"),
    fileInput: $("fileInput"), folderInput: $("folderInput"),
    folderHint: $("folderHint"), folderGuideDialog: $("folderGuideDialog"),
    folderGuideCloseBtn: $("folderGuideCloseBtn"), folderGuideDismissBtn: $("folderGuideDismissBtn"),
    folderGuidePickBtn: $("folderGuidePickBtn"), folderWaitDialog: $("folderWaitDialog"),
    clearQueueBtn: $("clearQueueBtn"), queue: $("queue"), queueSummary: $("queueSummary"),
    queuePercent: $("queuePercent"), queueList: $("queueList"), shareOptions: $("shareOptions"),
    zipToggle: $("zipToggle"), zipHint: $("zipHint"), compressField: $("compressField"),
    compressSelect: $("compressSelect"), expirySelect: $("expirySelect"), quotaMode: $("quotaMode"),
    quotaInput: $("quotaInput"), cacheHint: $("cacheHint"),
    queueProgress: $("queueProgress"), queueProgressFill: $("queueProgressFill"),
    sendBtn: $("sendBtn"), cancelBtn: $("cancelBtn"),
    tabInbox: $("tabInbox"), tabSent: $("tabSent"), inboxCount: $("inboxCount"), sentCount: $("sentCount"),
    transferList: $("transferList"), filesPanel: $("filesPanel"),
    qrBox: $("qrBox"), inviteUrl: $("inviteUrl"), copyBtn: $("copyBtn"), altUrlBtn: $("altUrlBtn"),
    altUrls: $("altUrls"), sideVersion: $("sideVersion"),
    inviteDialog: $("inviteDialog"), inviteCloseBtn: $("inviteCloseBtn"), qrBoxDialog: $("qrBoxDialog"),
    inviteUrlDialog: $("inviteUrlDialog"), copyBtnDialog: $("copyBtnDialog"), altUrlsDialog: $("altUrlsDialog"),
    renameDialog: $("renameDialog"), renameForm: $("renameForm"), renameCloseBtn: $("renameCloseBtn"),
    renameCancelBtn: $("renameCancelBtn"), renameInput: $("renameInput"), renameSaveBtn: $("renameSaveBtn"),
    editDialog: $("editDialog"), editForm: $("editForm"), editCloseBtn: $("editCloseBtn"),
    editCancelBtn: $("editCancelBtn"), editSaveBtn: $("editSaveBtn"), editTitle: $("editTitle"),
    editAudienceGrid: $("editAudienceGrid"), editAudienceHint: $("editAudienceHint"),
    editQuotaMode: $("editQuotaMode"), editQuotaInput: $("editQuotaInput"),
    editQuotaHint: $("editQuotaHint"), editExpirySelect: $("editExpirySelect"),
    toastRegion: $("toastRegion"), fatal: $("fatal"), fatalTitle: $("fatalTitle"),
    fatalText: $("fatalText"), retryBtn: $("retryBtn"),
  };

  const state = {
    creds: null, self: null, devices: [], received: [], mine: [],
    limits: {
      maxFileBytes: 5 * 1024 ** 3, maxTotalBytes: 20 * 1024 ** 3, maxManifestEntries: 5000,
      maxDownloads: 100000, expiryMinSeconds: 60, expiryMaxSeconds: 30 * 24 * 3600,
    },
    cache: { limitBytes: 20 * 1024 ** 3, usedBytes: 0, reservedBytes: 0, availableBytes: 20 * 1024 ** 3, fileCount: 0 },
    urls: [], host: { kind: "computer", platform: "windows" }, version: "2.1.0",
    serverOffset: 0, shuttingDown: false, detected: detectDevice(), localClient: false, importingFolder: false,
    audienceMode: "none", selectedRecipients: new Set(), audienceTouched: false,
    queue: [], queueSeq: 0, zipTouched: false, zipEnabled: false,
    compressTouched: false, compressEnabled: false, forceHostZip: false,
    expirySeconds: "86400", quotaMode: "unlimited", quotaValue: 1, expiryTouched: false,
    uploading: false, phase: null, cancelRequested: false, currentXhr: null, zipReader: null,
    clientZipUpload: false, blobLoaded: 0, blobSize: 0, packedBytes: 0, packedRatio: 0,
    uploadDone: 0, uploadTotal: 0, uploadTotalBytes: 0, uploadDoneBytes: 0,
    activeItemKey: null, currentShareId: null, authLostDuringUpload: false,
    eventSource: null, reconnectTimer: null, reconnectAttempts: 0, booting: false,
    renaming: false, savingEdit: false, tab: "received", unseenReceived: 0, notifiedShares: new Set(),
    inviteUrls: [], invitePrimary: "", inviteSignature: "", altUrlsOpen: false,
    editing: null,
  };
  let clientZipModulePromise = null;

  class ApiError extends Error {
    constructor(status, message) {
      super(message);
      this.name = "ApiError";
      this.status = status;
    }
  }

  // ------------------------------------------------------------------ helpers
  function iconEl(name) {
    const template = document.createElement("template");
    template.innerHTML = '<svg class="icon" aria-hidden="true"><use href="#i-' + name + '"></use></svg>';
    return template.content.firstElementChild;
  }

  function h(tag, props, ...children) {
    const node = document.createElement(tag);
    if (props) {
      for (const [key, value] of Object.entries(props)) {
        if (value === null || value === undefined || value === false) continue;
        if (key === "class") node.className = value;
        else if (key === "text") node.textContent = value;
        else if (key === "html") node.innerHTML = value;
        else if (key === "dataset") Object.assign(node.dataset, value);
        else if (key.startsWith("on") && typeof value === "function") node.addEventListener(key.slice(2).toLowerCase(), value);
        else if (value === true) node.setAttribute(key, "");
        else node.setAttribute(key, String(value));
      }
    }
    for (const child of children.flat(Infinity)) {
      if (child === null || child === undefined || child === false) continue;
      node.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
    return node;
  }

  function randomId(bytes = 12) {
    const values = new Uint8Array(bytes);
    if (window.crypto && typeof window.crypto.getRandomValues === "function") window.crypto.getRandomValues(values);
    else for (let i = 0; i < values.length; i += 1) values[i] = Math.floor(Math.random() * 256);
    return Array.from(values, (b) => b.toString(16).padStart(2, "0")).join("");
  }

  function formatBytes(bytes) {
    const value = Number(bytes);
    if (!Number.isFinite(value) || value < 0) return "—";
    if (value < 1024) return `${Math.round(value)} B`;
    const units = ["KB", "MB", "GB", "TB"];
    let size = value / 1024;
    let index = 0;
    while (size >= 1024 && index < units.length - 1) { size /= 1024; index += 1; }
    return `${size >= 100 ? size.toFixed(0) : size.toFixed(1)} ${units[index]}`;
  }

  function formatTime(ms) {
    const timestamp = Number(ms);
    if (!Number.isFinite(timestamp)) return "";
    const date = new Date(timestamp);
    const now = new Date();
    const diff = now.getTime() - timestamp;
    if (diff >= 0 && diff < 60000) return "刚刚";
    if (diff >= 0 && diff < 3600000) return `${Math.floor(diff / 60000)} 分钟前`;
    const hh = String(date.getHours()).padStart(2, "0");
    const mm = String(date.getMinutes()).padStart(2, "0");
    const sameDay = date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate();
    if (sameDay) return `今天 ${hh}:${mm}`;
    const yesterday = new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1);
    if (date.getFullYear() === yesterday.getFullYear() && date.getMonth() === yesterday.getMonth() && date.getDate() === yesterday.getDate()) return `昨天 ${hh}:${mm}`;
    if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1}月${date.getDate()}日 ${hh}:${mm}`;
    return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日`;
  }

  function firstChar(text) {
    return Array.from(String(text || "").trim())[0] || "?";
  }

  function toneFor(id) {
    let hash = 0;
    const text = String(id || "x");
    for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
    return (hash % 5) + 1;
  }

  function fileExtInfo(filename) {
    const base = String(filename || "").split("/").pop() || "";
    const dot = base.lastIndexOf(".");
    let ext = dot > 0 ? base.slice(dot + 1) : "";
    if (!/^[A-Za-z0-9]{1,8}$/.test(ext)) ext = "";
    const category = EXT_CATEGORIES[ext.toLowerCase()] || "other";
    let label = ext ? ext.toUpperCase() : "FILE";
    if (label.length > 4) label = label.slice(0, 4);
    return { label, category };
  }

  function fileBadge(filename) {
    const info = fileExtInfo(filename);
    return h("span", { class: "ext-badge", dataset: { cat: info.category }, text: info.label, "aria-hidden": "true" });
  }

  function detectDevice() {
    const ua = navigator.userAgent || "";
    const platform = navigator.platform || "";
    const iPadOS = /Mac/.test(platform) && (navigator.maxTouchPoints || 0) > 1;
    if (/iPhone|iPod/i.test(ua)) return { platform: "ios", kind: "phone", name: "iPhone" };
    if (/iPad/i.test(ua) || iPadOS) return { platform: "ios", kind: "tablet", name: "iPad" };
    if (/Android/i.test(ua)) {
      const phone = /Mobile/i.test(ua);
      return { platform: "android", kind: phone ? "phone" : "tablet", name: phone ? "Android 手机" : "Android 平板" };
    }
    if (/Windows/i.test(ua)) return { platform: "windows", kind: "computer", name: "Windows 电脑" };
    if (/CrOS/i.test(ua)) return { platform: "linux", kind: "computer", name: "Chromebook" };
    if (/Macintosh|Mac OS X/i.test(ua)) return { platform: "macos", kind: "computer", name: "Mac" };
    if (/Linux/i.test(ua)) return { platform: "linux", kind: "computer", name: "Linux 电脑" };
    return { platform: "other", kind: "computer", name: "浏览器设备" };
  }

  function platformLabel(platform, kind) {
    switch (platform) {
      case "windows": return "Windows";
      case "macos": return "Mac";
      case "ios": return kind === "tablet" ? "iPadOS" : "iOS";
      case "android": return kind === "tablet" ? "Android 平板" : "Android";
      case "linux": return "Linux";
      default: return "浏览器";
    }
  }

  // ---------------------------------------------------- folder picking on phones
  // Android browsers cannot hand a directory to a web page: a webkitdirectory
  // input falls back to the normal file chooser and the picked File objects
  // carry no path.  On the Android host's own browser the native app opens the
  // system folder picker (SAF) instead; on other Android browsers we show a
  // short guide (multi-select files or zip the folder first).
  function isAndroidBrowser() {
    return /Android/i.test(navigator.userAgent || "");
  }

  function isAndroidHostLocal() {
    return Boolean(
      state.host && state.host.platform === "android"
      && state.localClient === true
      && state.detected && state.detected.platform === "android"
    );
  }

  function renderFolderHint() {
    if (!els.folderHint) return;
    if (!isAndroidBrowser()) {
      els.folderHint.hidden = true;
      els.folderHint.textContent = "";
      els.folderHint.classList.remove("is-host");
      return;
    }
    els.folderHint.hidden = false;
    if (isAndroidHostLocal()) {
      els.folderHint.classList.add("is-host");
      els.folderHint.textContent = "点「选择文件夹」会打开系统的文件夹选择器：选中目标文件夹后点底部的「使用这个文件夹」并允许访问，手机会自动递归导入整个文件夹（默认打包成 ZIP）。";
    } else {
      els.folderHint.classList.remove("is-host");
      els.folderHint.textContent = "手机浏览器不能直接选整个文件夹：点「选择文件夹」查看做法（多选文件，或先压缩成 ZIP 再选择）。";
    }
  }

  function openFolderGuide() {
    if (!els.folderGuideDialog.open) els.folderGuideDialog.showModal();
  }
  function closeFolderGuide() {
    if (els.folderGuideDialog.open) els.folderGuideDialog.close();
  }

  function androidFolderPayload(maxDownloads) {
    const zip = state.zipTouched ? state.zipEnabled : true;
    const compress = state.compressTouched ? state.compressEnabled : false;
    return {
      ...audiencePayload(),
      mode: zip ? "zip" : "files",
      compress: Boolean(compress),
      expiresInSeconds: state.expirySeconds === "until_shutdown" ? null : Number(state.expirySeconds),
      maxDownloads,
    };
  }

  async function startAndroidFolderShare() {
    if (state.uploading) { showToast("正在上传，请等待完成", "info"); return; }
    if (state.importingFolder) return;
    if (!requireAudience()) return;
    const maxDownloads = readQuotaFromUi();
    if (maxDownloads === null) return;
    const payload = androidFolderPayload(maxDownloads);
    state.importingFolder = true;
    els.pickFolderBtn.disabled = true;
    els.folderWaitDialog.showModal();
    try {
      const data = await api("/api/shares/from-android-folder", { method: "POST", body: payload });
      applyCache(data);
      const share = data && data.share;
      if (share) upsertMine(share);
      state.tab = "mine";
      state.unseenReceived = 0;
      resetAudienceDefaults();
      renderAll();
      const target = share && share.visibility === "all" ? "所有人可见" : `已选 ${((share && share.recipientIds) || []).length} 台设备`;
      showToast(`分享已创建，可见对象：${target}`, "success");
    } catch (error) {
      const message = (error && error.message) || "创建分享失败";
      if (error && error.status === 409 && message.indexOf("取消") >= 0) showToast(message, "info");
      else showToast(message, "error");
      if (error && error.status === 401) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
    } finally {
      state.importingFolder = false;
      els.pickFolderBtn.disabled = false;
      if (els.folderWaitDialog.open) els.folderWaitDialog.close();
    }
  }

  function deviceIconName(kind) {
    return kind === "phone" || kind === "tablet" ? kind : "laptop";
  }

  function packagerKindLabel(kind) {
    return kind === "phone" ? "手机" : "电脑";
  }

  function loadCreds() {
    try {
      const value = JSON.parse(window.localStorage.getItem(CRED_KEY) || "null");
      if (value && typeof value.id === "string" && typeof value.token === "string" && value.id && value.token) return { id: value.id, token: value.token };
    } catch (error) { /* ignore */ }
    return null;
  }
  function saveCreds(creds) { try { window.localStorage.setItem(CRED_KEY, JSON.stringify(creds)); } catch (error) { /* ignore */ } }
  function loadName() { try { return window.localStorage.getItem(NAME_KEY) || ""; } catch (error) { return ""; } }
  function saveName(name) { try { window.localStorage.setItem(NAME_KEY, name); } catch (error) { /* ignore */ } }
  function safeParse(text) { try { return JSON.parse(text); } catch (error) { return null; } }

  async function api(path, options = {}) {
    const method = options.method || "GET";
    const headers = {};
    if (options.auth !== false && state.creds) {
      headers["X-Client-Id"] = state.creds.id;
      headers["X-Client-Token"] = state.creds.token;
    }
    let body;
    if (options.body !== undefined) {
      headers["Content-Type"] = "application/json";
      body = JSON.stringify(options.body);
    }
    let response;
    try {
      response = await fetch(path, { method, headers, body, cache: "no-store", credentials: "omit" });
    } catch (error) {
      throw new ApiError(0, "无法连接到主机服务，请确认服务仍在运行");
    }
    let data = null;
    if ((response.headers.get("content-type") || "").includes("application/json")) data = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, (data && data.error) || `请求失败 (${response.status})`);
    return data;
  }

  function syncClock(serverNow) {
    if (Number.isFinite(Number(serverNow))) state.serverOffset = Number(serverNow) - Date.now();
  }
  function nowServer() { return Date.now() + state.serverOffset; }
  function applyCache(data) {
    if (!data) return;
    if (data.cache) state.cache = { ...state.cache, ...data.cache };
    if (data.limits) state.limits = { ...state.limits, ...data.limits };
    syncClock(data.serverNow);
  }

  // -------------------------------------------------------------- connection
  function setConnection(mode, text) {
    els.connPill.dataset.state = mode;
    els.connText.textContent = text;
    els.connPill.title = `连接状态：${text}`;
    els.connPill.setAttribute("aria-label", `连接状态：${text}`);
  }

  function showFatal(message) {
    els.fatalTitle.textContent = "暂时连不上传输服务";
    els.fatalText.textContent = message || "请确认主机上的服务仍在运行，并且这台设备仍连接在同一个 Wi-Fi 下。";
    els.retryBtn.hidden = false;
    els.fatal.hidden = false;
  }
  function hideFatal() { els.fatal.hidden = true; }

  function showServerClosed() {
    state.shuttingDown = true;
    teardownEvents();
    setConnection("offline", "主机已关闭");
    els.fatalTitle.textContent = "主机已关闭分享服务";
    els.fatalText.textContent = "所有分享任务和缓存已清空。现在可以关闭这个页面了。";
    els.retryBtn.hidden = true;
    els.fatal.hidden = false;
  }

  function teardownEvents() {
    if (state.reconnectTimer) { clearTimeout(state.reconnectTimer); state.reconnectTimer = null; }
    if (state.eventSource) { const source = state.eventSource; state.eventSource = null; source.close(); }
  }

  async function establishSession() {
    const detected = detectDevice();
    state.detected = detected;
    const savedCreds = loadCreds();
    const savedName = loadName();
    const payload = { platform: detected.platform, kind: detected.kind, name: savedName || detected.name };
    if (savedCreds) { payload.id = savedCreds.id; payload.token = savedCreds.token; }
    const data = await api("/api/session", { method: "POST", body: payload, auth: false });
    state.creds = { id: data.id, token: data.token };
    saveCreds(state.creds);
    state.self = data.session;
    state.limits = { ...state.limits, ...(data.limits || {}) };
    state.urls = Array.isArray(data.urls) ? data.urls : [];
    state.host = data.host || state.host;
    state.version = data.version || state.version;
    state.shuttingDown = false;
    applyCache(data);
    if (data.session && data.session.name) saveName(data.session.name);
    updateSelfUI();
    renderInvite(true);
  }

  function applyState(data) {
    if (!data) return;
    applyCache(data);
    if (data.self) { state.self = data.self; updateSelfUI(); }
    state.devices = Array.isArray(data.devices) ? data.devices : [];
    state.received = Array.isArray(data.received) ? data.received : [];
    state.mine = Array.isArray(data.mine) ? data.mine : [];
    state.host = data.host || state.host;
    state.version = data.version || state.version;
    state.localClient = Boolean(data.localClient);
    for (const share of state.received) state.notifiedShares.add(share.id);
    ensureAudience();
    renderAll();
    renderInvite(false);
    if (els.editDialog.open) renderEditAudience();
  }

  async function refreshState() {
    applyState(await api("/api/state"));
  }

  function connectEvents() {
    teardownEvents();
    const params = new URLSearchParams({ client: state.creds.id, token: state.creds.token });
    const source = new EventSource(`/api/events?${params.toString()}`);
    state.eventSource = source;
    setConnection("connecting", "连接中…");

    source.onopen = () => {
      if (state.eventSource !== source) return;
      state.reconnectAttempts = 0;
      setConnection("online", "已连接");
      refreshState().catch((error) => {
        if (error && error.status === 401) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
      });
    };
    const on = (name, handler) => source.addEventListener(name, (event) => {
      if (state.eventSource !== source) return;
      const data = safeParse(event.data);
      if (data) handler(data);
    });
    on("presence", handlePresence);
    on("share_created", handleShareCreated);
    on("share_updated", handleShareUpdated);
    on("share_removed", handleShareRemoved);
    on("settings", handleSettings);
    on("renamed", handleRenamed);
    on("server_shutdown", () => showServerClosed());
    source.onerror = () => {
      if (state.eventSource !== source || state.shuttingDown) return;
      teardownEvents();
      setConnection("offline", "重新连接中…");
      scheduleReconnect();
    };
  }

  function scheduleReconnect() {
    if (state.reconnectTimer || state.shuttingDown) return;
    const delay = Math.min(5000, 1200 + state.reconnectAttempts * 500);
    state.reconnectTimer = setTimeout(async () => {
      state.reconnectTimer = null;
      state.reconnectAttempts += 1;
      try {
        await establishSession();
        await refreshState();
        if (!state.shuttingDown) connectEvents();
      } catch (error) {
        setConnection("offline", "重新连接中…");
        scheduleReconnect();
      }
    }, delay);
  }

  async function boot() {
    if (state.booting || state.shuttingDown) return;
    state.booting = true;
    hideFatal();
    teardownEvents();
    try {
      await establishSession();
      await refreshState();
      connectEvents();
    } catch (error) {
      setConnection("offline", "未连接");
      showFatal(error && error.message ? error.message : "请确认主机上的服务仍在运行，并且这台设备仍连接在同一个 Wi-Fi 下。");
    } finally {
      state.booting = false;
    }
  }

  // ------------------------------------------------------------- invitations
  function getInviteUrls() {
    const origin = window.location.origin;
    const hostname = window.location.hostname;
    const loopback = hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]" || hostname === "::1";
    const urls = [];
    const add = (url) => { const clean = String(url || "").replace(/\/+$/, ""); if (clean && !urls.includes(clean)) urls.push(clean); };
    if (!loopback && /^https?:\/\//.test(origin)) add(origin);
    (state.urls || []).filter((url) => /^https?:\/\//.test(url)).forEach(add);
    if (!urls.length && /^https?:\/\//.test(origin)) add(origin);
    return urls;
  }

  function renderQrInto(container, url) {
    try {
      if (typeof window.qrcode !== "function") throw new Error("QR encoder unavailable");
      const qr = window.qrcode(0, "M");
      qr.addData(url);
      qr.make();
      container.innerHTML = qr.createSvgTag({ cellSize: 8, margin: 2, scalable: true });
    } catch (error) {
      container.replaceChildren(h("span", { class: "qr-error", text: "二维码生成失败，请手动输入旁边的地址。" }));
    }
  }

  function fillAltUrls(container, urls) {
    container.replaceChildren();
    urls.forEach((url, index) => container.append(h("div", { class: "alt-row" }, h("span", { class: "alt-num", text: String(index + 2).padStart(2, "0") }), h("code", { text: url }))));
    container.hidden = urls.length === 0;
  }

  function renderInvite(force) {
    const urls = getInviteUrls();
    state.inviteUrls = urls;
    state.invitePrimary = urls[0] || "";
    const primary = state.invitePrimary || "未检测到可用地址";
    els.inviteUrl.textContent = primary;
    els.inviteUrlDialog.textContent = primary;
    els.sideVersion.textContent = state.version || "2.1.0";
    const signature = urls.join("|");
    if (force || signature !== state.inviteSignature) {
      state.inviteSignature = signature;
      if (state.invitePrimary) {
        renderQrInto(els.qrBox, state.invitePrimary);
        renderQrInto(els.qrBoxDialog, state.invitePrimary);
      } else {
        const message = "未能自动检测局域网地址，请查看启动窗口里显示的地址。";
        els.qrBox.replaceChildren(h("span", { class: "qr-error", text: message }));
        els.qrBoxDialog.replaceChildren(h("span", { class: "qr-error", text: message }));
      }
    }
    const alternatives = urls.slice(1);
    els.altUrlBtn.hidden = alternatives.length === 0;
    if (!alternatives.length) state.altUrlsOpen = false;
    els.altUrlBtn.textContent = state.altUrlsOpen ? "收起其他地址" : `查看其他 ${alternatives.length} 个可用地址`;
    els.altUrls.hidden = !state.altUrlsOpen || alternatives.length === 0;
    if (state.altUrlsOpen && alternatives.length) fillAltUrls(els.altUrls, alternatives);
    fillAltUrls(els.altUrlsDialog, alternatives);
  }

  function openInvite() {
    renderInvite(false);
    if (!els.inviteDialog.open) els.inviteDialog.showModal();
  }

  function legacyCopy(text) {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "0";
    area.style.left = "-9999px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    let okay = false;
    try { area.select(); area.setSelectionRange(0, area.value.length); okay = document.execCommand("copy"); } catch (error) { okay = false; }
    area.remove();
    return okay;
  }
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(() => true).catch(() => legacyCopy(text));
    return Promise.resolve(legacyCopy(text));
  }
  async function copyInvite() {
    if (!state.invitePrimary) { showToast("还没有可复制的地址", "error"); return; }
    const okay = await copyText(state.invitePrimary);
    showToast(okay ? "地址已复制，发给同一 Wi-Fi 下的朋友吧" : "复制失败，请长按地址手动复制", okay ? "success" : "error");
  }

  // ------------------------------------------------------------------ toasts
  function showToast(message, type = "info", action = null) {
    while (els.toastRegion.children.length >= 4) els.toastRegion.firstElementChild.remove();
    let timer = null;
    const node = h("div", { class: `toast toast-${type}`, role: "status" });
    const remove = () => {
      if (timer) clearTimeout(timer);
      if (!node.isConnected) return;
      node.classList.add("is-leaving");
      setTimeout(() => node.remove(), 190);
    };
    node.append(h("span", { class: "toast-dot", "aria-hidden": "true" }), h("span", { class: "toast-msg", text: message }));
    if (action) node.append(h("button", { class: "toast-action", type: "button", text: action.label, onclick: () => { remove(); action.onClick(); } }));
    node.append(h("button", { class: "toast-close", type: "button", "aria-label": "关闭提示", title: "关闭", onclick: remove }, iconEl("x")));
    els.toastRegion.append(node);
    timer = setTimeout(remove, 5200);
  }

  // ---------------------------------------------------------- devices + audience
  function updateSelfUI() {
    if (!state.self) return;
    const name = state.self.name || "设备";
    els.meName.textContent = name;
    els.meAvatar.textContent = firstChar(name);
    els.meAvatar.className = `me-avatar tone-${toneFor(state.self.id)}`;
    els.meBtn.title = `本机：${name}（点击改名）`;
    els.meBtn.setAttribute("aria-label", `本机：${name}，点击修改名称`);
    els.sideVersion.textContent = state.version || "2.1.0";
  }

  function selectedOtherIds() { return state.devices.map((d) => d.id); }

  function ensureAudience() {
    const ids = new Set(selectedOtherIds());
    if (state.audienceMode === "selected") {
      for (const id of [...state.selectedRecipients]) if (!ids.has(id)) state.selectedRecipients.delete(id);
      if (!state.selectedRecipients.size) state.audienceMode = "none";
    }
    if (!state.audienceTouched && state.audienceMode !== "all" && state.devices.length === 1) {
      state.audienceMode = "selected";
      state.selectedRecipients = new Set([state.devices[0].id]);
    }
  }

  function hasAudience() {
    return state.audienceMode === "all" || (state.audienceMode === "selected" && state.selectedRecipients.size > 0);
  }

  function audiencePayload() {
    return {
      visibility: state.audienceMode === "all" ? "all" : "selected",
      recipients: state.audienceMode === "selected" ? [...state.selectedRecipients] : [],
    };
  }

  function resetAudienceDefaults() {
    state.audienceTouched = false;
    state.selectedRecipients = new Set();
    state.audienceMode = "none";
    ensureAudience();
  }

  function pulseElement(node) {
    node.classList.remove("is-warning");
    void node.offsetWidth;
    node.classList.add("is-warning");
    setTimeout(() => node.classList.remove("is-warning"), 700);
  }

  function requireAudience() {
    if (hasAudience()) return true;
    showToast("请先选择可见对象：所有人可见，或点选指定设备", "error");
    pulseElement(els.targetBar);
    return false;
  }

  function audienceCard({ title, meta, icon, tone, checked, onclick, offline, all }) {
    return h(
      "button",
      {
        class: `device-card audience-option${all ? " audience-all" : ""}${offline ? " is-offline" : ""}`,
        type: "button",
        "aria-pressed": checked ? "true" : "false",
        title: offline ? "该设备当前离线，仍可保留或移除可见权限" : "点击选中或取消",
        onclick,
      },
      h("span", { class: `device-avatar tone-${tone}`, "aria-hidden": "true" }, iconEl(icon)),
      h(
        "span",
        { class: "device-info" },
        h("span", { class: "device-name" }, h("span", { class: "device-name-text", text: title })),
        h("span", { class: "device-meta", text: meta, title: meta })
      ),
      h("span", { class: "device-select", "aria-hidden": "true" }, iconEl("check"))
    );
  }

  function renderDevices() {
    els.deviceGrid.replaceChildren();
    if (state.self) {
      const self = state.self;
      els.deviceGrid.append(
        h(
          "div",
          { class: "own-card" },
          h("span", { class: `device-avatar tone-${toneFor(self.id)}` }, iconEl(deviceIconName(self.kind))),
          h(
            "span",
            { class: "device-info" },
            h("span", { class: "device-name" }, h("span", { class: "device-name-text", text: self.name }), h("span", { class: "mini-tag", text: "本机" })),
            h("span", { class: "device-meta" }, h("span", { class: "status-dot", "aria-hidden": "true" }), `${platformLabel(self.platform, self.kind)} · 在线`)
          ),
          h("button", { class: "own-edit", type: "button", title: "修改本机名称", "aria-label": "修改本机名称", onclick: openRename }, iconEl("pencil"))
        )
      );
    }
    els.deviceGrid.append(
      audienceCard({
        title: "所有人可见",
        meta: "包括之后加入的设备",
        icon: "users",
        tone: 2,
        checked: state.audienceMode === "all",
        all: true,
        onclick: toggleAllAudience,
      })
    );
    for (const device of state.devices) {
      els.deviceGrid.append(
        audienceCard({
          title: device.name,
          meta: `${platformLabel(device.platform, device.kind)} · 在线`,
          icon: deviceIconName(device.kind),
          tone: toneFor(device.id),
          checked: state.audienceMode === "selected" && state.selectedRecipients.has(device.id),
          onclick: () => toggleDeviceAudience(device.id),
        })
      );
    }
    els.deviceEmpty.hidden = state.devices.length > 0 || !state.self;
    els.deviceCount.textContent = state.self ? `${state.devices.length + 1} 台在线` : "…";
  }

  function toggleAllAudience() {
    if (state.uploading) { showToast("正在创建分享，请等待完成或先停止", "info"); return; }
    state.audienceTouched = true;
    if (state.audienceMode === "all") {
      state.audienceMode = "none";
      state.selectedRecipients = new Set();
    } else {
      state.audienceMode = "all";
      state.selectedRecipients = new Set();
    }
    renderDevices();
    renderTargetBar();
    renderQueue();
  }

  function toggleDeviceAudience(deviceId) {
    if (state.uploading) { showToast("正在创建分享，请等待完成或先停止", "info"); return; }
    state.audienceTouched = true;
    if (state.audienceMode !== "selected") {
      state.audienceMode = "selected";
      state.selectedRecipients = new Set([deviceId]);
    } else if (state.selectedRecipients.has(deviceId)) {
      state.selectedRecipients.delete(deviceId);
      if (!state.selectedRecipients.size) state.audienceMode = "none";
    } else {
      state.selectedRecipients.add(deviceId);
    }
    renderDevices();
    renderTargetBar();
    renderQueue();
  }

  function renderTargetBar() {
    els.targetBar.classList.toggle("has-target", hasAudience());
    els.targetBar.classList.toggle("is-empty", !hasAudience());
    els.targetContent.replaceChildren();
    if (state.audienceMode === "all") {
      els.targetContent.append(
        h("span", { class: "target-name", text: "所有人可见" }),
        h("span", { class: "target-meta", text: "包括之后加入的设备" })
      );
    } else if (state.audienceMode === "selected" && state.selectedRecipients.size) {
      const names = state.devices.filter((d) => state.selectedRecipients.has(d.id)).map((d) => d.name);
      els.targetContent.append(
        h("span", { class: "target-name", text: `已选 ${state.selectedRecipients.size} 台设备` }),
        h("span", { class: "target-meta", text: names.join("、") })
      );
    } else {
      els.targetContent.append(h("span", { class: "target-placeholder", text: "请选择“所有人可见”，或点选指定设备" }));
    }
  }

  // -------------------------------------------------------------- queue + plan
  function clientZipLimit() {
    if (CLIENT_ZIP_LIMIT_OVERRIDE) return CLIENT_ZIP_LIMIT_OVERRIDE;
    return state.detected.kind === "phone" ? CLIENT_ZIP_LIMIT_PHONE : CLIENT_ZIP_LIMIT_DESKTOP;
  }

  function canUseClientZip(compress) {
    try {
      if (typeof Blob !== "function" || typeof ReadableStream !== "function" || typeof TextEncoder !== "function" || typeof BigInt !== "function") return false;
      if (compress) {
        if (typeof CompressionStream !== "function") return false;
        new CompressionStream("deflate-raw");
      }
      return true;
    } catch (error) {
      return false;
    }
  }

  function canUseCompression() {
    try { return typeof CompressionStream === "function" && !!new CompressionStream("deflate-raw"); } catch (error) { return false; }
  }

  function loadClientZip() {
    if (!clientZipModulePromise) clientZipModulePromise = import("/assets/client-zip.js");
    return clientZipModulePromise;
  }

  function baseWithoutExt(name) {
    const base = String(name || "").split("/").pop() || "文件";
    const dot = base.lastIndexOf(".");
    return dot > 0 ? base.slice(0, dot) : base;
  }

  function chooseZipName(items) {
    if (!items.length) return "分享文件.zip";
    const safe = (text) => String(text).replace(/[\\/:*?"<>|\x00-\x1f]/g, "_").trim().slice(0, 90) || "分享文件";
    const roots = new Set(items.map((item) => (item.path || item.name).split("/")[0]));
    if (roots.size === 1) {
      const root = [...roots][0];
      if (items.length === 1 && root === items[0].name) return `${safe(baseWithoutExt(root))}.zip`;
      return `${safe(root)}.zip`;
    }
    return `${safe(baseWithoutExt(items[0].name))}等${items.length}个文件.zip`;
  }

  function computePlan() {
    const items = state.queue;
    const count = items.length;
    const rawTotal = items.reduce((sum, item) => sum + item.size, 0);
    const hasFolder = items.some((item) => item.fromFolder);
    const zip = count > 0 && (state.zipTouched ? state.zipEnabled : hasFolder);
    const touchedCompress = state.compressTouched ? state.compressEnabled : null;
    let clientZip = false;
    let compress = false;
    let packagerKind = state.host.kind;
    if (zip) {
      const clientDefault = touchedCompress !== null ? touchedCompress : state.detected.kind !== "phone";
      clientZip = !state.forceHostZip && rawTotal <= clientZipLimit() && count <= 2000 && canUseClientZip(clientDefault);
      packagerKind = clientZip ? state.detected.kind : state.host.kind;
      compress = touchedCompress !== null ? touchedCompress : packagerKind !== "phone";
    }
    const hostZip = zip && !clientZip;
    const serverCompress = hostZip && compress;
    const overhead = hostZip ? ZIP_OVERHEAD_PER_FILE * count + ZIP_OVERHEAD_BASE : 0;
    const available = Math.max(0, Number(state.cache.availableBytes) || 0);
    let maxUpload = available;
    let maxUploadReason = "可使用当前全部可用缓存";
    if (zip && clientZip) {
      maxUpload = null;
    } else if (hostZip) {
      maxUpload = Math.max(0, Math.floor((available - overhead) / 2));
      maxUploadReason = serverCompress
        ? "服务器压缩需同时保留原始文件与压缩结果，最多使用可用缓存的一半，并预留 ZIP 头开销"
        : "主机打包需同时保留原始文件与打包结果，需预留两倍上传空间及 ZIP 头开销";
    }
    const fits = maxUpload === null || rawTotal <= maxUpload;
    return { zip, clientZip, hostZip, serverCompress, packager: zip ? (clientZip ? "client" : "host") : null, packagerKind, compress, rawTotal, count, overhead, available, maxUpload, maxUploadReason, fits, zipName: chooseZipName(items) };
  }

  function syncShareOptionControls(plan) {
    els.zipToggle.checked = plan.zip;
    els.compressSelect.value = plan.compress ? "compress" : "store";
    els.expirySelect.value = state.expirySeconds;
    els.quotaMode.value = state.quotaMode;
    if (els.quotaInput.value !== String(state.quotaValue)) els.quotaInput.value = String(state.quotaValue);
    els.quotaInput.hidden = state.quotaMode !== "limited";
    els.compressField.hidden = !plan.zip;
    els.zipToggle.disabled = state.uploading;
    els.compressSelect.disabled = state.uploading;
    els.expirySelect.disabled = state.uploading;
    els.quotaMode.disabled = state.uploading;
    els.quotaInput.disabled = state.uploading;

    if (!plan.zip) {
      els.zipHint.textContent = "文件夹默认打包，可随时切换";
    } else if (plan.clientZip) {
      els.zipHint.textContent = `由本机${plan.compress ? "压缩" : "打包"}后上传（小文件在本机打包）`;
    } else {
      els.zipHint.textContent = `由主机${plan.compress ? "压缩" : "打包"}（超过本机打包上限 ${formatBytes(clientZipLimit())}，或当前浏览器不支持本机打包）`;
    }
    els.cacheHint.classList.remove("is-error");
    if (!state.queue.length) {
      els.cacheHint.textContent = `缓存可用 ${formatBytes(plan.available)} / 上限 ${formatBytes(state.cache.limitBytes)}`;
    } else if (plan.zip && plan.clientZip) {
      els.cacheHint.textContent = `本机打包后上传，ZIP 生成后按实际大小校验缓存；当前可用 ${formatBytes(plan.available)}`;
    } else if (!plan.fits) {
      els.cacheHint.classList.add("is-error");
      els.cacheHint.textContent = `文件过大：本次需上传 ${formatBytes(plan.rawTotal)}，当前最多可上传 ${formatBytes(plan.maxUpload)}（${plan.maxUploadReason}）`;
    } else {
      els.cacheHint.textContent = `本次需上传 ${formatBytes(plan.rawTotal)}，最多可上传 ${formatBytes(plan.maxUpload)}（${plan.maxUploadReason}）`;
    }
  }

  function readQuotaFromUi() {
    if (state.quotaMode !== "limited") return 0;
    const value = Number(els.quotaInput.value);
    if (!Number.isInteger(value) || value < 1 || value > 100000) {
      showToast("最大下载次数必须是 1 到 100000 之间的整数", "error");
      els.quotaInput.focus();
      return null;
    }
    state.quotaValue = value;
    return value;
  }

  function queueTotals() {
    let totalBytes = 0;
    let uploadedBytes = 0;
    let pendingCount = 0;
    let doneCount = 0;
    for (const item of state.queue) {
      if (item.status !== "error") totalBytes += item.size;
      if (item.status === "done") { uploadedBytes += item.size; doneCount += 1; }
      else if (item.status === "uploading") uploadedBytes += item.loaded;
      if (item.status === "ready" || item.status === "error" || item.status === "uploading" || item.status === "done") pendingCount += 1;
    }
    return { totalBytes, uploadedBytes, pendingCount, doneCount };
  }

  function makeQueueItem(item, plan) {
    const phase = state.phase;
    const busy = state.uploading;
    const packaging = busy && phase === "packaging";
    const clientZipUploading = busy && state.clientZipUpload;
    const finalizing = busy && phase === "finalizing";
    const rawUploading = busy && phase === "uploading" && !clientZipUploading;

    let meta = formatBytes(item.size);
    if (packaging) meta = "本机打包中…";
    else if (clientZipUploading) meta = "随 ZIP 上传中…";
    else if (finalizing) meta = plan.hostZip ? "主机打包中…" : "完成中…";
    else if (rawUploading && item.status === "uploading") meta = `${formatBytes(item.loaded)} / ${formatBytes(item.size)}`;

    const percent = item.size > 0 ? Math.min(100, Math.floor((item.loaded / item.size) * 100)) : item.status === "done" ? 100 : 0;
    const row = h("div", { class: `queue-item status-${item.status}`, dataset: { key: item.key } });
    row.append(fileBadge(item.name));
    const info = h("div", { class: "qi-info" }, h("div", { class: "qi-top" }, h("span", { class: "qi-name", text: item.path || item.name, title: item.path || item.name }), h("span", { class: "qi-meta", text: meta })));
    const showBar = rawUploading && item.status === "uploading";
    if (showBar) info.append(h("div", { class: "qi-bar" }, h("span", { style: `width:${percent}%` })));
    if (item.status === "error" && item.error && !busy) info.append(h("div", { class: "qi-error", text: item.error, title: item.error }));
    row.append(info);

    const stateBox = h("div", { class: "qi-state" });
    if (!busy) {
      if (item.status === "done") stateBox.append(h("span", { class: "qi-icon done" }, iconEl("check")));
      else if (item.status === "error") stateBox.append(h("span", { class: "qi-icon error" }, iconEl("x")));
      stateBox.append(h("button", { class: "qi-remove", type: "button", title: "从列表移除", "aria-label": "从列表移除", onclick: () => removeQueueItem(item.key) }, iconEl("x")));
    } else if (finalizing) {
      if (item.status === "done") stateBox.append(h("span", { class: "qi-icon done" }, iconEl("check")));
    } else if (packaging || clientZipUploading) {
      stateBox.append(item.status === "done" ? h("span", { class: "qi-icon done" }, iconEl("check")) : h("span", { class: "qi-spinner", "aria-hidden": "true" }));
    } else if (rawUploading) {
      if (item.status === "uploading") stateBox.append(h("span", { class: "qi-percent", text: `${percent}%` }));
      else if (item.status === "done") stateBox.append(h("span", { class: "qi-icon done" }, iconEl("check")));
    }
    row.append(stateBox);
    return row;
  }

  function updateQueueProgress(currentItem) {
    const phase = state.phase;
    let ratio = 0;
    if (phase === "packaging") {
      ratio = Math.min(0.99, state.packedRatio || 0);
      els.queueProgressFill.style.width = `${ratio * 100}%`;
      els.queuePercent.textContent = `已打包 ${formatBytes(state.packedBytes)}`;
      return;
    }
    if (phase === "finalizing") {
      els.queueProgressFill.style.width = "100%";
      els.queuePercent.textContent = "";
      return;
    }
    if (state.clientZipUpload) {
      ratio = state.blobSize > 0 ? Math.min(1, state.blobLoaded / state.blobSize) : 0;
      els.queueProgressFill.style.width = `${ratio * 100}%`;
      els.queuePercent.textContent = `${Math.round(ratio * 100)}%`;
      return;
    }
    const totals = queueTotals();
    ratio = totals.totalBytes > 0 ? Math.min(1, totals.uploadedBytes / totals.totalBytes) : 0;
    els.queueProgressFill.style.width = `${ratio * 100}%`;
    els.queuePercent.textContent = `${Math.round(ratio * 100)}%`;
    if (currentItem) {
      const row = els.queueList.querySelector(`.queue-item[data-key="${currentItem.key}"]`);
      if (row) {
        const p = currentItem.size > 0 ? Math.min(100, Math.floor((currentItem.loaded / currentItem.size) * 100)) : 100;
        const fill = row.querySelector(".qi-bar > span");
        if (fill) fill.style.width = `${p}%`;
        const percentEl = row.querySelector(".qi-percent");
        if (percentEl) percentEl.textContent = `${p}%`;
        const metaEl = row.querySelector(".qi-meta");
        if (metaEl) metaEl.textContent = `${formatBytes(currentItem.loaded)} / ${formatBytes(currentItem.size)}`;
      }
    }
  }

  function renderQueue() {
    renderFolderHint();
    const items = state.queue;
    const plan = computePlan();
    const busy = state.uploading;
    els.queue.hidden = items.length === 0;
    els.shareOptions.hidden = items.length === 0;
    els.clearQueueBtn.hidden = items.length === 0 || busy;
    if (!items.length) {
      els.queueList.replaceChildren();
      els.queueProgress.hidden = true;
      els.queuePercent.textContent = "";
      return;
    }
    syncShareOptionControls(plan);

    let summary = `${items.length} 个文件 · 共 ${formatBytes(plan.rawTotal)}`;
    let percentText = "";
    if (busy) {
      if (state.phase === "packaging") summary = "正在本机打包…";
      else if (state.phase === "finalizing") summary = plan.hostZip ? "主机正在打包…" : "正在完成分享…";
      else if (state.clientZipUpload) summary = "正在上传 ZIP…";
      else summary = `正在上传 ${state.uploadDone}/${state.uploadTotal}`;
    }
    els.queueSummary.textContent = summary;

    const fragment = document.createDocumentFragment();
    for (const item of items) fragment.append(makeQueueItem(item, plan));
    els.queueList.replaceChildren(fragment);
    els.queueProgress.hidden = !busy;
    if (busy) updateQueueProgress(null);
    else { els.queueProgressFill.style.width = "0%"; els.queuePercent.textContent = percentText; }

    const pending = items.filter((item) => item.status !== "done").length;
    els.sendBtn.disabled = busy || pending === 0 || !hasAudience() || !plan.fits;
    if (busy) els.sendBtn.textContent = state.phase === "packaging" ? "打包中…" : state.phase === "finalizing" ? "处理中…" : "发送中…";
    else if (pending === 0) els.sendBtn.textContent = "已全部发送";
    else if (!hasAudience()) els.sendBtn.textContent = "请选择可见对象";
    else if (!plan.fits) els.sendBtn.textContent = "文件过大";
    else els.sendBtn.textContent = `创建分享 · ${pending} 个文件`;
    const showCancel = busy && state.phase !== "finalizing";
    els.cancelBtn.hidden = !showCancel;
    els.cancelBtn.disabled = state.cancelRequested;
    els.cancelBtn.textContent = state.cancelRequested ? "正在停止…" : state.phase === "packaging" ? "停止打包" : "停止发送";
  }

  function enqueueFiles(entries) {
    if (!entries || !entries.length) return;
    if (state.uploading) { showToast("正在创建分享，请等待完成或先停止", "info"); return; }
    if (!requireAudience()) return;
    state.queue = state.queue.filter((item) => item.status !== "error");
    const usedPaths = new Set(state.queue.map((item) => item.path));
    let added = 0;
    let skipped = 0;
    for (const entry of entries) {
      const file = entry.file;
      if (state.queue.length >= MAX_QUEUE_FILES) { skipped += 1; continue; }
      if (file.size > state.limits.maxFileBytes) { skipped += 1; continue; }
      let path = entry.path || file.webkitRelativePath || file.name || "未命名文件";
      if (state.queue.some((item) => item.path === path && item.size === file.size && item.file.lastModified === file.lastModified)) continue;
      if (usedPaths.has(path)) path = uniqueLocalPath(path, usedPaths);
      usedPaths.add(path);
      state.queue.push({ key: `q-${++state.queueSeq}`, file, name: file.name || "未命名文件", path, size: file.size, fromFolder: Boolean(entry.fromFolder), status: "ready", loaded: 0, error: null });
      added += 1;
    }
    if (skipped > 0) showToast(`${skipped} 个文件未加入：超过 ${MAX_QUEUE_FILES} 个文件上限，或单个文件超过 ${formatBytes(state.limits.maxFileBytes)}`, "error");
    if (added > 0) renderQueue();
  }

  function uniqueLocalPath(base, used) {
    const slash = base.lastIndexOf("/");
    const directoryPrefix = slash >= 0 ? base.slice(0, slash + 1) : "";
    const name = base.slice(slash + 1);
    const dot = name.lastIndexOf(".");
    const stem = dot > 0 ? name.slice(0, dot) : name;
    const ext = dot > 0 ? name.slice(dot) : "";
    let index = 2;
    while (true) {
      const candidate = `${directoryPrefix}${stem} (${index})${ext}`;
      if (!used.has(candidate)) return candidate;
      index += 1;
    }
  }

  function removeQueueItem(key) {
    if (state.uploading) return;
    state.queue = state.queue.filter((item) => item.key !== key);
    renderQueue();
  }

  function clearQueue() {
    if (state.uploading) return;
    state.queue = [];
    state.zipTouched = false;
    state.zipEnabled = false;
    state.compressTouched = false;
    state.compressEnabled = false;
    state.forceHostZip = false;
    renderQueue();
  }

  function setUploadingUI(uploading) {
    els.dropzone.classList.toggle("is-busy", uploading);
    els.dropzone.setAttribute("aria-disabled", uploading ? "true" : "false");
    els.pickFilesBtn.disabled = uploading;
    els.pickFolderBtn.disabled = uploading;
    els.fileInput.disabled = uploading;
    els.folderInput.disabled = uploading;
  }

  function chooseFiles(input) {
    if (state.uploading) return;
    if (!requireAudience()) return;
    if (input === els.folderInput && !("webkitdirectory" in els.folderInput)) { showToast("当前浏览器不支持选择文件夹，请改用拖拽文件夹或选择文件", "error"); return; }
    input.click();
  }

  function readDirectoryEntries(reader) {
    return new Promise((resolve, reject) => {
      const all = [];
      const readBatch = () => reader.readEntries((batch) => { if (!batch.length) resolve(all); else { all.push(...batch); readBatch(); } }, reject);
      readBatch();
    });
  }

  async function entriesToFiles(entries) {
    const collected = [];
    let failed = 0;
    const walk = async (entry, prefix, inFolder) => {
      try {
        if (entry.isFile) {
          const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
          collected.push({ file, path: prefix ? `${prefix}/${entry.name}` : entry.name, fromFolder: inFolder });
        } else if (entry.isDirectory) {
          const dirPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
          const children = await readDirectoryEntries(entry.createReader());
          for (const child of children) await walk(child, dirPrefix, true);
        }
      } catch (error) { failed += 1; }
    };
    for (const entry of entries) await walk(entry, "", false);
    if (failed > 0) showToast(`有 ${failed} 项内容无法读取，已跳过`, "error");
    return collected;
  }

  function handleDrop(event) {
    if (state.uploading) return;
    if (!requireAudience()) return;
    const dataTransfer = event.dataTransfer;
    if (!dataTransfer) return;
    const entries = [];
    for (const item of Array.from(dataTransfer.items || [])) {
      if (item.kind !== "file") continue;
      const entry = typeof item.webkitGetAsEntry === "function" ? item.webkitGetAsEntry() : null;
      if (entry) entries.push(entry);
    }
    if (entries.length) {
      entriesToFiles(entries).then((files) => enqueueFiles(files)).catch(() => showToast("读取拖入的内容失败，请改用按钮选择文件", "error"));
    } else if (dataTransfer.files && dataTransfer.files.length) {
      enqueueFiles(Array.from(dataTransfer.files).map((file) => ({ file, path: file.name, fromFolder: false })));
    }
  }

  // -------------------------------------------------------------- uploading
  function abortError() { const error = new Error("已取消"); error.name = "AbortError"; return error; }

  function uploadShareFile(shareId, name, path, blob, contentType) {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      state.currentXhr = xhr;
      const params = new URLSearchParams({ name, path });
      xhr.open("POST", `/api/shares/${encodeURIComponent(shareId)}/files?${params.toString()}`, true);
      xhr.setRequestHeader("X-Client-Id", state.creds.id);
      xhr.setRequestHeader("X-Client-Token", state.creds.token);
      xhr.setRequestHeader("Content-Type", contentType || blob.type || "application/octet-stream");
      xhr.upload.onprogress = (event) => {
        if (!event.lengthComputable || state.currentXhr !== xhr) return;
        if (state.clientZipUpload) {
          state.blobLoaded = Math.min(state.blobSize, event.loaded);
          updateQueueProgress(null);
        } else {
          const item = state.queue.find((entry) => entry.key === state.activeItemKey);
          if (item) { item.loaded = Math.min(item.size, event.loaded); updateQueueProgress(item); }
        }
      };
      xhr.onload = () => {
        if (state.currentXhr === xhr) state.currentXhr = null;
        const data = safeParse(xhr.responseText);
        if (xhr.status >= 200 && xhr.status < 300) { resolve(data); return; }
        if (xhr.status === 401) state.authLostDuringUpload = true;
        reject(new Error((data && data.error) || (xhr.status === 0 ? "网络中断，请确认设备仍在同一 Wi-Fi 下" : `上传失败 (${xhr.status})`)));
      };
      xhr.onerror = () => {
        if (state.currentXhr === xhr) state.currentXhr = null;
        reject(new Error("网络中断，请确认设备仍在同一 Wi-Fi 下"));
      };
      xhr.onabort = () => {
        if (state.currentXhr === xhr) state.currentXhr = null;
        reject(abortError());
      };
      xhr.send(blob);
    });
  }

  async function makeLocalZip(plan, items) {
    const module = await loadClientZip();
    if (!module || typeof module.makeZip !== "function") throw new Error("本机打包组件不可用");
    const entries = items.map((item) => ({ name: item.path || item.name, input: item.file, lastModified: item.file.lastModified || Date.now() }));
    const stream = module.makeZip(entries, { compress: Boolean(plan.compress) });
    const reader = stream.getReader();
    state.zipReader = reader;
    const chunks = [];
    let packed = 0;
    try {
      while (true) {
        if (state.cancelRequested) { try { await reader.cancel(); } catch (error) { /* ignore */ } throw abortError(); }
        let step;
        try { step = await reader.read(); }
        catch (error) { if (state.cancelRequested) throw abortError(); throw error; }
        if (step.done) break;
        if (step.value && step.value.byteLength) {
          chunks.push(step.value);
          packed += step.value.byteLength;
          state.packedBytes = packed;
          state.packedRatio = Math.min(1, packed / Math.max(1, plan.rawTotal));
          updateQueueProgress(null);
        }
      }
      if (state.cancelRequested) throw abortError();
      return new Blob(chunks, { type: "application/zip" });
    } finally {
      state.zipReader = null;
      try { reader.releaseLock(); } catch (error) { /* ignore */ }
    }
  }

  function basePayload(plan) {
    return {
      ...audiencePayload(),
      mode: plan.zip ? "zip" : "files",
      packager: plan.zip ? plan.packager : null,
      compress: Boolean(plan.compress),
      uploadBytes: plan.clientZip ? plan.actualUploadBytes : plan.rawTotal,
      fileCount: plan.count,
      zipName: plan.zip ? plan.zipName : undefined,
      expiresInSeconds: state.expirySeconds === "until_shutdown" ? null : Number(state.expirySeconds),
      maxDownloads: state.quotaMode === "limited" ? state.quotaValue : 0,
    };
  }

  function readExpiryValue(select) {
    return select.value === "keep" ? "keep" : select.value;
  }

  async function startShare() {
    if (state.uploading) return;
    if (!requireAudience()) return;
    if (!state.queue.length) return;
    const maxDownloads = readQuotaFromUi();
    if (maxDownloads === null) return;
    let plan = computePlan();
    if (!plan.clientZip && !plan.fits) {
      showToast(`文件过大：本次需上传 ${formatBytes(plan.rawTotal)}，超过当前可上传上限 ${formatBytes(plan.maxUpload)}`, "error");
      renderQueue();
      return;
    }
    const items = state.queue.slice();
    for (const item of items) { item.status = "ready"; item.error = null; item.loaded = 0; }
    state.uploading = true;
    state.cancelRequested = false;
    state.authLostDuringUpload = false;
    state.clientZipUpload = false;
    state.forceHostZip = false;
    state.uploadDone = 0;
    state.uploadTotal = items.length;
    state.uploadDoneBytes = 0;
    state.uploadTotalBytes = plan.rawTotal;
    state.packedBytes = 0;
    state.packedRatio = 0;
    state.blobLoaded = 0;
    state.blobSize = 0;
    state.activeItemKey = null;
    state.currentShareId = null;
    state.phase = plan.clientZip ? "packaging" : "uploading";
    setUploadingUI(true);
    renderQueue();

    let draftId = null;
    let succeeded = false;
    let cancelled = false;
    let errorMessage = "";
    let failedKey = null;
    let result = null;
    let activePlan = plan;

    try {
      if (plan.clientZip) {
        let module = null;
        try { module = await loadClientZip(); } catch (error) { module = null; }
        if (!module || typeof module.makeZip !== "function") {
          if (state.cancelRequested) throw abortError();
          state.forceHostZip = true;
          plan = computePlan();
          activePlan = plan;
          if (!plan.fits) throw new Error(`文件过大：本次需上传 ${formatBytes(plan.rawTotal)}，超过当前可上传上限 ${formatBytes(plan.maxUpload)}`);
        }
        if (plan.clientZip) {
          const blob = await makeLocalZip(plan, items);
          if (state.cancelRequested) throw abortError();
          plan.actualUploadBytes = blob.size;
          activePlan = plan;
          const clientBody = basePayload(plan);
          clientBody.manifest = items.map((item) => ({ name: item.name, path: item.path, size: item.size }));
          const draft = await api("/api/shares", { method: "POST", body: clientBody });
          draftId = draft.share.id;
          state.currentShareId = draftId;
          applyCache(draft);
          upsertMine(draft.share);
          syncShareOptionControls(plan);
          renderTransfers();
          state.phase = "uploading";
          state.clientZipUpload = true;
          state.blobSize = blob.size;
          state.blobLoaded = 0;
          state.uploadDone = 0;
          state.uploadTotal = 1;
          state.uploadDoneBytes = 0;
          state.uploadTotalBytes = blob.size;
          for (const item of items) item.status = "uploading";
          renderQueue();
          await uploadShareFile(draftId, plan.zipName, plan.zipName, blob, "application/zip");
          if (state.cancelRequested) throw abortError();
          state.clientZipUpload = false;
          state.phase = "finalizing";
          renderQueue();
          result = await api(`/api/shares/${encodeURIComponent(draftId)}/complete`, { method: "POST", body: {} });
          for (const item of items) { item.status = "done"; item.loaded = item.size; }
          draftId = null;
          succeeded = true;
        }
      }
      if (!plan.clientZip && !succeeded) {
        state.phase = "uploading";
        state.clientZipUpload = false;
        state.uploadTotal = items.length;
        state.uploadTotalBytes = plan.rawTotal;
        state.uploadDone = 0;
        state.uploadDoneBytes = 0;
        const draft = await api("/api/shares", { method: "POST", body: basePayload(plan) });
        draftId = draft.share.id;
        state.currentShareId = draftId;
        applyCache(draft);
        upsertMine(draft.share);
        renderTransfers();
        renderQueue();
        for (const item of items) {
          if (state.cancelRequested) throw abortError();
          state.activeItemKey = item.key;
          item.status = "uploading";
          item.loaded = 0;
          renderQueue();
          await uploadShareFile(draftId, item.name, item.path, item.file, item.file.type || "application/octet-stream");
          item.status = "done";
          item.loaded = item.size;
          state.uploadDone += 1;
          state.uploadDoneBytes += item.size;
          state.activeItemKey = null;
          renderQueue();
        }
        if (state.cancelRequested) throw abortError();
        state.phase = "finalizing";
        renderQueue();
        result = await api(`/api/shares/${encodeURIComponent(draftId)}/complete`, { method: "POST", body: {} });
        draftId = null;
        succeeded = true;
      }
    } catch (error) {
      cancelled = state.cancelRequested || (error && error.name === "AbortError");
      errorMessage = (error && error.message) || "创建分享失败";
      failedKey = state.activeItemKey;
      if (draftId) {
        const cleanupId = draftId;
        draftId = null;
        cleanupDraft(cleanupId);
        state.mine = state.mine.filter((share) => share.id !== cleanupId);
      }
    }

    const wasCancelled = cancelled;
    const lostAuth = state.authLostDuringUpload;
    state.uploading = false;
    state.phase = null;
    state.clientZipUpload = false;
    state.cancelRequested = false;
    state.currentXhr = null;
    state.zipReader = null;
    state.forceHostZip = false;
    state.activeItemKey = null;
    state.currentShareId = null;
    setUploadingUI(false);

    if (succeeded && result) {
      finishShareSuccess(result, items, activePlan);
    } else {
      for (const item of items) {
        item.loaded = 0;
        if (wasCancelled || item.status === "done" || item.status === "uploading") {
          item.status = "ready";
          item.error = null;
        } else if (item.status === "error") {
          item.error = item.error || errorMessage;
        }
      }
      if (!wasCancelled && failedKey) {
        const failedItem = items.find((item) => item.key === failedKey) || items.find((item) => item.status === "ready");
        if (failedItem) { failedItem.status = "error"; failedItem.error = errorMessage; }
      }
      renderQueue();
      renderTransfers();
      if (wasCancelled) showToast("已停止，未创建分享", "info");
      else showToast(`创建分享失败：${errorMessage}`, "error");
      if (lostAuth) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
    }
  }

  function cleanupDraft(shareId) {
    api(`/api/shares/${encodeURIComponent(shareId)}`, { method: "DELETE" }).then((data) => { applyCache(data); renderQueue(); }).catch(() => {});
  }

  function cancelUpload() {
    if (!state.uploading || state.cancelRequested || state.phase === "finalizing") return;
    state.cancelRequested = true;
    els.cancelBtn.disabled = true;
    els.cancelBtn.textContent = "正在停止…";
    if (state.zipReader) { try { state.zipReader.cancel().catch(() => {}); } catch (error) { /* ignore */ } }
    if (state.currentXhr) { try { state.currentXhr.abort(); } catch (error) { /* ignore */ } }
  }

  function finishShareSuccess(result, items, plan) {
    for (const item of items) { item.status = "done"; item.loaded = item.size; }
    applyCache(result);
    if (result.share) upsertMine(result.share);
    state.queue = [];
    state.zipTouched = false;
    state.zipEnabled = false;
    state.compressTouched = false;
    state.compressEnabled = false;
    state.forceHostZip = false;
    state.quotaMode = "unlimited";
    state.quotaValue = 1;
    els.quotaMode.value = "unlimited";
    els.quotaInput.value = "1";
    state.tab = "mine";
    state.unseenReceived = 0;
    resetAudienceDefaults();
    renderAll();
    const target = result.share && result.share.visibility === "all" ? "所有人可见" : `已选 ${(result.share && result.share.recipientIds || []).length} 台设备`;
    showToast(`分享已创建，可见对象：${target}`, "success");
  }

  // ------------------------------------------------------------- share render
  function upsertMine(share) {
    if (!share || !share.id) return;
    const index = state.mine.findIndex((item) => item.id === share.id);
    if (index >= 0) state.mine[index] = { ...state.mine[index], ...share };
    else state.mine.unshift(share);
    state.mine.sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
  }
  function upsertReceived(share) {
    if (!share || !share.id) return;
    const index = state.received.findIndex((item) => item.id === share.id);
    if (index >= 0) state.received[index] = { ...state.received[index], ...share };
    else state.received.unshift(share);
    state.received.sort((a, b) => (b.createdAt || 0) - (a.createdAt || 0));
  }

  function expiryRemainingText(expiresAt) {
    if (expiresAt === null || expiresAt === undefined) return "直到服务器关闭";
    const ms = Number(expiresAt) - nowServer();
    if (ms <= 0) return "已到期";
    const seconds = Math.ceil(ms / 1000);
    if (seconds < 60) return `${seconds} 秒后到期`;
    if (seconds < 3600) return `${Math.ceil(seconds / 60)} 分钟后到期`;
    if (seconds < 86400) return `${Math.ceil(seconds / 3600)} 小时后到期`;
    return `${Math.ceil(seconds / 86400)} 天后到期`;
  }

  function expiryNode(share) {
    if (share.expiresAt === null || share.expiresAt === undefined) return h("span", { class: "fact expiry-clock" }, iconEl("clock"), "直到服务器关闭");
    const text = h("span", { text: expiryRemainingText(share.expiresAt) });
    if (Number(share.expiresAt) - nowServer() <= 0) text.textContent = "已到期";
    text.dataset.expiresAt = String(share.expiresAt);
    return h("span", { class: "fact expiry-clock" }, iconEl("clock"), text);
  }

  function tickCountdowns() {
    document.querySelectorAll(".expiry-clock").forEach((node) => {
      const holder = node.querySelector("[data-expires-at]");
      if (!holder) return;
      holder.textContent = expiryRemainingText(Number(holder.dataset.expiresAt));
    });
  }

  function downloadsLabel(share, view) {
    if (view === "received") {
      if (!share.maxDownloads) return "不限次下载";
      const remaining = share.remainingDownloads === null || share.remainingDownloads === undefined ? Math.max(0, share.maxDownloads - share.downloadCount) : share.remainingDownloads;
      return `还可下载 ${remaining} 次`;
    }
    if (!share.maxDownloads) return `已下载 ${share.downloadCount || 0} 次 · 不限次`;
    return `已下载 ${share.downloadCount || 0} 次 / 最多 ${share.maxDownloads} 次`;
  }

  function packagingLabel(share) {
    if (share.mode !== "zip") return "逐个文件下载";
    const who = share.packager === "client" ? "本机打包" : "主机打包";
    return `ZIP · ${who} · ${share.compressed ? "已压缩" : "未压缩"}`;
  }

  function authQuery() {
    return `client=${encodeURIComponent(state.creds.id)}&token=${encodeURIComponent(state.creds.token)}`;
  }
  function zipDownloadUrl(share) { return `/api/shares/${encodeURIComponent(share.id)}/download?${authQuery()}`; }
  function fileDownloadUrl(share, fileId) { return `/api/shares/${encodeURIComponent(share.id)}/files/${encodeURIComponent(fileId)}/download?${authQuery()}`; }

  function makeFileNames(files, limit = 0) {
    const list = h("div", { class: "share-file-names" });
    const shown = limit > 0 ? files.slice(0, limit) : files;
    for (const file of shown) list.append(h("div", { class: "share-file-name", title: file.path || file.name, text: file.path || file.name }));
    if (limit > 0 && files.length > limit) list.append(h("div", { class: "share-file-more", text: `… 以及另外 ${files.length - limit} 个文件` }));
    return list;
  }

  function makeEmptyState(mode) {
    const received = mode === "received";
    return h(
      "div",
      { class: "empty-state" },
      h("div", { class: "empty-art", "aria-hidden": "true" }, iconEl(received ? "inbox" : "send")),
      h("h3", { text: received ? "还没有收到分享" : "还没有创建分享" }),
      h("p", { text: received ? "当有人选中你并创建分享后，文件会出现在这里。你只需要点下载，ZIP 与否由分享者决定。" : "先选择可见对象，再添加文件或文件夹。创建成功后，可以在这里查看下载次数、有效期，并随时编辑或停止分享。" })
    );
  }

  function factNode(iconName, text) {
    return h("span", { class: "fact" }, iconEl(iconName), text);
  }

  function makeReceivedShare(share) {
    const zip = share.mode === "zip";
    const files = Array.isArray(share.files) ? share.files : [];
    const head = h(
      "div",
      { class: "batch-head" },
      h("span", { class: `batch-avatar tone-${toneFor(share.owner)}`, text: firstChar(share.ownerName) }),
      h(
        "div",
        { class: "batch-info" },
        h("div", { class: "batch-title", text: `来自 ${share.ownerName}`, title: share.ownerName }),
        h("div", { class: "batch-meta", text: `${zip ? "ZIP" : "逐个文件"} · ${share.fileCount} 个文件 · ${formatBytes(share.totalSize)} · ${formatTime(share.createdAt)}` })
      ),
      h("div", { class: "batch-actions" }, h("span", { class: "delivered-chip", text: share.visibility === "all" ? "所有人可见" : "指定可见" }))
    );
    const facts = h(
      "div",
      { class: "share-facts" },
      expiryNode(share),
      h("span", { class: `fact${share.maxDownloads && share.remainingDownloads === 0 ? " is-danger" : ""}` }, iconEl("download"), downloadsLabel(share, "received")),
      factNode("package", packagingLabel(share))
    );
    const card = h("article", { class: "batch", dataset: { shareId: share.id } }, head, facts);

    if (zip) {
      const zipName = share.zipName || "分享文件.zip";
      card.append(
        h(
          "div",
          { class: "file-row zip-row" },
          fileBadge(zipName),
          h("div", { class: "file-info" }, h("div", { class: "file-name", text: zipName, title: zipName }), h("div", { class: "file-meta", text: `ZIP · ${formatBytes(share.zipSize || 0)} · 内含 ${share.fileCount} 个文件` })),
          h("div", { class: "file-actions" }, h("a", { class: "chip-btn primary-chip", href: zipDownloadUrl(share), title: "下载 ZIP", "aria-label": `下载 ZIP ${zipName}` }, iconEl("download"), "下载 ZIP"))
        )
      );
      if (files.length) {
        card.append(
          h(
            "details",
            { class: "manifest" },
            h("summary", { text: `查看包内 ${files.length} 个文件` }),
            makeFileNames(files, 100)
          )
        );
      }
    } else {
      for (const file of files) {
        const display = file.path || file.name;
        card.append(
          h(
            "div",
            { class: "file-row" },
            fileBadge(file.name),
            h("div", { class: "file-info" }, h("div", { class: "file-name", text: display, title: display }), h("div", { class: "file-meta", text: formatBytes(file.size) })),
            h("div", { class: "file-actions" }, h("a", { class: "icon-btn", href: fileDownloadUrl(share, file.id), title: `下载 ${file.name}`, "aria-label": `下载 ${display}` }, iconEl("download")))
          )
        );
      }
    }
    return card;
  }

  function statusLabel(share) {
    if (share.status === "uploading") return "上传中";
    if (share.status === "packaging") return "打包中";
    return "可下载";
  }

  function makeMineShare(share) {
    const zip = share.mode === "zip";
    const files = Array.isArray(share.files) ? share.files : [];
    const active = share.status === "active";
    const audience = share.visibility === "all" ? "所有人可见（含之后加入）" : `指定 ${share.recipientNames.length} 台设备：${share.recipientNames.join("、")}`;
    const head = h(
      "div",
      { class: "batch-head" },
      h("span", { class: `batch-avatar tone-${toneFor(state.self ? state.self.id : share.owner)}`, text: firstChar(state.self ? state.self.name : "我") }),
      h(
        "div",
        { class: "batch-info" },
        h("div", { class: "batch-title", text: share.visibility === "all" ? "分享给 所有人可见" : "分享给指定设备", title: audience }),
        h("div", { class: "batch-meta", text: `${share.fileCount} 个文件 · ${formatBytes(share.totalSize)} · ${formatTime(share.createdAt)}` })
      ),
      h(
        "div",
        { class: "batch-actions" },
        active ? h("button", { class: "chip-btn", type: "button", title: "编辑可见对象、下载次数和有效期", onclick: () => openEdit(share.id) }, iconEl("pencil"), "编辑") : null,
        h("button", { class: `icon-btn danger${active ? "" : " cancel-draft"}`, type: "button", title: active ? "停止分享并删除缓存" : "取消未完成的分享", "aria-label": active ? "停止分享" : "取消未完成的分享", onclick: () => stopShare(share) }, iconEl("trash"))
      )
    );
    const facts = h(
      "div",
      { class: "share-facts" },
      h("span", { class: `status-pill status-${share.status}`, text: statusLabel(share) }),
      factNode("users", audience),
      expiryNode(share),
      h("span", { class: "fact" }, iconEl("download"), downloadsLabel(share, "mine")),
      factNode("package", packagingLabel(share))
    );
    if (share.visibility === "all") facts.querySelector(".fact:nth-of-type(2)")?.setAttribute("title", "包括之后加入的设备");
    const card = h("article", { class: "batch", dataset: { shareId: share.id } }, head, facts);
    if (zip) {
      card.append(
        h(
          "div",
          { class: "file-row zip-row" },
          fileBadge(share.zipName || "分享文件.zip"),
          h("div", { class: "file-info" }, h("div", { class: "file-name", text: share.zipName || "分享文件.zip", title: share.zipName || "分享文件.zip" }), h("div", { class: "file-meta", text: active ? `ZIP · ${formatBytes(share.zipSize || 0)} · ${share.compressed ? "已压缩" : "未压缩"}` : "ZIP 尚未生成" })),
          h("div", { class: "file-actions" }, h("span", { class: "zip-note", text: active ? "接收方下载 ZIP" : "等待完成" }))
        )
      );
    }
    if (files.length) {
      card.append(h("details", { class: "manifest", open: !active ? true : undefined }, h("summary", { text: `分享文件清单（${files.length}）` }), makeFileNames(files, 0)));
    }
    return card;
  }

  function renderTransfers() {
    els.inboxCount.textContent = String(state.received.length);
    els.sentCount.textContent = String(state.mine.length);
    const receivedActive = state.tab === "received";
    els.tabInbox.classList.toggle("is-active", receivedActive);
    els.tabSent.classList.toggle("is-active", !receivedActive);
    els.tabInbox.setAttribute("aria-selected", receivedActive ? "true" : "false");
    els.tabSent.setAttribute("aria-selected", receivedActive ? "false" : "true");
    els.tabInbox.tabIndex = receivedActive ? 0 : -1;
    els.tabSent.tabIndex = receivedActive ? -1 : 0;
    els.tabInbox.classList.toggle("has-new", state.unseenReceived > 0 && !receivedActive);
    const items = receivedActive ? state.received : state.mine;
    els.transferList.dataset.tab = state.tab;
    els.transferList.replaceChildren();
    if (!items.length) { els.transferList.append(makeEmptyState(state.tab)); return; }
    const fragment = document.createDocumentFragment();
    for (const share of items) fragment.append(receivedActive ? makeReceivedShare(share) : makeMineShare(share));
    els.transferList.append(fragment);
  }

  function switchTab(tab) {
    if (tab !== "received" && tab !== "mine") return;
    state.tab = tab;
    if (tab === "received") state.unseenReceived = 0;
    renderTransfers();
  }

  function scrollToFiles() { els.filesPanel.scrollIntoView({ behavior: "smooth", block: "start" }); }

  async function stopShare(share) {
    const active = share.status === "active";
    if (active) {
      const okay = window.confirm("确定停止这个分享吗？\n主机会立即删除缓存，接收方将无法继续下载。");
      if (!okay) return;
    }
    try {
      const data = await api(`/api/shares/${encodeURIComponent(share.id)}`, { method: "DELETE" });
      state.mine = state.mine.filter((item) => item.id !== share.id);
      state.received = state.received.filter((item) => item.id !== share.id);
      applyCache(data);
      renderTransfers();
      renderQueue();
      showToast(active ? "已停止分享并删除缓存" : "已取消未完成的分享", "success");
    } catch (error) {
      showToast((error && error.message) || "操作失败", "error");
      if (error && error.status === 401) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
    }
  }

  // ---------------------------------------------------------------- edit share
  function openEdit(shareId) {
    const share = state.mine.find((item) => item.id === shareId);
    if (!share || share.status !== "active") return;
    const onlineIds = new Set(state.devices.map((device) => device.id));
    const offline = [];
    if (share.visibility === "selected") {
      (share.recipientIds || []).forEach((id, index) => {
        if (!onlineIds.has(id)) offline.push({ id, name: (share.recipientNames || [])[index] || id });
      });
    }
    state.editing = {
      shareId,
      mode: share.visibility,
      selected: new Set(share.visibility === "selected" ? share.recipientIds || [] : []),
      offline,
      share,
    };
    els.editTitle.textContent = "编辑分享";
    els.editQuotaMode.value = share.maxDownloads > 0 ? "limited" : "unlimited";
    els.editQuotaInput.value = String(share.maxDownloads > 0 ? share.maxDownloads : 1);
    els.editQuotaInput.hidden = share.maxDownloads === 0;
    els.editExpirySelect.value = "keep";
    renderEditAudience();
    if (!els.editDialog.open) els.editDialog.showModal();
  }

  function renderEditAudience() {
    const editing = state.editing;
    if (!editing) return;
    const grid = els.editAudienceGrid;
    grid.replaceChildren();
    grid.append(
      audienceCard({
        title: "所有人可见",
        meta: "包括之后加入的设备",
        icon: "users",
        tone: 2,
        all: true,
        checked: editing.mode === "all",
        onclick: () => {
          editing.mode = editing.mode === "all" ? "selected" : "all";
          if (editing.mode === "all") editing.selected = new Set();
          renderEditAudience();
        },
      })
    );
    for (const device of state.devices) {
      grid.append(
        audienceCard({
          title: device.name,
          meta: `${platformLabel(device.platform, device.kind)} · 在线`,
          icon: deviceIconName(device.kind),
          tone: toneFor(device.id),
          checked: editing.mode === "selected" && editing.selected.has(device.id),
          onclick: () => toggleEditDevice(device.id),
        })
      );
    }
    if (editing.mode === "selected") {
      for (const person of editing.offline) {
        if (!editing.selected.has(person.id)) continue;
        grid.append(
          audienceCard({
            title: person.name,
            meta: "当前离线 · 保留可见",
            icon: "laptop",
            tone: toneFor(person.id),
            checked: true,
            offline: true,
            onclick: () => toggleEditDevice(person.id),
          })
        );
      }
    }
    if (editing.mode === "all") els.editAudienceHint.textContent = "当前为“所有人可见”：新设备加入后也能看到这个分享。点选某台设备可切换为指定可见。";
    else els.editAudienceHint.textContent = `已选 ${editing.selected.size} 台设备；取消勾选会移除对方的可见权限，并中断其正在进行的下载。`;
    const share = editing.share;
    const used = share.downloadCount + (share.inflightDownloads || 0);
    const inflight = share.inflightDownloads || 0;
    els.editQuotaHint.textContent = used > 0
      ? `当前已下载 ${share.downloadCount} 次${inflight ? `，另有 ${inflight} 个正在下载` : ""}；新上限不能低于 ${used}，否则请直接停止分享。`
      : "设为限制次数后，达到次数会自动结束分享并删除缓存。";
    els.editQuotaInput.hidden = els.editQuotaMode.value !== "limited";
  }

  function toggleEditDevice(deviceId) {
    const editing = state.editing;
    if (!editing) return;
    if (editing.mode !== "selected") { editing.mode = "selected"; editing.selected = new Set([deviceId]); }
    else if (editing.selected.has(deviceId)) editing.selected.delete(deviceId);
    else editing.selected.add(deviceId);
    renderEditAudience();
  }

  async function submitEdit() {
    const editing = state.editing;
    if (!editing || state.savingEdit) return;
    if (editing.mode === "selected" && editing.selected.size === 0) { showToast("请至少保留一台可见设备，或直接停止分享", "error"); return; }
    let maxDownloads = 0;
    if (els.editQuotaMode.value === "limited") {
      const value = Number(els.editQuotaInput.value);
      if (!Number.isInteger(value) || value < 1 || value > 100000) { showToast("最大下载次数必须是 1 到 100000 之间的整数", "error"); els.editQuotaInput.focus(); return; }
      maxDownloads = value;
    }
    const payload = {
      visibility: editing.mode,
      recipients: editing.mode === "selected" ? [...editing.selected] : [],
      maxDownloads,
    };
    if (els.editExpirySelect.value !== "keep") payload.expiresInSeconds = els.editExpirySelect.value === "until_shutdown" ? null : Number(els.editExpirySelect.value);
    state.savingEdit = true;
    els.editSaveBtn.disabled = true;
    try {
      const data = await api(`/api/shares/${encodeURIComponent(editing.shareId)}`, { method: "PATCH", body: payload });
      applyCache(data);
      if (data.share) upsertMine(data.share);
      els.editDialog.close();
      state.editing = null;
      renderTransfers();
      showToast("分享设置已更新", "success");
    } catch (error) {
      showToast((error && error.message) || "保存失败", "error");
      if (error && error.status === 401) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
    } finally {
      state.savingEdit = false;
      els.editSaveBtn.disabled = false;
    }
  }

  // ----------------------------------------------------------------- handlers
  function handlePresence(data) {
    if (!data || !Array.isArray(data.devices)) return;
    const me = data.devices.find((device) => state.creds && device.id === state.creds.id);
    if (me) { state.self = me; saveName(me.name); updateSelfUI(); }
    state.devices = data.devices.filter((device) => !state.creds || device.id !== state.creds.id);
    ensureAudience();
    renderDevices();
    renderTargetBar();
    renderQueue();
    if (els.editDialog.open) renderEditAudience();
  }

  function handleShareCreated(data) {
    const share = data && data.share;
    if (!share || !share.id) return;
    applyCache(data);
    if (Array.isArray(share.recipientIds)) {
      upsertMine(share);
      renderTransfers();
    } else {
      const isNew = !state.received.some((item) => item.id === share.id);
      upsertReceived(share);
      state.notifiedShares.add(share.id);
      if (isNew) {
        if (state.tab !== "received") state.unseenReceived += 1;
        showToast(`收到来自 ${share.ownerName} 的新分享`, "success", {
          label: "查看",
          onClick: () => { switchTab("received"); scrollToFiles(); },
        });
      }
      renderTransfers();
    }
    renderQueue();
  }

  function handleShareUpdated(data) {
    const share = data && data.share;
    if (!share || !share.id) return;
    applyCache(data);
    if (Array.isArray(share.recipientIds)) upsertMine(share);
    else upsertReceived(share);
    renderTransfers();
    renderQueue();
    if (els.editDialog.open && state.editing && state.editing.shareId === share.id) {
      state.editing.share = share;
      const used = share.downloadCount + (share.inflightDownloads || 0);
      els.editQuotaHint.textContent = used > 0 ? `当前已下载 ${share.downloadCount} 次${share.inflightDownloads ? `，另有 ${share.inflightDownloads} 个正在下载` : ""}；新上限不能低于 ${used}，否则请直接停止分享。` : "设为限制次数后，达到次数会自动结束分享并删除缓存。";
    }
  }

  function handleShareRemoved(data) {
    if (!data || !data.id) return;
    applyCache(data);
    const wasReceived = state.received.some((item) => item.id === data.id);
    const wasMine = state.mine.some((item) => item.id === data.id);
    state.received = state.received.filter((item) => item.id !== data.id);
    state.mine = state.mine.filter((item) => item.id !== data.id);
    if (!state.received.length) state.unseenReceived = 0;
    if (wasReceived && !wasMine) {
      showToast(REMOVAL_TEXT[data.reason] || "分享已结束", data.reason === "access_revoked" ? "error" : "info");
    } else if (wasMine && !["owner_stopped", "owner_cancelled"].includes(data.reason)) {
      showToast(REMOVAL_TEXT[data.reason] || "分享已结束", "info");
    }
    if (wasReceived || wasMine) {
      renderTransfers();
      renderQueue();
      if (els.editDialog.open && state.editing && state.editing.shareId === data.id) { els.editDialog.close(); state.editing = null; }
    }
  }

  function handleSettings(data) {
    applyCache(data);
    renderQueue();
  }

  function handleRenamed(data) {
    if (!data || !data.id || !data.name) return;
    if (state.creds && data.id === state.creds.id) {
      state.self = { ...(state.self || { id: data.id, platform: "other", kind: "computer" }), name: data.name };
      saveName(data.name);
      updateSelfUI();
      for (const share of state.mine) if (share.owner === data.id) share.ownerName = data.name;
    } else {
      state.devices = state.devices.map((device) => device.id === data.id ? { ...device, name: data.name } : device);
      for (const share of state.received) if (share.owner === data.id) share.ownerName = data.name;
    }
    for (const share of state.mine) {
      if (!Array.isArray(share.recipientIds)) continue;
      share.recipientNames = share.recipientIds.map((id, index) => id === data.id ? data.name : (share.recipientNames || [])[index] || id);
    }
    renderDevices();
    renderTargetBar();
    renderTransfers();
    renderQueue();
    if (els.editDialog.open) renderEditAudience();
  }

  // ------------------------------------------------------------------ rename
  function openRename() {
    if (!state.self) return;
    els.renameInput.value = state.self.name;
    if (!els.renameDialog.open) els.renameDialog.showModal();
    setTimeout(() => { els.renameInput.focus(); els.renameInput.select(); }, 40);
  }

  async function submitRename() {
    if (state.renaming) return;
    const value = els.renameInput.value.trim();
    if (!value) { showToast("设备名称不能为空", "error"); els.renameInput.focus(); return; }
    state.renaming = true;
    els.renameSaveBtn.disabled = true;
    try {
      const data = await api("/api/session", { method: "PATCH", body: { name: value } });
      state.self = { ...(state.self || {}), ...data.session };
      saveName(data.session.name);
      updateSelfUI();
      renderDevices();
      renderTargetBar();
      renderTransfers();
      els.renameDialog.close();
      showToast(`已改名为「${data.session.name}」`, "success");
    } catch (error) {
      showToast((error && error.message) || "修改名称失败", "error");
      if (error && error.status === 401) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
    } finally {
      state.renaming = false;
      els.renameSaveBtn.disabled = false;
    }
  }

  // ------------------------------------------------------------------- render
  function renderAll() {
    updateSelfUI();
    renderDevices();
    renderTargetBar();
    renderTransfers();
    renderQueue();
  }

  // ------------------------------------------------------------------- events
  function bindEvents() {
    els.meBtn.addEventListener("click", openRename);
    els.inviteTopBtn.addEventListener("click", openInvite);
    els.emptyInviteBtn.addEventListener("click", openInvite);
    els.copyBtn.addEventListener("click", copyInvite);
    els.copyBtnDialog.addEventListener("click", copyInvite);
    els.altUrlBtn.addEventListener("click", () => { state.altUrlsOpen = !state.altUrlsOpen; renderInvite(false); });

    els.inviteCloseBtn.addEventListener("click", () => els.inviteDialog.close());
    els.renameCloseBtn.addEventListener("click", () => els.renameDialog.close());
    els.renameCancelBtn.addEventListener("click", () => els.renameDialog.close());
    els.renameForm.addEventListener("submit", (event) => { event.preventDefault(); submitRename(); });
    els.editCloseBtn.addEventListener("click", () => { els.editDialog.close(); state.editing = null; });
    els.editCancelBtn.addEventListener("click", () => { els.editDialog.close(); state.editing = null; });
    els.editForm.addEventListener("submit", (event) => { event.preventDefault(); submitEdit(); });
    els.editQuotaMode.addEventListener("change", () => { els.editQuotaInput.hidden = els.editQuotaMode.value !== "limited"; if (!els.editQuotaInput.hidden) els.editQuotaInput.focus(); });
    for (const dialog of [els.inviteDialog, els.renameDialog, els.editDialog, els.folderGuideDialog]) {
      dialog.addEventListener("click", (event) => { if (event.target === dialog) { dialog.close(); if (dialog === els.editDialog) state.editing = null; } });
    }

    els.pickFilesBtn.addEventListener("click", () => chooseFiles(els.fileInput));
    els.pickFolderBtn.addEventListener("click", () => {
      if (state.uploading || state.importingFolder) return;
      if (isAndroidHostLocal()) { startAndroidFolderShare(); return; }
      if (isAndroidBrowser()) { openFolderGuide(); return; }
      chooseFiles(els.folderInput);
    });
    els.folderGuideCloseBtn.addEventListener("click", closeFolderGuide);
    els.folderGuideDismissBtn.addEventListener("click", closeFolderGuide);
    els.folderGuidePickBtn.addEventListener("click", () => { closeFolderGuide(); chooseFiles(els.fileInput); });
    els.folderWaitDialog.addEventListener("cancel", (event) => event.preventDefault());
    els.dropzone.addEventListener("click", (event) => { if (event.target.closest("button") || event.target.closest("input")) return; chooseFiles(els.fileInput); });
    els.dropzone.addEventListener("keydown", (event) => {
      if (event.target !== els.dropzone) return;
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); chooseFiles(els.fileInput); }
    });

    let dragDepth = 0;
    els.dropzone.addEventListener("dragenter", (event) => {
      event.preventDefault(); event.stopPropagation();
      if (state.uploading) return;
      dragDepth += 1;
      els.dropzone.classList.add("is-dragover");
    });
    els.dropzone.addEventListener("dragover", (event) => {
      event.preventDefault(); event.stopPropagation();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
    });
    els.dropzone.addEventListener("dragleave", (event) => {
      event.preventDefault();
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) els.dropzone.classList.remove("is-dragover");
    });
    els.dropzone.addEventListener("drop", (event) => {
      event.preventDefault(); event.stopPropagation();
      dragDepth = 0;
      els.dropzone.classList.remove("is-dragover");
      handleDrop(event);
    });
    window.addEventListener("dragover", (event) => event.preventDefault());
    window.addEventListener("drop", (event) => event.preventDefault());

    els.fileInput.addEventListener("change", () => {
      const files = Array.from(els.fileInput.files || []);
      els.fileInput.value = "";
      enqueueFiles(files.map((file) => ({ file, path: file.name, fromFolder: false })));
    });
    els.folderInput.addEventListener("change", () => {
      const files = Array.from(els.folderInput.files || []);
      els.folderInput.value = "";
      enqueueFiles(files.map((file) => ({ file, path: file.webkitRelativePath || file.name, fromFolder: true })));
    });

    els.clearQueueBtn.addEventListener("click", clearQueue);
    els.sendBtn.addEventListener("click", startShare);
    els.cancelBtn.addEventListener("click", cancelUpload);

    els.zipToggle.addEventListener("change", () => { state.zipTouched = true; state.zipEnabled = els.zipToggle.checked; renderQueue(); });
    els.compressSelect.addEventListener("change", () => { state.compressTouched = true; state.compressEnabled = els.compressSelect.value === "compress"; renderQueue(); });
    els.expirySelect.addEventListener("change", () => { state.expirySeconds = els.expirySelect.value; });
    els.quotaMode.addEventListener("change", () => { state.quotaMode = els.quotaMode.value; renderQueue(); if (state.quotaMode === "limited") els.quotaInput.focus(); });
    els.quotaInput.addEventListener("input", () => { state.quotaValue = els.quotaInput.value === "" ? "" : Number(els.quotaInput.value); });

    els.tabInbox.addEventListener("click", () => switchTab("received"));
    els.tabSent.addEventListener("click", () => switchTab("mine"));
    for (const [tab, other, key] of [[els.tabInbox, els.tabSent, "ArrowRight"], [els.tabSent, els.tabInbox, "ArrowLeft"], [els.tabInbox, els.tabSent, "ArrowDown"], [els.tabSent, els.tabInbox, "ArrowUp"]]) {
      tab.addEventListener("keydown", (event) => {
        if (event.key === key) { event.preventDefault(); other.focus(); other.click(); }
      });
    }
    els.retryBtn.addEventListener("click", boot);
    if (!("webkitdirectory" in els.folderInput)) els.pickFolderBtn.hidden = true;

    document.addEventListener("visibilitychange", () => {
      if (document.hidden || !state.creds || !state.eventSource || state.shuttingDown) return;
      refreshState().catch((error) => {
        if (error && error.status === 401) { teardownEvents(); setConnection("offline", "重新连接中…"); scheduleReconnect(); }
      });
    });
    window.addEventListener("beforeunload", (event) => {
      if (state.uploading) { event.preventDefault(); event.returnValue = ""; }
    });
  }

  bindEvents();
  renderInvite(false);
  renderQueue();
  setInterval(tickCountdowns, 1000);
  boot();
})();
