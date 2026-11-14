/* 共用工具：API 呼叫與安全的 DOM 建立。
 * 規則：所有資料一律用 textContent 寫入畫面，全專案不使用 innerHTML（W08 XSS）。 */
"use strict";

const Api = (() => {
    let csrfToken = "";
    const IDENTITY_CHANGES = ["api/logout", "api/login", "api/mode"];

    async function request(method, path, body) {
        if (IDENTITY_CHANGES.includes(path)) clearOfflineData();  // 登出、換人、切換模式：清掉離線資料
        if (path === "api/logout") await pushForgetDevice();  // 登出：這台裝置不再收這個人的推播
        if (method !== "GET" && navigator.onLine === false && path !== "api/logout") {
            const error = new Error("目前離線，無法修改。請連上網路後再試 / You are offline");
            error.status = 0;
            throw error;
        }
        const options = {
            method,
            credentials: "same-origin",
            headers: { "Accept": "application/json" }
        };
        if (method !== "GET") {
            options.headers["X-CSRF-Token"] = csrfToken;
        }
        if (body instanceof Blob) {
            // 上傳圖片：檔案直接當請求內容（後端會重新檢查格式與大小）
            options.headers["Content-Type"] = body.type || "application/octet-stream";
            options.body = body;
        } else if (body !== undefined) {
            options.headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(body);
        }
        // 相對路徑：部署在子路徑下也能運作（講義 W03 Q2）
        let response;
        try {
            response = await fetch(path, options);
        } catch {
            const error = new Error("連不上伺服器，請檢查網路 / Cannot reach the server");
            error.status = 0;
            throw error;
        }
        // Service Worker 從離線快取回傳時會帶這個標頭
        const savedAt = response.headers.get("X-Offline-Saved-At");
        if (savedAt) showOfflineBanner(savedAt);
        let data = null;
        try { data = await response.json(); } catch { data = null; }
        if (!response.ok) {
            const error = new Error(readError(data, response.status));
            error.status = response.status;
            throw error;
        }
        if (path === "api/session" && data && data.demo) mountDemoBar(data);  // 17.4 示範環境
        return data;
    }

    function readError(data, status) {
        if (data && typeof data.detail === "string") return data.detail;
        if (data && Array.isArray(data.detail)) return "輸入格式不正確，請檢查後再送出";
        if (status === 429) return "操作太頻繁，請稍後再試";
        return "發生錯誤（" + status + "），請稍後再試";
    }

    async function loadSession() {
        const info = await request("GET", "api/session");
        csrfToken = info.csrf;
        if (info.member && !info.is_admin) pushClaimDevice();  // 不等待：確認這台裝置沒有綁著別人的推播
        return info;
    }

    return {
        loadSession,
        get: (p) => request("GET", p),
        post: (p, b) => request("POST", p, b ?? {}),
        put: (p, b) => request("PUT", p, b),
        upload: (p, blob) => request("PUT", p, blob),
        del: (p) => request("DELETE", p)
    };
})();

/* ---- 推播通知（17.0） ---- */
function pushSupported() {
    return "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
}

async function pushDeviceSubscription() {
    if (!pushSupported()) return null;
    try {
        const reg = await navigator.serviceWorker.getRegistration();
        return reg ? await reg.pushManager.getSubscription() : null;
    } catch {
        return null;
    }
}

// 每次登入（每個瀏覽器分頁階段一次）確認這台裝置：如果它還綁著別人的推播，伺服器會解除
async function pushClaimDevice() {
    try {
        if (sessionStorage.getItem("pushClaimed")) return;
        const sub = await pushDeviceSubscription();
        if (!sub) return;
        const r = await Api.post("api/push/claim", { endpoint: sub.endpoint });
        if (!r.mine) await sub.unsubscribe().catch(() => null);
        sessionStorage.setItem("pushClaimed", "1");
    } catch { /* 推播只是輔助功能，失敗不影響網站 */ }
}

async function pushForgetDevice() {
    try { sessionStorage.removeItem("pushClaimed"); } catch { /* 忽略 */ }
    try { await navigator.clearAppBadge?.(); } catch { /* 登出：清掉 App 圖示上的未讀數 */ }
    try {
        const sub = await pushDeviceSubscription();
        if (!sub) return;
        await Api.post("api/push/unsubscribe", { endpoint: sub.endpoint }).catch(() => null);
        await sub.unsubscribe().catch(() => null);
    } catch { /* 忽略 */ }
}

function urlBase64ToUint8Array(base64) {
    const pad = "=".repeat((4 - base64.length % 4) % 4);
    const raw = atob((base64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

/* 名字後面的身分標籤（社長、交通負責人、教練、駕駛…） */
function tagChips(tags) {
    if (!tags || !tags.length) return null;
    return el("span", { className: "id-tags" }, tags.map((t) => el("span", { className: "id-tag", text: t })));
}

/* 非球員依身分分開計算，例如「教練 1・領隊 1・隨行 2」 */
const NON_PLAYER_ROLES = [["coach", "教練"], ["leader", "領隊"], ["companion", "隨行人員"], ["helper", "接送駕駛"]];

function roleBreakdown(roles) {
    const count = {};
    for (const r of roles) count[r] = (count[r] || 0) + 1;
    return NON_PLAYER_ROLES.filter(([k]) => count[k]).map(([k, zh]) => zh + " " + count[k]).join("・");
}

/* ---- 離線狀態 ---- */
function clearOfflineData() {
    try { navigator.serviceWorker?.controller?.postMessage("clear-data"); } catch { /* 忽略 */ }
}

function showOfflineBanner(savedAt) {
    if (document.getElementById("offlineBanner")) return;
    const d = new Date(savedAt);
    const when = isNaN(d) ? "" : (d.getMonth() + 1) + "/" + d.getDate() + " "
        + String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0");
    const reload = el("button", { type: "button", className: "btn btn-ghost btn-sm", text: "重新整理 Reload", hidden: true });
    reload.addEventListener("click", () => location.reload());
    const banner = el("div", { className: "offline-banner", id: "offlineBanner", role: "status" }, [
        el("strong", { text: "目前離線 Offline" }),
        el("span", { text: "顯示的是 " + when + " 存下的資料，只能查看、不能修改。 Showing data saved at " + when + "; read only." }),
        reload]);
    document.body.classList.add("is-offline");
    const topbar = document.querySelector(".topbar");
    if (topbar) topbar.after(banner); else document.body.prepend(banner);
    window.addEventListener("online", () => {
        banner.querySelector("span").textContent = "已恢復連線，請重新整理取得最新資料。 Back online — reload for the latest data.";
        reload.hidden = false;
    });
}

/* el("div", {className:"x"}, ["文字", childNode]) —— 文字一律轉成 text node */
function el(tag, props, children) {
    const node = document.createElement(tag);
    if (props) {
        for (const [key, value] of Object.entries(props)) {
            if (key === "dataset") Object.assign(node.dataset, value);
            else if (key === "text") node.textContent = value;
            else if (key.includes("-")) node.setAttribute(key, value);
            else node[key] = value;
        }
    }
    for (const child of [].concat(children ?? [])) {
        if (child === null || child === undefined || child === false) continue;
        node.append(typeof child === "string" || typeof child === "number" ? document.createTextNode(String(child)) : child);
    }
    return node;
}

const MODE_LABELS = { group: "和大家一起訂", self: "自己訂", day_trip: "當日返回", absent: "沒有去" };
const MODE_EN = { group: "Book with team", self: "Book myself", day_trip: "Day trip, no stay", absent: "Not attending" };
/* 不需住宿的日期只有兩個選項；「會去」在資料庫存成 day_trip */
const DAY_ONLY_LABELS = { day_trip: "會去", absent: "沒有去" };
const DAY_ONLY_EN = { day_trip: "Attending", absent: "Not attending" };

function modeLabel(mode, lodging) {
    if (!lodging) return mode === "absent" ? "沒有去" : "會去";
    return MODE_LABELS[mode];
}

function modeLabelEn(mode, lodging) {
    if (!lodging) return mode === "absent" ? "Not attending" : "Attending";
    return MODE_EN[mode];
}

/* 中文為主、英文為輔的雙語文字 */
function bi(zh, en, className) {
    return el("span", { className: className || "" }, [zh, el("span", { className: "en", text: en })]);
}

function money(n) {
    return "NT$ " + Number(n || 0).toLocaleString("en-US");
}

function formatDay(iso) {
    const [y, m, d] = iso.split("-").map(Number);
    const w = "日一二三四五六"[new Date(y, m - 1, d).getDay()];
    return m + "/" + d + "（" + w + "）";
}

let toastTimer = null;
function showToast(message) {
    const toast = document.getElementById("toast");
    toast.textContent = message;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; }, 2800);
}

/* 房型顏色：不同房型不同色相，同房型的第幾間由淺到深。
 * 用 CSSOM（style.setProperty）設定 CSS 變數，符合 CSP（不使用 inline style 屬性）。 */
const ROOM_HUES = [18, 205, 150, 275, 42, 335, 185, 95];

function applyRoomColor(node, color, shade) {
    const hue = ROOM_HUES[(color || 0) % ROOM_HUES.length];
    const step = Math.min(shade || 0, 5);
    node.classList.add("has-color");
    node.style.setProperty("--rh", String(hue));
    node.style.setProperty("--rl", (95 - step * 4.5) + "%");
    node.style.setProperty("--rb", (66 - step * 5) + "%");
    return node;
}

function typeDot(color) {
    return applyRoomColor(el("span", { className: "type-dot", "aria-hidden": "true" }), color, 3);
}

/* 比賽日翻頁：一次顯示一天，可按上一天／下一天、用下拉選單跳到某天，手機可左右滑動。
 * key 不為空時，會記住目前看到哪一天（住宿頁與交通頁共用，換頁時停在同一天）。
 * 記憶只是方便用，存在 sessionStorage；讀寫失敗（無痕、被封鎖）時就從第一天開始。 */
const PAGER_KEY = "lodging.selectedDate";

function readSavedDate(key) {
    if (!key) return null;
    try { return sessionStorage.getItem(key); } catch { return null; }
}

function saveDate(key, id) {
    if (!key) return;
    try { sessionStorage.setItem(key, String(id)); } catch { /* 忽略 */ }
}

function dayPager(dates, renderDay, options) {
    const opts = options || {};
    const key = opts.key === undefined ? PAGER_KEY : opts.key;
    const wrap = el("div", { className: "pager" });
    if (!dates.length) return wrap;

    const saved = opts.current ?? readSavedDate(key);
    let idx = Math.max(0, dates.findIndex((d) => String(d.id) === String(saved)));

    const prev = el("button", { type: "button", className: "btn btn-ghost pager-btn", "aria-label": "上一天 Previous day" }, ["‹", el("span", { className: "pager-btn-text", text: " 上一天" })]);
    const next = el("button", { type: "button", className: "btn btn-ghost pager-btn", "aria-label": "下一天 Next day" }, [el("span", { className: "pager-btn-text", text: "下一天 " }), "›"]);
    const select = el("select", { className: "pager-select", "aria-label": "選擇比賽日期 Choose a date" });
    dates.forEach((d, i) => {
        const extra = opts.label ? opts.label(d) : "";
        select.append(el("option", { value: String(i), text: formatDay(d.day) + (extra ? " · " + extra : "") }));
    });
    const counter = el("span", { className: "pager-count", "aria-live": "polite" });
    const body = el("div", { className: "pager-body" });

    function show(i) {
        idx = Math.min(Math.max(i, 0), dates.length - 1);
        select.value = String(idx);
        prev.disabled = idx === 0;
        next.disabled = idx === dates.length - 1;
        counter.textContent = (idx + 1) + " / " + dates.length;
        saveDate(key, dates[idx].id);
        if (opts.onChange) opts.onChange(dates[idx]);
        body.replaceChildren(renderDay(dates[idx]));
    }

    prev.addEventListener("click", () => show(idx - 1));
    next.addEventListener("click", () => show(idx + 1));
    select.addEventListener("change", () => show(Number(select.value)));

    // 手機左右滑動：水平移動夠大、垂直移動不大時才換頁，避免干擾捲動
    let startX = null, startY = null;
    body.addEventListener("touchstart", (e) => {
        // 18.2：在交通看板拖曳名字時不換頁
        if (e.touches.length !== 1 || e.target.closest?.("[data-no-swipe], .arr-chip")) { startX = null; return; }
        startX = e.touches[0].clientX;
        startY = e.touches[0].clientY;
    }, { passive: true });
    body.addEventListener("touchend", (e) => {
        if (startX === null) return;
        const dx = e.changedTouches[0].clientX - startX;
        const dy = e.changedTouches[0].clientY - startY;
        startX = null;
        if (Math.abs(dx) > 60 && Math.abs(dy) < 40) show(dx < 0 ? idx + 1 : idx - 1);
    });

    wrap.append(el("div", { className: "pager-nav" }, [prev, el("div", { className: "pager-mid" }, [select, counter]), next]), body);
    show(idx);
    // 頁面內容改變後（例如勾選），只更新下拉選單上的說明文字，不重畫目前這一天
    wrap.refreshLabels = () => {
        if (!opts.label) return;
        dates.forEach((d, i) => {
            const extra = opts.label(d);
            select.options[i].textContent = formatDay(d.day) + (extra ? " · " + extra : "");
        });
    };
    return wrap;
}

/* 可展開的明細：預設收合，點「明細」才展開，避免畫面太擠 */
function collapsible(zh, en, content, className) {
    return el("details", { className: "fold " + (className || "") }, [
        el("summary", null, [zh, en ? el("span", { className: "en-inline", text: en }) : null]), content]);
}

/* Google 地圖連結：只接受 https:// 開頭（後端也會檢查網域），用新分頁開啟、不帶 referrer。 */
function mapLink(url, text) {
    if (typeof url !== "string" || !url.startsWith("https://")) return null;
    return el("a", { className: "map-link", href: url, target: "_blank", rel: "noopener noreferrer", text: text || "📍 Google 地圖導航 Map" });
}

/* ---- PWA：註冊 Service Worker（16.2 起：離線時可查看自己的交通、開車行程與注意事項） ---- */
let deferredInstall = null;
if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
        navigator.serviceWorker.register("sw.js").catch(() => { /* 不支援或失敗時，網站照常運作 */ });
    });
}
// Android / 電腦的 Chrome、Edge：攔下安裝提示，改由側邊欄的「安裝 App」按鈕觸發
window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstall = event;
    document.dispatchEvent(new Event("pwa-installable"));
});
window.addEventListener("appinstalled", () => {
    deferredInstall = null;
    document.dispatchEvent(new Event("pwa-installable"));
});

function isStandalone() {
    return window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
}

function isIos() {
    return /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
}

async function promptInstall() {
    if (deferredInstall) {
        deferredInstall.prompt();
        await deferredInstall.userChoice.catch(() => null);
        deferredInstall = null;
        document.dispatchEvent(new Event("pwa-installable"));
        return;
    }
    if (isIos()) {
        showToast("iPhone / iPad：用 Safari 開啟，按下方的「分享」→「加入主畫面」。");
    } else {
        showToast("請在瀏覽器選單中選「安裝應用程式」或「加入主畫面」。");
    }
}

/* ---- 示範環境（17.4）：頁面最上方的橫幅與身分切換 ----
 * 只有後端回報 demo 時才出現；切換身分的 API 在非示範環境一律 404。 */
let demoIdentities = null;

async function mountDemoBar(session) {
    const current = session.is_admin ? "admin" : session.member ? String(session.member.id) : "";
    let bar = document.getElementById("demoBar");
    if (bar && session.demo_operator && !bar.querySelector("select option[value='admin']")) {
        bar.remove();  // 剛取得切換權限：重新建立
        bar = null;
    }
    if (bar) {
        const select = bar.querySelector("select");
        if (select && current) select.value = current;
        return;
    }
    const select = el("select", { className: "demo-select", "aria-label": "切換示範身分 Switch demo identity" },
        [el("option", { value: "", text: "選擇身分…" })]);
    const go = el("button", { type: "button", className: "btn btn-sm demo-go", text: "切換" });
    bar = el("div", { className: "demo-bar", id: "demoBar", role: "note" }, [
        el("p", { className: "demo-bar-text" }, [el("strong", { text: "示範環境 DEMO" }),
            el("span", { text: "所有姓名、電話與資料皆為虛構" })]),
        el("div", { className: "demo-switch" }, [el("span", { className: "demo-switch-label", text: "示範身分" }), select, go])
    ]);
    document.body.prepend(bar);
    if (!session.demo_operator) {
        // 只有用 Google 登入過的管理員（示範操作者）能切換身分；其他人照一般方式用個人碼登入
        bar.querySelector(".demo-switch").hidden = true;
        return;
    }
    try {
        demoIdentities = demoIdentities || (await Api.get("api/demo/identities")).members;
    } catch {
        bar.querySelector(".demo-switch").hidden = true;
        return;
    }
    select.append(el("option", { value: "admin", text: "管理員 Admin" }));
    for (const m of demoIdentities) {
        select.append(el("option", { value: String(m.id), text: m.name + (m.tags.length ? "（" + m.tags.join("、") + "）" : "") }));
    }
    select.value = current;
    go.addEventListener("click", async () => {
        if (!select.value || select.value === current) return;
        const toAdmin = select.value === "admin";
        go.disabled = true;
        await pushForgetDevice();  // 這台裝置的推播不要留在前一個身分
        clearOfflineData();
        try {
            await Api.post("api/demo/switch", { member_id: toAdmin ? null : Number(select.value) });
        } catch (error) {
            showToast(error.message);
            go.disabled = false;
            return;
        }
        location.href = toAdmin ? "admin.html" : "./";
    });
}
