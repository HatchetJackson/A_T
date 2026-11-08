/* Service Worker（版本 16.1）：目前只讓網站可以「加入主畫面」，不快取任何資料，
 * 所有請求照常向伺服器取得，所以不會看到舊資料。離線查看會在 16.2 加入。 */
"use strict";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
