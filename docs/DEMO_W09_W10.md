# W09（OAuth、登入、Token）與 W10（Session／Cookie）在本專案的實作對照

> 行號以版本 18.0 為準。每一節的格式是：**講義觀念 → 我們怎麼做（檔案:行號）→ F12 怎麼展示 → 老師可能怎麼問**。
> 最後一節列出**目前還沒做到、可能被問倒的地方**，誠實說明比硬拗好。

---

## W09-1　Authentication（你是誰）vs. Authorization（你能做什麼）

**我們怎麼做**

| | 一般成員 | 管理員 |
| --- | --- | --- |
| Authentication | 個人碼登入：`app/routes_member.py` 第 64 行 `member_login()` | Google 登入：`app/routes_auth.py` 第 25、35 行 |
| Authorization | 身分（球員／教練／接送駕駛）＋職位（社長、住宿負責人、交通負責人）→ 權限集合：`app/security.py` 第 261 行 `manager_dependency()` | Email 必須在 `.env` 的 `ADMIN_EMAILS` 名單內（第 42 行），而且 session 上的管理員版本號要等於資料庫目前的版本號（`app/security.py` 第 111 行） |

- **401 與 403 分開**，和講義第 4 節一致：沒登入或登入已失效 → **401**（`app/security.py` 第 183、188 行）；有登入但沒權限 → **403**（`manager_dependency`）。
- **登入成功不代表擁有所有權限**：例如社長可以看住宿費，但不能標記付款（只有住宿負責人能）。

**F12 展示**：用示範身分切成一般球員，在 Console 呼叫 `POST api/payments/1` → 403（見 `DEMO_DEVTOOLS.md` 第九節）。

**可能的提問**：「學生 A 能不能改 API 參數看學生 B 的資料？」（講義 W09 課後思考第 3 題）
> 不能。成員自己的資料 API（`/api/transport`、`/api/board`、`/api/attendance`）**沒有 member_id 參數**，一律從 session 取得「你是誰」。會帶 member_id 的 API（例如 `/api/payments/{member_id}`、交通負責人代改選擇）都要求負責人權限，在後端檢查。

---

## W09-2　OAuth 2.0／OIDC：Google 登入

**流程對應**（講義第 3 節的 6 步）

1. 點「管理員登入」→ `GET auth/google/login`（`app/routes_auth.py` 第 25 行）
2. 後端用 Authlib 產生 Google 授權網址，**附上隨機 `state`**（防止 OAuth 登入被 CSRF），導向 Google
3–4. Google 確認身分、使用者同意
5. Google 導回 `auth/google/callback`（第 35 行），Authlib 驗證 `state`、用授權碼換 token、驗證 ID token 的簽章
6. 後端檢查 `email_verified` 且 Email 在管理員名單（第 42 行）→ `grant_admin()` 寫入 session（`app/security.py` 第 127 行）

- **只要求 `openid email` 兩個 scope**（第 20 行）：只拿 Email，不拿姓名、大頭照，也不讀任何 Google 資料。這對應個資法的**資料最小化**。
- **網站不知道 Google 密碼**，也不會把 Google 的 access token 存起來；登入後就只用我們自己的 session。
- `GOOGLE_CLIENT_SECRET` 只放在 `.env`／Render 環境變數，前端完全看不到（W06「不要把 Secret 放進 Frontend」）。

**F12 展示**：Network 勾「Preserve log」再按管理員登入，可以看到 `auth/google/login`（302）→ `accounts.google.com`（網址裡有 `client_id`、`scope=openid email`、`state`）→ 回到 `auth/google/callback?code=…&state=…`（302）→ `admin.html`。

**可能的提問**：「OAuth 和 OIDC 差在哪？」
> OAuth 2.0 是「授權存取資源」；OIDC 在它之上加了 **ID token**，用來「確認使用者是誰」。我們只需要確認是誰，所以要求 `openid` scope，用的是 OIDC。

---

## W09-3／W10-2　Session、Token、JWT：我們用哪一種？

**重點（請先弄清楚，這題很可能被問）**

我們用的是 Starlette 的 `SessionMiddleware`（`app/main.py` 第 32–33 行）。它**不是**「伺服器存資料、瀏覽器只存 Session ID」的傳統做法，而是：

```
Cookie 內容 = base64(JSON 資料) + 時間戳 + HMAC 簽章（用 .env 的 SECRET_KEY）
JSON 資料例如：{"member_id": 7, "member_ver": 0, "csrf": "…", "mode": "member"}（管理員另有 admin_email、admin_ver）
```

所以它其實**比較接近講義的 JWT**：資料放在使用者端、靠簽章防竄改、伺服器不用存每個人的 session。

| 講義的比較 | 我們的情況 |
| --- | --- |
| 有數位簽章，能發現竄改 | ✅ 改了內容簽章就對不上，伺服器當作沒登入 |
| **簽章 ≠ 加密**，內容看得到 | ⚠️ 拿到 cookie 的人可以 base64 解碼看到內容（見下方 F12 展示）。所以裡面**不放密碼、個人碼**，只放成員 id、版本號、CSRF token、模式；管理員多一個 Email |
| 需要額外的撤銷機制 | ✅ 18.0 起兩邊都有版本號：<br>成員：`token_version`，**登出**或管理員「重設個人碼」時 +1（`app/routes_member.py` 第 82 行、`app/routes_admin.py` 第 152 行），舊 session 立刻失效（`app/security.py` 第 185 行）<br>管理員：`admin_session_ver`，**管理員登出**時 +1（`app/security.py` 第 134 行），所有裝置上的管理員 session 一起失效 |
| 被偷走可以冒用 | 用 HttpOnly 防止 JS 讀取、Secure 防止明碼傳輸、14 天後過期 |

**F12 展示：簽章不等於加密**（只用示範資料，不要對正式網站的 cookie 做）
1. Application → Cookies → 複製 `lodging_session` 的值
2. Console 輸入 `atob("貼上的值".split(".")[0])`，可以看到 JSON 內容
3. 說明：看得到，但改不了；這就是為什麼 cookie 裡不放敏感資料

**可能的提問**：「HTTP 是 stateless，你的網站怎麼知道下一個請求是同一個人？」
> 登入成功時伺服器回 `Set-Cookie: lodging_session=…`，之後瀏覽器每個請求都自動帶這個 cookie；伺服器驗證簽章，從裡面讀出 member_id。

---

## W10-3　Cookie vs. LocalStorage vs. SessionStorage

| 存什麼 | 存在哪裡 | 為什麼 |
| --- | --- | --- |
| 登入狀態 | **Cookie**（HttpOnly） | 會自動隨請求送出；JS 讀不到，XSS 偷不走 |
| 側邊欄展開狀態 `navOpen`、推播裝置是否已綁定 `pushClaimed` | **SessionStorage** | 只是介面便利，關掉分頁就清掉也沒關係 |
| 離線查看的交通資料 | Service Worker 的 **Cache Storage** | 登出、換人時清除（`site/sw.js`） |
| 任何 token、密碼 | **都不放在 LocalStorage／SessionStorage** | 講義：放在 Storage 的 token 可能被 XSS 讀走 |

**F12 展示**：Application → Local Storage 是空的；Session Storage 只有 `navOpen`；Cookies 只有 `lodging_session`。Console 輸入 `document.cookie` 回傳空字串。

---

## W10-4　Cookie 屬性

`Set-Cookie: lodging_session=…; path=/; Max-Age=1209600; httponly; samesite=lax`（正式環境再加 `secure`；demo 時名稱是 `<學號>_lodging_session`、Path 是 `/<學號>/`）

| 屬性 | 我們的設定 | 說明 |
| --- | --- | --- |
| Domain | **不設定**（Host-only） | 只送回 `club-lodging.onrender.com`，不會送到其他子網域 |
| Path | 正式：`/`；**demo：`/<學號>/`** | demo 網址是全班共用同一個 host，限定 Path 才不會送到同學的 app（`app/demo.py` 的 `ProxyCookieMiddleware`），正好是講義第 4 節最後的建議 |
| 名稱 | 正式：`lodging_session`；**demo：`<學號>_lodging_session`** | 18.0 起依講義第 4 節的命名建議加上學號前綴（`app/config.py` 的 `SESSION_COOKIE`）：就算同學的 app 把 cookie 路徑設成 `/`，名稱也不會撞到 |
| Secure | 正式、經過學校代理的 demo：有 | 只走 HTTPS |
| HttpOnly | 有 | JS 讀不到 |
| SameSite | Lax | 跨站的 POST 不帶 cookie |
| Max-Age | 14 天 | 過期要重新登入 |

**F12 展示**：Application → Cookies 看各欄位；Network → 任一 API → Request Headers → `Cookie:`；登入那個請求的 Response Headers → `Set-Cookie:`。

**可能的提問**：「HttpOnly 是不是代表伺服器收不到？」（課後思考第 2 題）
> 不是。HttpOnly 只是 JS 讀不到，瀏覽器仍會自動送給伺服器。所以 Domain、Path 的範圍才重要。

---

## W10-6／7　CSRF 防護（講義三種方法都有用）

**方法 A：SameSite=Lax**（`app/main.py` 第 33 行）

**方法 B：CSRF Token**
- 產生：登入或第一次取得 session 時，`secrets.token_urlsafe(32)` 存進 session（`app/security.py` 第 88 行 `ensure_csrf`）
- 前端取得：`GET api/session` 回傳 `csrf`；`site/js/api.js` 第 23 行在**每個寫入請求**的標頭加 `X-CSRF-Token`
- 後端驗證：`app/security.py` 第 96 行 `check_csrf()`，用 `hmac.compare_digest` 比對（避免時間差攻擊）；GET／HEAD 不檢查，所以**改資料的操作一律不用 GET**
- 攻擊網站拿不到這個 token：因為同源政策，別的網站不能讀 `api/session` 的回應

**方法 C：驗證 Origin**（18.0）
- `app/security.py` 第 157 行 `check_origin()`，在 `check_csrf()` 一開始呼叫：瀏覽器送出寫入請求時會自動附 `Origin`（網頁無法偽造），必須是本網站的主機，否則 403
- 「本網站」= 網址列上的主機（`Host`）；demo 經過學校 IIS 時 Host 可能被改成內部 IP，所以另外允許 `.env` 的 `DEMO_HOST`
- 沒有 Origin 的請求（舊瀏覽器、curl）不擋，仍有 CSRF token 與 SameSite 把關：這是多層防護中的一層，不取代前兩層

**F12 展示**：Network → 任一 POST／PUT → Request Headers 有 `X-CSRF-Token`；在 Console 不帶標頭送 POST → 403。
在 Network 點任一 POST，Request Headers 裡的 `Origin:` 就是後端比對的值。

**可能的提問**：「CSRF 攻擊者需要知道 Session ID 嗎？」（課後思考第 6 題）
> 不需要，CSRF 是利用瀏覽器「自動帶 cookie」。所以光有登入 cookie 不夠，還要附上攻擊者拿不到的 CSRF token。

---

## W09-6　個資法

| 條文 | 我們的做法 |
| --- | --- |
| 第 5 條：必要範圍、資料最小化 | 成員只存姓名、個人碼（雜湊）、身分；電話**選填**；Google 只拿 Email，而且**不存進資料庫**（只在 session） |
| 依權限限制存取 | 電話簿分級：社長、副社長所有人看得到；住宿負責人只有一起訂房的人看得到；同車駕駛與乘客只在交通安排完畢、比賽當天與前一天看得到（`app/phonebook.py`） |
| 不保存超過必要的時間 | 通知 180 天後、所有人都讀過就自動刪除（`app/notify.py` 的 `cleanup_old_messages`） |
| 不任意公開 | 鎖定畫面的推播預設只顯示「你有一則新通知」，本人自己選才顯示內容 |
| 第 3 條：查詢、更正、刪除 | 成員可以自己修改或清空電話（電話簿頁）；其他資料由管理員修改或刪除成員 |
| 第 8 條：告知 | ⚠️ 目前沒有隱私權告知，見最後一節 |
| 管理員也看不到私訊 | 16.2.4 起，管理員只看得到給負責人的系統通知 |

---

## W10 反思：登出與公用電腦

- 成員登出：`POST api/logout`（`app/routes_member.py` 第 82 行），要求 CSRF token；**伺服器端把這個人的版本號 +1**，所以登出前被複製走的 cookie、同一人其他裝置的登入都會失效（個人碼不變，下次照常登入）；Service Worker 同時清除離線資料快取
- 管理員登出：`POST auth/admin-logout`（`app/routes_auth.py` 第 50 行），**管理員版本號 +1**，所有裝置上的管理員 session 一起失效
- 這正是講義最後說的「安全登出不應只是前端刪除 Cookie，後端也應讓 Session 或可撤銷的登入憑證失效」

**F12 展示**：登入後在 Application → Cookies 複製 cookie 值，登出，再用另一個瀏覽器（或無痕視窗）手動把舊值貼回 cookie，重新整理 → 會被要求重新登入。

---

## 18.0 已補上的三點

1. ✅ 登出時讓伺服器端的舊憑證失效（成員、管理員都有）
2. ✅ demo 的 cookie 名稱加上學號前綴
3. ✅ 驗證 Origin 標頭（CSRF 方法 C）

## ⚠️ 目前還沒做到的地方

1. **沒有隱私權告知**（個資法第 8 條）。
   可改：登入頁加一段「蒐集哪些資料、用途、誰看得到、保存多久、如何更正刪除」的說明，電話簿填寫處也加一行用途說明。
