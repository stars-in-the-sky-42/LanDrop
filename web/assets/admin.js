(function () {
  "use strict";

  const KEY_STORAGE = "landrop.adminKey.v1";
  const $ = (id) => document.getElementById(id);
  const els = {
    login: $("adminLogin"), loginForm: $("adminLoginForm"), loginInput: $("adminKeyInput"),
    loginError: $("adminLoginError"), dashboard: $("adminDashboard"), live: $("adminLive"),
    liveText: $("adminLiveText"), topActions: $("adminTopActions"), refreshBtn: $("adminRefreshBtn"), shutdownBtn: $("shutdownBtn"),
    statShares: $("statShares"), statSharesNote: $("statSharesNote"), statUsed: $("statUsed"),
    statLimit: $("statLimit"), statReserved: $("statReserved"), cacheMeterFill: $("cacheMeterFill"),
    statDrafts: $("statDrafts"), statDraftsNote: $("statDraftsNote"), statOnline: $("statOnline"),
    cacheLimitInput: $("cacheLimitInput"), cacheSaveBtn: $("cacheSaveBtn"), cacheAdminHint: $("cacheAdminHint"),
    taskCountBadge: $("taskCountBadge"), stopAllBtn: $("stopAllBtn"), taskList: $("adminTaskList"),
    toastRegion: $("toastRegion"), adminClosed: $("adminClosed"), closedText: $("adminClosedText"),
  };

  const state = {
    key: "", data: null, timer: null, loading: false, stopped: false, settingsDirty: false,
    serverOffset: 0,
  };

  class ApiError extends Error {
    constructor(status, message) { super(message); this.status = status; }
  }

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
    const date = new Date(Number(ms));
    if (!Number.isFinite(date.getTime())) return "";
    const now = new Date();
    const hh = String(date.getHours()).padStart(2, "0");
    const mm = String(date.getMinutes()).padStart(2, "0");
    if (date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth() && date.getDate() === now.getDate()) return `今天 ${hh}:${mm}`;
    if (date.getFullYear() === now.getFullYear()) return `${date.getMonth() + 1}月${date.getDate()}日 ${hh}:${mm}`;
    return `${date.getFullYear()}年${date.getMonth() + 1}月${date.getDate()}日`;
  }

  function nowServer() { return Date.now() + state.serverOffset; }

  function firstChar(text) { return Array.from(String(text || "").trim())[0] || "?"; }

  function toneFor(id) {
    let hash = 0;
    const text = String(id || "x");
    for (let i = 0; i < text.length; i += 1) hash = (hash * 31 + text.charCodeAt(i)) >>> 0;
    return (hash % 5) + 1;
  }

  function showToast(message, type = "info") {
    while (els.toastRegion.children.length >= 4) els.toastRegion.firstElementChild.remove();
    const node = h("div", { class: `toast toast-${type}`, role: "status" },
      h("span", { class: "toast-dot", "aria-hidden": "true" }),
      h("span", { class: "toast-msg", text: message }),
      h("button", { class: "toast-close", type: "button", "aria-label": "关闭提示", onclick: () => node.remove() }, iconEl("x"))
    );
    els.toastRegion.append(node);
    setTimeout(() => { if (node.isConnected) node.remove(); }, 5200);
  }

  function loadStoredKey() {
    try { return window.localStorage.getItem(KEY_STORAGE) || ""; } catch (error) { return ""; }
  }
  function storeKey(key) { try { if (key) window.localStorage.setItem(KEY_STORAGE, key); else window.localStorage.removeItem(KEY_STORAGE); } catch (error) { /* ignore */ } }

  function takeKeyFromUrl() {
    const hashParams = new URLSearchParams(location.hash.replace(/^#/, ""));
    const queryParams = new URLSearchParams(location.search);
    const key = hashParams.get("key") || queryParams.get("key") || "";
    if (key) {
      try { history.replaceState(null, "", location.pathname); } catch (error) { /* ignore */ }
    }
    return key;
  }

  async function adminApi(path, options = {}) {
    let response;
    try {
      response = await fetch(path, {
        method: options.method || "GET",
        headers: { "X-Admin-Key": state.key, ...(options.body !== undefined ? { "Content-Type": "application/json" } : {}) },
        body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
        cache: "no-store",
        credentials: "omit",
      });
    } catch (error) {
      throw new ApiError(0, "无法连接到主机服务，请确认服务仍在运行");
    }
    let data = null;
    if ((response.headers.get("content-type") || "").includes("application/json")) data = await response.json().catch(() => null);
    if (!response.ok) throw new ApiError(response.status, (data && data.error) || `请求失败 (${response.status})`);
    return data;
  }

  function showLogin(message = "") {
    els.dashboard.hidden = true;
    els.topActions.hidden = true;
    els.login.hidden = false;
    els.loginError.hidden = !message;
    els.loginError.textContent = message;
    els.loginInput.value = "";
    setTimeout(() => els.loginInput.focus(), 30);
  }

  function showClosed(text) {
    state.stopped = true;
    state.key = "";
    els.adminClosed.hidden = false;
    els.closedText.textContent = text || "所有分享任务和缓存已清空，应用进程正在退出。现在可以关闭这个页面了。";
  }

  function setLive(ok, text) {
    els.live.classList.toggle("is-offline", !ok);
    els.liveText.textContent = text;
  }

  function parseExpiry(share) {
    if (share.status !== "active") return "上传完成后开始计时";
    if (share.expiresAt === null || share.expiresAt === undefined) return "直到服务器关闭";
    const ms = Number(share.expiresAt) - nowServer();
    if (ms <= 0) return "已到期";
    const seconds = Math.ceil(ms / 1000);
    if (seconds < 60) return `${seconds} 秒后到期`;
    if (seconds < 3600) return `${Math.ceil(seconds / 60)} 分钟后到期`;
    if (seconds < 86400) return `${Math.ceil(seconds / 3600)} 小时后到期`;
    return `${Math.ceil(seconds / 86400)} 天后到期`;
  }

  function downloadsText(share) {
    const base = share.maxDownloads > 0 ? `已下载 ${share.downloadCount} 次 / 最多 ${share.maxDownloads} 次` : `已下载 ${share.downloadCount} 次 · 不限次`;
    return share.inflightDownloads > 0 ? `${base}（${share.inflightDownloads} 个正在下载）` : base;
  }

  function packagingText(share) {
    if (share.mode !== "zip") return "逐个文件";
    const who = share.packager === "client" ? "上传者本机打包" : "主机打包";
    return `ZIP（${share.zipName || "分享文件.zip"}）· ${who} · ${share.compressed ? "已压缩" : "未压缩"}`;
  }

  function statusText(share) {
    if (share.status === "uploading") return ["上传中", "status-uploading"];
    if (share.status === "packaging") return ["主机打包中", "status-packaging"];
    return ["可下载", "status-active"];
  }

  function fact(label, value, iconName) {
    return h("span", { class: "fact" }, iconName ? iconEl(iconName) : null, `${label}：${value}`);
  }

  function makeTask(share) {
    const [statusLabel, statusClass] = statusText(share);
    const files = Array.isArray(share.files) ? share.files : [];
    const visibility = share.visibility === "all" ? "所有人可见（含之后加入）" : `指定设备：${(share.recipientNames || []).join("、") || "无"}`;
    const head = h("div", { class: "batch-head" },
      h("span", { class: `batch-avatar tone-${toneFor(share.owner)}`, text: firstChar(share.ownerName) }),
      h("div", { class: "batch-info" },
        h("div", { class: "batch-title", text: `分享者：${share.ownerName}` }),
        h("div", { class: "batch-meta", text: `任务 ${share.id} · 创建于 ${formatTime(share.createdAt)}` })
      ),
      h("div", { class: "batch-actions" },
        h("span", { class: `status-pill ${statusClass}`, text: statusLabel }),
        h("button", { class: "btn btn-danger btn-small", type: "button", title: "中断这个分享并删除缓存", onclick: () => stopOne(share.id) }, "中断")
      )
    );
    const facts = h("div", { class: "share-facts admin-facts" },
      fact("可见对象", visibility, "users"),
      fact("有效期", parseExpiry(share), "clock"),
      fact("下载次数", downloadsText(share), "download"),
      fact("打包方式", packagingText(share), "package"),
      fact("大小", share.status === "uploading" ? `已上传 ${formatBytes(share.uploadedBytes)} / 声明 ${formatBytes(share.uploadBytes)}` : `${formatBytes(share.totalSize)}${share.zipSize ? ` · ZIP ${formatBytes(share.zipSize)}` : ""}`, "package")
    );
    const body = h("div", { class: "admin-files" },
      h("div", { class: "admin-files-label", text: `文件名（${files.length}）— 仅可查看，后台不提供打开或下载` }),
      files.length ? h("div", { class: "share-file-names" }, files.map((file) => h("div", { class: "share-file-name", title: file.path || file.name, text: (file.path || file.name) + " · " + formatBytes(file.size) })))
        : h("div", { class: "admin-files-empty", text: "尚未上传任何文件" })
    );
    return h("article", { class: "batch admin-task", dataset: { taskId: share.id } }, head, facts, body);
  }

  function renderState(data) {
    state.data = data;
    state.serverOffset = Number(data.serverNow) - Date.now();
    const shares = Array.isArray(data.shares) ? data.shares : [];
    const active = shares.filter((share) => share.status === "active").length;
    const drafts = shares.filter((share) => share.status !== "active").length;
    els.statShares.textContent = String(shares.length);
    els.statSharesNote.textContent = `${active} 个可下载中`;
    els.statDrafts.textContent = String(drafts);
    els.statDraftsNote.textContent = drafts ? "上传或主机打包尚未完成" : "没有未完成任务";
    els.statOnline.textContent = String(data.onlineCount || 0);
    const cache = data.cache;
    els.statUsed.textContent = formatBytes(cache.usedBytes);
    els.statLimit.textContent = `上限 ${formatBytes(cache.limitBytes)}`;
    els.statReserved.textContent = `上传/打包预留：${formatBytes(cache.reservedBytes)} · 可用：${formatBytes(cache.availableBytes)}`;
    const ratio = cache.limitBytes > 0 ? Math.min(100, ((cache.usedBytes + cache.reservedBytes) / cache.limitBytes) * 100) : 100;
    els.cacheMeterFill.style.width = `${ratio}%`;
    els.cacheMeterFill.classList.toggle("is-over", cache.usedBytes + cache.reservedBytes > cache.limitBytes);
    if (!state.settingsDirty && document.activeElement !== els.cacheLimitInput) {
      const gb = cache.limitBytes / 1024 ** 3;
      els.cacheLimitInput.value = gb >= 10 ? gb.toFixed(1) : gb.toFixed(3);
    }
    els.cacheAdminHint.classList.toggle("is-error", cache.usedBytes > cache.limitBytes);
    if (cache.usedBytes > cache.limitBytes) els.cacheAdminHint.textContent = `当前已用 ${formatBytes(cache.usedBytes)} 超过上限 ${formatBytes(cache.limitBytes)}。已有任务不会被自动删除，但新的分享会被拒绝，直到释放空间或调高上限。`;
    else els.cacheAdminHint.textContent = "仅主机负责 ZIP 压缩时，新分享的声明上传大小不能超过当前可用缓存的一半；主机打包（包括不压缩）还会按两倍上传大小预留临时空间。调低上限不会删除已有任务。";
    els.taskCountBadge.textContent = `${shares.length} 个任务`;
    els.stopAllBtn.disabled = shares.length === 0 || state.stopped;
    els.shutdownBtn.disabled = state.stopped;
    els.taskList.replaceChildren();
    if (!shares.length) {
      els.taskList.append(h("div", { class: "empty-state admin-empty" }, h("div", { class: "empty-art", "aria-hidden": "true" }, iconEl("package")), h("h3", { text: "当前没有分享任务" }), h("p", { text: "当有设备创建分享时，任务会出现在这里。中断任务或关闭服务器都会同步清空主机缓存。" })));
    } else {
      for (const share of shares) els.taskList.append(makeTask(share));
    }
  }

  async function loadState(showLoginOnAuthError = true) {
    if (!state.key || state.stopped || state.loading) return false;
    state.loading = true;
    try {
      const data = await adminApi("/api/admin/state");
      els.login.hidden = true;
      els.dashboard.hidden = false;
      els.topActions.hidden = false;
      renderState(data);
      setLive(true, `已连接 · 最后更新 ${new Date().toLocaleTimeString("zh-CN", { hour12: false })}`);
      return true;
    } catch (error) {
      if (error.status === 401) {
        state.key = "";
        storeKey("");
        if (showLoginOnAuthError) showLogin("管理密钥无效或已失效，请重新输入启动窗口里的密钥。");
        return false;
      }
      setLive(false, "连接中断，正在重试…");
      return false;
    } finally {
      state.loading = false;
    }
  }

  async function stopOne(shareId) {
    if (!window.confirm("确定中断这个分享吗？\n主机会立即删除该任务的缓存，接收方将无法继续下载。")) return;
    try {
      await adminApi(`/api/admin/shares/${encodeURIComponent(shareId)}/stop`, { method: "POST", body: {} });
      showToast("已中断分享并删除缓存", "success");
      await loadState();
    } catch (error) {
      if (error.status === 401) { state.key = ""; storeKey(""); showLogin("管理密钥已失效。"); return; }
      showToast(error.message || "中断失败", "error");
    }
  }

  async function stopAll() {
    if (!state.data || !state.data.shares.length) return;
    if (!window.confirm(`确定中断全部 ${state.data.shares.length} 个分享任务吗？\n所有缓存会被立即删除，此操作不可撤销。`)) return;
    try {
      const data = await adminApi("/api/admin/shares/stop-all", { method: "POST", body: {} });
      showToast(`已中断 ${data.stopped.length} 个任务并清空缓存`, "success");
      await loadState();
    } catch (error) {
      if (error.status === 401) { state.key = ""; storeKey(""); showLogin("管理密钥已失效。"); return; }
      showToast(error.message || "中断全部任务失败", "error");
    }
  }

  async function saveCacheLimit() {
    const value = Number(els.cacheLimitInput.value);
    if (!Number.isFinite(value) || value <= 0) { showToast("请输入大于 0 的缓存上限（GB）", "error"); els.cacheLimitInput.focus(); return; }
    const bytes = Math.round(value * 1024 ** 3);
    els.cacheSaveBtn.disabled = true;
    try {
      const data = await adminApi("/api/admin/settings", { method: "PATCH", body: { maxTotalBytes: bytes } });
      state.settingsDirty = false;
      state.data = state.data ? { ...state.data, cache: data.cache, limits: data.limits } : state.data;
      showToast(`缓存上限已保存为 ${formatBytes(data.cache.limitBytes)}`, "success");
      await loadState();
    } catch (error) {
      if (error.status === 401) { state.key = ""; storeKey(""); showLogin("管理密钥已失效。"); return; }
      showToast(error.message || "保存失败", "error");
    } finally {
      els.cacheSaveBtn.disabled = false;
    }
  }

  async function shutdownServer() {
    if (state.stopped) return;
    const count = state.data ? state.data.shares.length : 0;
    if (!window.confirm(`确定关闭分享服务器并退出应用吗？\n当前 ${count} 个分享任务和全部缓存都会被删除，其他设备的页面将立即断开。`)) return;
    els.shutdownBtn.disabled = true;
    try {
      await adminApi("/api/admin/shutdown", { method: "POST", body: {} });
      showClosed();
    } catch (error) {
      if (error.status === 401) { state.key = ""; storeKey(""); showLogin("管理密钥已失效。"); return; }
      if (error.status === 0) {
        showClosed("已发送关闭指令。若主机窗口已经关闭，说明服务已退出；所有缓存会在退出前清空。");
        return;
      }
      els.shutdownBtn.disabled = false;
      showToast(error.message || "关闭服务器失败", "error");
    }
  }

  function bindEvents() {
    els.loginForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const key = els.loginInput.value.trim();
      if (!key) { els.loginError.textContent = "请输入管理密钥"; els.loginError.hidden = false; return; }
      state.key = key;
      els.loginInput.value = "";
      try {
        const data = await adminApi("/api/admin/state");
        storeKey(key);
        els.login.hidden = true;
        els.dashboard.hidden = false;
        els.topActions.hidden = false;
        renderState(data);
        setLive(true, `已连接 · 最后更新 ${new Date().toLocaleTimeString("zh-CN", { hour12: false })}`);
      } catch (error) {
        state.key = "";
        showLogin(error.status === 401 ? "管理密钥无效或已失效，请重新输入。" : (error.message || "连接失败"));
      }
    });
    els.refreshBtn.addEventListener("click", () => loadState());
    els.cacheSaveBtn.addEventListener("click", saveCacheLimit);
    els.cacheLimitInput.addEventListener("input", () => { state.settingsDirty = true; });
    els.stopAllBtn.addEventListener("click", stopAll);
    els.shutdownBtn.addEventListener("click", shutdownServer);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) loadState(); });
  }

  async function init() {
    bindEvents();
    const urlKey = takeKeyFromUrl();
    if (urlKey) storeKey(urlKey);
    state.key = urlKey || loadStoredKey();
    if (!state.key) { showLogin(); return; }
    const okay = await loadState(false);
    if (!okay && !state.key) showLogin();
    else if (!okay) showLogin("管理后台无法连接，请确认主机服务正在运行。");
  }

  state.timer = setInterval(() => { if (!document.hidden && state.key && !state.stopped) loadState(); }, 1500);
  init();
})();
