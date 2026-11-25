/* Service Worker（版本 16.2，17.3 加入球衣圖片）：離線時仍能查看「自己的」交通安排、開車行程、注意事項與比賽資訊。
 *
 * 原則：
 * - 一律「網路優先」：有網路時永遠拿伺服器的最新資料，只有連不上時才用快取，所以平常不會看到舊資料。
 * - 只快取白名單內的 API（自己的交通、注意事項、登入狀態），電話簿、付款、管理、通知等一律不快取。
 * - 登入狀態快取前先移除 CSRF token；登出、換人登入、切換模式時清除所有資料快取。
 * - 離線時不能修改任何東西（寫入請求不經過快取，直接失敗）。
 */
"use strict";

const VERSION = "18.3.2";
// 17.4：快取名稱加上網站路徑。課堂 Demo 的網址是全班共用同一個網域（/學號/），
// 同網域的快取是共用的，加上前綴才不會清到別人的快取，別人也不會清到我們的。
const PREFIX = "club-lodging:" + new URL(self.registration.scope).pathname + ":";
const SHELL = PREFIX + "shell-" + VERSION;   // 頁面、CSS、JS、圖示
const DATA = PREFIX + "data-v1";            // 白名單 API 的最後一次成功回應

// 離線可以打開的頁面
const OFFLINE_PAGES = ["transport.html", "driving.html", "notices.html", "tactics.html", "manual.html", "offline.html"];
const SHELL_FILES = [
    ...OFFLINE_PAGES,
    "css/style.css",
    "js/api.js", "js/nav.js", "js/transport.js", "js/payments.js", "js/notices.js", "js/tactics.js", "js/manual.js",
    "manifest.webmanifest", "favicon.ico",
    "icons/icon-192.png", "icons/icon-512.png", "icons/favicon-32.png", "icons/apple-touch-icon.png"
];
// 可以快取的 API（只有讀取，而且只是這個人自己的資料）
const DATA_APIS = ["api/session", "api/transport", "api/notices", "api/tactics"];  // 18.3：球場邊沒網路也能看戰術板
// 這些請求代表登入身分改變：先清掉資料快取
const IDENTITY_CHANGES = ["api/logout", "api/login", "api/mode", "auth/logout"];

const scope = new URL(self.registration.scope);
const rel = (url) => url.pathname.startsWith(scope.pathname) ? url.pathname.slice(scope.pathname.length) : null;

self.addEventListener("install", (event) => {
    event.waitUntil((async () => {
        const cache = await caches.open(SHELL);
        // 逐一加入，某個檔案失敗不影響其他檔案
        await Promise.all(SHELL_FILES.map((f) => cache.add(new Request(f, { cache: "reload" })).catch(() => null)));
        await self.skipWaiting();
    })());
});

self.addEventListener("activate", (event) => {
    event.waitUntil((async () => {
        for (const key of await caches.keys()) {
            // 只清自己的舊版快取。16.2～17.3 用的是沒有前綴的名稱（shell-x.x、data-v1），
            // 只會出現在正式網站（掛在根目錄 /），所以只有在根目錄時才清這些舊名稱
            const legacy = scope.pathname === "/" && (/^shell-\d/.test(key) || key === "data-v1");
            const ours = key.startsWith(PREFIX) || legacy;
            if (ours && key !== SHELL && key !== DATA) await caches.delete(key);
        }
        await self.clients.claim();
    })());
});

/* ---- 推播（17.0）：伺服器送來的內容已加密，瀏覽器解密後交給這裡顯示 ---- */
self.addEventListener("push", (event) => {
    let data = {};
    try { data = event.data ? event.data.json() : {}; } catch { data = {}; }
    const title = typeof data.title === "string" ? data.title.slice(0, 60) : "暨大足球系統";
    const body = typeof data.body === "string" ? data.body.slice(0, 200) : "你有一則新通知";
    // 只允許開啟本網站的頁面
    const url = typeof data.url === "string" && /^[a-z0-9-]+\.html(\?box=(system|messages))?$/.test(data.url) ? data.url : "messages.html";
    const tasks = [self.registration.showNotification(title, {
        body, tag: typeof data.tag === "string" ? data.tag.slice(0, 40) : undefined,
        icon: "icons/icon-192.png", badge: "icons/favicon-32.png", data: { url }
    })];
    // App 圖示右上角的未讀數（iPhone、電腦顯示數字；Android 由系統依通知顯示小點）
    if (Number.isInteger(data.badge) && data.badge >= 0 && "setAppBadge" in navigator) {
        tasks.push((data.badge > 0 ? navigator.setAppBadge(Math.min(data.badge, 999)) : navigator.clearAppBadge()).catch(() => null));
    }
    event.waitUntil(Promise.all(tasks));
});

self.addEventListener("notificationclick", (event) => {
    event.notification.close();
    const target = new URL(event.notification.data?.url || "messages.html", self.registration.scope).href;
    event.waitUntil((async () => {
        const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
        for (const w of wins) {
            if (w.url.startsWith(self.registration.scope)) {
                await w.focus();
                return w.navigate(target).catch(() => null);
            }
        }
        return self.clients.openWindow(target);
    })());
});

self.addEventListener("message", (event) => {
    if (event.data === "clear-data") event.waitUntil(caches.delete(DATA));
});

self.addEventListener("fetch", (event) => {
    const url = new URL(event.request.url);
    if (url.origin !== self.location.origin) return;
    const path = rel(url);
    if (path === null) return;

    if (event.request.method !== "GET") {
        if (IDENTITY_CHANGES.includes(path)) {
            event.respondWith(caches.delete(DATA).then(() => fetch(event.request)));
        }
        return;  // 其他寫入：不處理，離線時自然失敗
    }
    if (path === "auth/logout") {
        event.respondWith(caches.delete(DATA).then(() => fetch(event.request)));
        return;
    }
    if (path.startsWith("api/")) {
        // 17.3：球衣圖片也可離線查看（注意事項頁）
        if (DATA_APIS.includes(path) || /^api\/notices\/jersey\/(dark|light)$/.test(path)) event.respondWith(apiNetworkFirst(event.request, path));
        return;  // 其他 API 一律不快取
    }
    if (path.startsWith("auth/")) return;
    if (event.request.mode === "navigate") {
        event.respondWith(pageNetworkFirst(event.request, path));
        return;
    }
    event.respondWith(staticNetworkFirst(event.request));
});

async function apiNetworkFirst(request, path) {
    // 球衣圖片網址帶 ?v=版本，快取時不看版本，只保留最新一張
    const key = path.startsWith("api/notices/jersey/") ? new URL(path, self.registration.scope).href : request;
    try {
        const response = await fetch(request);
        if (path === "api/session") {
            const data = await response.clone().json().catch(() => null);
            if (!data || !data.member || data.is_admin) {
                // 沒有登入成員（或是管理員模式）：不保留任何個人資料
                await caches.delete(DATA);
                return response;
            }
            const safe = { ...data, csrf: "" };  // 不把 CSRF token 存起來
            await putData(request, new Response(JSON.stringify(safe), { headers: { "Content-Type": "application/json" } }));
        } else if (response.ok) {
            await putData(key, response.clone());
        } else if (response.status === 404 && key !== request) {
            await (await caches.open(DATA)).delete(key);  // 圖片已被刪除
        }
        return response;
    } catch {
        const cache = await caches.open(DATA);
        const hit = await cache.match(key);
        if (hit) return hit;
        return new Response(JSON.stringify({ detail: "目前離線，沒有可顯示的資料 / Offline" }),
            { status: 503, headers: { "Content-Type": "application/json" } });
    }
}

async function putData(request, response) {
    // 加上存檔時間，讓頁面可以顯示「這是某某時間的資料」
    const body = await response.arrayBuffer();  // 用位元組保存，圖片才不會壞掉
    const headers = new Headers(response.headers);
    headers.set("X-Offline-Saved-At", new Date().toISOString());
    headers.delete("Set-Cookie");
    const cache = await caches.open(DATA);
    await cache.put(request, new Response(body, { status: 200, headers }));
}

async function pageNetworkFirst(request, path) {
    const page = path === "" ? "index.html" : path;
    try {
        const response = await fetch(request);
        if (response.ok && OFFLINE_PAGES.includes(page)) (await caches.open(SHELL)).put(page, response.clone());
        return response;
    } catch {
        const cache = await caches.open(SHELL);
        if (OFFLINE_PAGES.includes(page)) {
            const hit = await cache.match(page);
            if (hit) return hit;
        }
        // 其他頁面離線時不能用：顯示離線說明頁
        return (await cache.match("offline.html")) || new Response("Offline", { status: 503 });
    }
}

async function staticNetworkFirst(request) {
    try {
        const response = await fetch(request);
        if (response.ok) (await caches.open(SHELL)).put(request, response.clone());
        return response;
    } catch {
        const hit = await caches.match(request, { cacheName: SHELL, ignoreSearch: true });
        return hit || new Response("", { status: 504 });
    }
}
