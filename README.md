# 比賽住宿登記系統

社團比賽用的住宿統計與分房網站。FastAPI 後端 + 原生 HTML/CSS/JS 前端，部署在 Render，資料存在 Neon Postgres。

## 權限設計

| 角色 | 登入方式 | 可以做的事 |
| --- | --- | --- |
| 管理員（你） | Google 登入，email 必須在 `ADMIN_EMAILS` | 設定階段、旅館、日期、成員、房型、房間；看所有人資料與未填名單 |
| 成員 | 選名字 + 管理員發的 6 碼個人碼 | 填自己的出席；看自己「一起訂」那幾天的名單與分房；選房 |

所有權限都在後端檢查，前端隱藏按鈕只是介面。

## 三個階段

1. **規劃中**：旅館未定，頁面顯示每天「一起訂／自己訂／當日返回／未填寫」人數，一起訂的人可看到同伴名單。
2. **開放選房**：必須先填旅館名稱。成員在自己一起訂的日期點房間加入、換房、離開。
3. **鎖定名單**：出席與房間都不能再改（送出訂房名單前切換）。

## 資安對照（Web Programming 講義）

- 機密只放環境變數 / `.env`，`.gitignore` 已排除 `.env`；Google Client Secret 只在後端。
- Pydantic 驗證所有輸入；前端驗證只是提示（W08）。
- 全部用 `textContent` / `createElement` 輸出，專案內沒有 `innerHTML`（W08 XSS）。
- CSP 禁止 inline script，只允許同源腳本。
- Session cookie：HttpOnly、SameSite=Lax、正式環境 Secure（W10）。
- 所有寫入請求檢查 `X-CSRF-Token`（W10 CSRF）。
- 個人碼以 PBKDF2 雜湊儲存，明碼只在產生時顯示一次；重設後舊 session 立即失效。
- 登入失敗限流：同 IP 或同名字 10 分鐘內失敗 8 次即暫停（W11）。
- 選房容量在後端以資料庫鎖（`SELECT ... FOR UPDATE`）檢查，避免兩人搶同一床位；同一人同一天只能在一間房（資料庫 unique 約束）。
- 某天改成「自己訂／當日返回／沒去」時自動移出當天房間。
- 正式環境關閉 `/docs`。

## 本機執行

```bash
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env          # macOS/Linux: cp
uvicorn app.main:app --reload --port 7777
```

未設定 `DATABASE_URL` 時自動使用本機 SQLite（`local.db`）。本機要測管理頁，需在 Google Cloud Console 的 OAuth 用戶端加入重新導向 URI `http://localhost:7777/auth/google/callback`。

測試：`pip install pytest && python -m pytest -q tests`

## 部署步驟

### 1. Neon（資料庫）
1. 到 neon.com 註冊 → 建立 Project（Region 選 Singapore 離台灣最近）。
2. 在 Connection Details 複製連線字串（`postgresql://...?sslmode=require`）。

### 2. Google OAuth
1. Google Cloud Console → API 和服務 → 憑證 → 建立 OAuth 用戶端 ID（網頁應用程式）。
2. 已授權的重新導向 URI：`https://<你的服務名稱>.onrender.com/auth/google/callback`（Render 建好後才知道網址，可回來補）。
3. OAuth 同意畫面維持「測試」狀態即可，把你自己的 Google 帳號加入測試使用者。

### 3. Render（主機）
Render 需要從 Git repo 部署。可以建立 **Private** GitHub repo，不必公開。
1. 推上 private repo（確認 `.env` 沒有被加入：`git status` 不應出現 `.env`）。
2. Render → New → Blueprint → 選這個 repo（會讀 `render.yaml`）。
3. 填入環境變數：`DATABASE_URL`（Neon）、`GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET`、`ADMIN_EMAILS`。`SECRET_KEY` 會自動產生。
4. 部署完成後開 `https://<服務>.onrender.com/admin.html` 登入。

### 4. 開始使用
1. 新增比賽日期 → 貼上成員名單 → 把個人碼私訊給每個人（只顯示一次）。
2. 把首頁連結丟到社團群組。
3. 旅館確定後：新增房型 → 每天新增房間 → 填旅館資訊 → 切到「開放選房」。
4. 大家選完後切到「鎖定名單」再去訂房。

## 已知限制

- Render 免費方案閒置 15 分鐘會休眠，之後第一次開啟要等約一分鐘。
- Neon 免費方案閒置會暫停運算，下一次查詢會自動喚醒（約幾百毫秒）。
- 登入限流存在記憶體中，服務重啟後歸零（社團規模可接受）。
- 名字下拉選單任何拿到連結的人都看得到（但沒有個人碼無法登入）。
