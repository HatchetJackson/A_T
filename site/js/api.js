/* 共用工具：API 呼叫與安全的 DOM 建立。
 * 規則：所有資料一律用 textContent 寫入畫面，全專案不使用 innerHTML（W08 XSS）。 */
"use strict";

const Api = (() => {
    let csrfToken = "";

    async function request(method, path, body) {
        const options = {
            method,
            credentials: "same-origin",
            headers: { "Accept": "application/json" }
        };
        if (method !== "GET") {
            options.headers["X-CSRF-Token"] = csrfToken;
        }
        if (body !== undefined) {
            options.headers["Content-Type"] = "application/json";
            options.body = JSON.stringify(body);
        }
        // 相對路徑：部署在子路徑下也能運作（講義 W03 Q2）
        const response = await fetch(path, options);
        let data = null;
        try { data = await response.json(); } catch { data = null; }
        if (!response.ok) {
            const error = new Error(readError(data, response.status));
            error.status = response.status;
            throw error;
        }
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
        return info;
    }

    return {
        loadSession,
        get: (p) => request("GET", p),
        post: (p, b) => request("POST", p, b ?? {}),
        put: (p, b) => request("PUT", p, b),
        del: (p) => request("DELETE", p)
    };
})();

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
