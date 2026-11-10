# Demo 時用 F12 說明「事件 → 程式碼」對照表

> 行號以版本 18.0 為準；之後改版若行號變動，用 VS Code 的 Ctrl+F 搜尋表格裡的函式名或路徑即可找到。

## 共通概念（先講一次，後面每個操作都套用）

**前端 → 後端的固定路線**

```
使用者操作（click / change / submit）
  → 事件處理函式（site/js/*.js 的 addEventListener）
  → Api.get / post / put / del（site/js/api.js 第 9 行 request()）
      自動帶上 X-CSRF-Token（第 23 行）與 session cookie
  → 後端路由（app/routes_*.py 的 @router.xxx）
      先檢查：登入？權限？CSRF？輸入格式（Pydantic）？
  → 回傳 JSON → 前端用 textContent 重畫畫面（不使用 innerHTML，防 XSS）
```

**在 F12 找對應程式碼的三種方法**

1. **Elements → 選取按鈕 → 右側 Event Listeners**：看到綁定的事件與檔案行號。
2. **Network → 點請求 → Initiator**：看到是哪一行 JS 發出這個 API。
3. **Sources → 右側 Event Listener Breakpoints → 勾 Mouse › click**：點按鈕後，程式會停在處理函式。

---

## 一、個人碼登入

| 項目 | 內容 |
| --- | --- |
| 操作 | 首頁選名字、輸入個人碼，按「登入」 |
| 事件 | `submit`（`loginForm`） |
| 前端 | `site/js/app.js` 第 525 行綁定 → 第 68 行 `handleLogin()` → 第 77 行 `Api.post("api/login")` |
| Network | `POST api/login`，Payload：`{"member_id":…, "code":"…"}`，成功 200；錯誤 401；嘗試太多次 429 |
| 後端 | `app/routes_member.py` 第 64 行 `member_login()`：先 `check_csrf`，再用 `login_limiter`（`app/security.py` 第 38 行）限制嘗試次數 |
| 可以順便說明 | Application → Cookies：`<學號>_lodging_session`（demo）有 **HttpOnly、SameSite=Lax**，經過學校代理時還有 **Secure**、Path 是 `/<學號>/`。在 Console 輸入 `document.cookie`，看不到這個 cookie，因為它是 HttpOnly，JS 讀不到，可以防止 XSS 偷走登入狀態 |

## 二、球員選車（交通頁）

| 項目 | 內容 |
| --- | --- |
| 操作 | 交通頁某一段點選「搭 ○○ 的車」 |
| 事件 | radio 的 `change` |
| 前端 | `site/js/transport.js` 第 274 行 `renderLeg()` 產生選項 → 第 289 行 `input.addEventListener("change")` → 呼叫 `ctx.save`（第 63 行 `Api.put("api/transport/choice")`） |
| Network | `PUT api/transport/choice`，Payload：`{"date_id":…, "leg":"to_venue", "kind":"car", "car_id":…}` |
| 後端 | `app/routes_transport.py` 第 331 行 `choose()` → 第 263 行 `apply_choice()`（檢查座位、交通是否鎖定） |
| 可以順便說明 | 這是 **REST**：用 PUT 表示「設定這一段的交通方式」，重複送相同內容，結果一樣（冪等）。車滿時按鈕是 disabled，但**後端仍會再檢查一次**：前端可以被繞過，後端驗證才是真正的防線 |

## 三、駕駛設定集合時間地點、一鍵通知乘客

| 項目 | 內容 |
| --- | --- |
| 操作 | 我的開車行程 → 填集合時間、勾校內／校外、填地點 →「儲存」→「通知乘客」 |
| 事件 | 按鈕 `click` |
| 前端 | `site/js/transport.js` 第 425 行 `meetEditor()`：第 442 行 `Api.put("api/transport/my-car/meet")`、第 462 行 `Api.post(".../meet/notify")` |
| Network | `PUT api/transport/my-car/meet`（Payload 有 `campus:"out"`）→ `POST api/transport/my-car/meet/notify`，回傳 `{"sent": 乘客人數}` |
| 後端 | `app/routes_transport.py` 第 410 行（儲存，非出發路段的 campus 一律清空）、第 433 行（通知） |
| 可以順便說明 | 時間格式 `HH:MM`、`campus` 只能是 in／out／空白，由 Pydantic（`app/schemas.py` 的 `MeetIn`）在後端驗證。可以在 Console 故意送錯的值給老師看，會得到 **422** |

## 四、住宿負責人標記付款、設定代付

| 項目 | 內容 |
| --- | --- |
| 操作 | 住宿費頁 → 某人「標記已付」；最下方「代付住宿費」新增一筆 |
| 事件 | 按鈕 `click`、代付表單 `submit` |
| 前端 | `site/js/payments.js` 第 15 行 `renderPayments()`；第 110 行 `Api.post("api/payments/" + id)`；第 176 行 `sponsorForm()` → 第 208 行 `Api.post("api/payments/sponsors")` |
| Network | `POST api/payments/{成員id}`、`POST api/payments/sponsors`（Payload：代付人、被代付人、金額或 `null`＝全額） |
| 後端 | `app/routes_payments.py` 第 87 行（標記付款）、第 52 行（新增代付，並通知雙方）；金額計算在 `app/services.py` 第 143 行 `member_costs()` 與第 182 行 `apply_sponsors()` |
| 可以順便說明 | **權限在後端判斷**：兩個路由都掛 `current_lodging_manager`（`app/security.py` 第 280 行）。用示範身分切成一般球員，在 Console 直接呼叫 API 會得到 **403**（見第九節）。另外，`/sponsors` 必須寫在 `/{member_id}` 前面，否則 `sponsors` 會被當成成員 id 去比對 |

## 五、發通知、回覆、快速反應

| 項目 | 內容 |
| --- | --- |
| 操作 | 通知頁：發一則公告 → 用另一個身分「回覆」或按「👍 收到」 |
| 事件 | 表單 `submit`、按鈕 `click` |
| 前端 | `site/js/messages.js` 第 308 行 `composeForm` submit → 第 319 行 `Api.post("api/messages")`；第 274 行 `openReply()` → 第 291 行 `/reply`；第 241 行 `/react` |
| Network | `POST api/messages`、`POST api/messages/{id}/reply`、`POST api/messages/{id}/react` |
| 後端 | `app/routes_messages.py` 第 275 行（發送：誰能發給全體／駕駛，由後端判斷）、第 299 行（回覆：收件人由**後端決定**，前端無法指定）、第 335 行（反應） |
| 可以順便說明 | 訊息內容含 `<b>` 之類的標籤也只會顯示成文字，因為全站都用 `textContent`（`site/js/api.js` 第 2 行註解、第 170 行）。發送成功後還會觸發 Web Push（`app/push.py`） |

## 六、管理員上傳球衣圖片

| 項目 | 內容 |
| --- | --- |
| 操作 | 注意事項 → 球衣樣式 →「上傳圖片」 |
| 事件 | 檔案 input 的 `change` |
| 前端 | `site/js/notices.js` 第 147 行 `jerseyTools()` → 第 151 行 `change` → 先 `shrinkImage()` 在瀏覽器縮圖 → 第 159 行 `Api.upload()` |
| Network | `PUT api/notices/jersey/dark`，Request 的 Content-Type 是 `image/jpeg`；再看 `GET api/notices/jersey/dark?v=…` 的 Response 是 `image/webp` |
| 後端 | `app/routes_notices.py` 第 71 行（只限管理員、限制 5 MB）→ `app/images.py` 第 23 行 `to_webp()`：依**檔案內容**判斷格式、重新壓縮、去除 EXIF |
| 可以順便說明 | 不相信副檔名與瀏覽器宣稱的格式；把文字檔改名成 .jpg 上傳會得到 **422** |

## 七、使用說明分頁切換（對比：沒有 Network 請求）

| 項目 | 內容 |
| --- | --- |
| 操作 | 使用說明 → 點「駕駛」分頁 |
| 事件 | 連結 `click`（被 `preventDefault()` 攔下） |
| 前端 | `site/js/manual.js` 第 286 行 click → 第 291 行 `history.pushState()` → 第 259 行 `showGuide()` 原地重畫；第 242 行 `popstate` 處理上一頁 |
| Network | **沒有任何新的請求**，網址卻變成 `manual.html?guide=driver` |
| 可以順便說明 | 這就是 **SPA 式的客戶端路由**；對比其他頁面（MPA）每次換頁，Network 都會出現新的 `.html` 與 API 請求。可以把兩者並排給老師看 |

## 八、示範身分切換（demo 專用）

| 項目 | 內容 |
| --- | --- |
| 操作 | 頁面頂端「示範身分」選人 →「切換」 |
| 前端 | `site/js/api.js` 第 374 行 `mountDemoBar()` → 第 411 行 click → 第 418 行 `Api.post("api/demo/switch")` |
| Network | `POST api/demo/switch` |
| 後端 | `app/demo.py` 第 124 行；`demo_only` 檢查：必須是示範環境、示範資料庫，而且**這個瀏覽器用 Google 登入過管理員** |
| 可以順便說明 | 換一個沒登入的分頁（或無痕視窗）打開，看不到切換選單；在 Console 直接呼叫 API 也只會得到 **403**。正式網站呼叫則是 **404** |

---

## 九、資安現場示範（Console 操作）

先用示範身分切成**一般球員**，在 Console 輸入（第一次貼上可能要先打 `allow pasting`）：

```js
// 1) 沒帶 CSRF token 的寫入請求 → 403（後端 app/security.py 第 96 行 check_csrf）
fetch("api/payments/1", { method: "POST", headers: { "Content-Type": "application/json" }, body: '{"paid":true}' })
  .then(r => console.log(r.status));

// 2) 帶了 CSRF token，但身分是一般球員 → 403（權限在後端判斷，不是靠把按鈕藏起來）
fetch("api/session").then(r => r.json()).then(s =>
  fetch("api/payments/1", { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": s.csrf }, body: '{"paid":true}' })
).then(r => console.log(r.status));

// 3) 格式錯誤 → 422（Pydantic 驗證）
fetch("api/session").then(r => r.json()).then(s =>
  fetch("api/transport/my-car/meet", { method: "PUT", headers: { "Content-Type": "application/json", "X-CSRF-Token": s.csrf },
    body: JSON.stringify({ date_id: 1, leg: "to_venue", time: "25:99", place: "x" }) })
).then(r => console.log(r.status));
```

**其他可以秀的地方**

- **Network → 任一頁面 → Response Headers**：`Content-Security-Policy`（`app/main.py` 第 49 行）。說明：不允許行內 script，所以就算被塞進 `<script>` 也不會執行。
- **Application → Service Workers**：`sw.js` 的版本；**Cache Storage** 的名稱前綴 `club-lodging:/學號/:`，避免和同網域的同學互相清掉快取。
- **Application → Manifest**：APP 名稱、圖示，也就是「安裝到主畫面」的設定來源。

---

## 練習建議

1. 每一節先在 **Elements → Event Listeners** 找到函式，再看 **Network** 的請求，最後打開後端檔案對到 `@router` 那一行。三個地方串起來講一次，大約 1 分鐘。
2. 老師臨時指定別的按鈕時：**Sources → Event Listener Breakpoints → click**，點一下就停在處理函式，再按 F10 一步步往下執行，看它呼叫哪個 API。
3. 被問到「為什麼這樣寫」時，優先講三個原則：**後端驗證輸入、後端判斷權限、前端只用 textContent**。
