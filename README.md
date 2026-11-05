# 比賽住宿與交通登記系統

社團外出比賽用的住宿統計、分房與交通登記網站。FastAPI 後端 + 原生 HTML/CSS/JS 前端，部署在 Render，資料存在 Neon Postgres。成員頁面為中英雙語。

## 頁面

| 頁面 | 網址 | 給誰用 |
| --- | --- | --- |
| 住宿 | `/` | 所有成員（登入後先看到這頁） |
| 交通 | `/transport.html` | 所有成員；管理員與檢視者另有交通管理區塊 |
| 管理 | `/admin.html` | 管理員 |

住宿頁與交通頁上方有「住宿／交通」切換鈕，登入一次即可切換。兩頁的比賽日都是一次顯示一天，可用上一天／下一天、下拉選單或手機左右滑動切換，並記住目前看到的日期。

## 身分與權限

| 身分 | 登入方式 | 權限 |
| --- | --- | --- |
| 管理員 | Google 登入（email 在 `ADMIN_EMAILS`） | 全部設定；住宿與交通的所有管理功能 |
| 檢視者 | 成員登入（管理員在成員名單勾選） | 一般成員權限＋住宿付款管理＋交通管理 |
| 球員 | 選名字＋6 碼個人碼 | 填出席、選房、選交通、看自己的費用 |
| 教練／領隊 | 同球員 | 同球員，但不計入「出賽球員」人數 |

所有權限都在後端檢查，前端隱藏按鈕只是介面。

## 住宿

### 出席選項
- 隔天也有比賽的日期「當晚需要住宿」，選項為：和大家一起訂、自己訂、當日返回、沒有去。選一起訂或自己訂時，可再勾「這天只住宿，不去比賽」。
- 單日比賽與最後一天不需住宿，選項只有：會去、沒有去。
- 新增日期後，所有人都必須重新填寫出席。

### 三個階段
1. **規劃中**：統計每天人數。點統計方塊可看各類別名單。
2. **開放選房**：當晚「一起訂」的人可以選房、換房、離開（旅館未定也可開放）。
3. **鎖定名單**：出席與房間都不能再修改。

### 房間
- 房型設定人數與每晚房價；每晚各自建立房間。不同房型不同顏色，同房型依編號由淺到深。
- 每人分攤 = 房價 ÷ 實際入住人數（四捨五入到元）。
- 管理員可「指定入住」（可同時套用到其他晚上的同名房間）與「保留」房間；保留的房間其他人不能選入，房內的人也不能自行離開。
- 住宿付款管理：管理員與檢視者可標記付款、下載 PDF（瀏覽器列印 → 另存為 PDF）；付款後金額變動會提醒。

## 交通

### 每天需要的路段（依出席自動判斷）

| 路段 | 需要的情況 |
| --- | --- |
| 出發地 → 比賽場地 | 當天有比賽，前一晚沒有住宿 |
| 住宿處 → 比賽場地 | 當天有比賽，前一晚有住宿 |
| 比賽場地 → 住宿處 | 當天有比賽，當晚有住宿 |
| 比賽場地 → 出發地 | 當天有比賽，當晚沒有住宿 |
| 出發地 → 住宿處 | 當晚只住宿、不比賽，且前一晚沒有住宿 |
| 住宿處 → 出發地 | 前一晚有住宿，當天沒去比賽 |

出發地名稱可在交通設定修改（預設「學校」）。出席改變時，不再需要的路段會自動清除，並釋出車位與小巴名額。

### 交通方式
- **小巴**：可開關（預設關閉）。每天一個價格，由當天搭小巴的人平均分攤（同一天搭幾段都只算一次）；可設人數上限與有開的路段。小巴費由指定的「代墊人」（檢視者）收款，在小巴費付款管理標記付款。
- **搭成員的車**：管理員或檢視者設定駕駛、可載乘客數、每趟每人車資，並勾選哪天哪段可搭（與駕駛本人有沒有去比賽無關）。車資由乘客直接付給駕駛，系統只列出金額。駕駛可看到「我的開車行程」與可收到的車資。
- **自行前往**、**自己開車**（駕駛本人）。
- 交通可鎖定；鎖定後成員不能修改，管理員與檢視者仍可代改。

## 資安（對照 Web Programming 講義）

- 機密只放環境變數／`.env`，`.gitignore` 排除 `.env`；Google Client Secret 只在後端。
- 所有輸入以 Pydantic 在後端驗證；前端驗證只是提示（W08）。
- 全部以 `textContent`／`createElement` 輸出，專案內沒有 `innerHTML`（W08 XSS）；CSP 禁止 inline script，顏色以 CSSOM 設定 CSS 變數。
- Session cookie：HttpOnly、SameSite=Lax、正式環境 Secure；所有寫入請求檢查 `X-CSRF-Token`（W10）。
- 個人碼以 PBKDF2 雜湊儲存，明碼只顯示一次；重設後舊登入立即失效。
- 登入失敗限流：同 IP 或同名字 10 分鐘內失敗 8 次即暫停（W11）。
- 選房、搭車、小巴名額在後端以資料庫鎖（`SELECT ... FOR UPDATE`）檢查容量。
- API 回應 `Cache-Control: no-store`；前端檔案 `no-cache`（更新後重新整理即取得新版）。
- 正式環境關閉 `/docs`。

## 專案結構

```
app/
  main.py              進入點、安全標頭、靜態檔白名單
  config.py            讀取環境變數
  db.py                資料表定義與自動補欄位（升級時保留舊資料）
  security.py          個人碼雜湊、CSRF、限流、身分檢查
  schemas.py           Pydantic 輸入驗證
  services.py          住宿規則（住宿晚判斷、名單、分攤）
  transport.py         交通規則（需要的路段、費用）
  routes_member.py     成員：登入、出席、住宿看板、選房
  routes_admin.py      管理員：日期、成員、房型、房間、身分
  routes_payments.py   住宿付款（管理員、檢視者）
  routes_transport.py  交通（成員、管理員、檢視者）
  routes_auth.py       管理員 Google 登入
site/
  index.html  transport.html  admin.html
  css/style.css
  js/api.js（共用工具、翻頁）  app.js  transport.js  admin.js  payments.js
tests/
  test_flow.py  test_transport.py
```

## 本機執行（Ubuntu / WSL）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # 填入真實值
uvicorn app.main:app --reload --host 0.0.0.0 --port 7777
```

瀏覽器開 `http://localhost:7777`（Google 登入的重新導向 URI 必須用 `localhost`）。未設定 `DATABASE_URL` 時使用本機 SQLite；設定後本機與正式網站會連到同一個 Neon 資料庫，測試資料記得刪除。

測試：`pip install pytest && python -m pytest -q tests`

## 更新版本

```bash
git status            # 確認沒有 .env、.venv/、local.db
git add .
git commit -m "描述這次的修改"
git push              # Render 會自動重新部署
```

程式啟動時會自動建立新資料表並替舊資料表補欄位，原有資料會保留。

## 首次部署

### 1. Neon（資料庫）
建立 Project（Region 選 Singapore），在 Connect 複製連線字串（開啟 Connection pooling）。

### 2. Google OAuth
Google Cloud Console → Google Auth Platform：目標對象選「外部」、狀態維持「測試中」、把管理員帳號加入測試使用者；建立「網頁應用程式」用戶端，重新導向 URI：
- `http://localhost:7777/auth/google/callback`
- `https://<服務名稱>.onrender.com/auth/google/callback`

### 3. Render（主機）
推上 **Private** GitHub repo → Render → New → Blueprint（讀取 `render.yaml`）→ 填入 `DATABASE_URL`、`GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET`、`ADMIN_EMAILS`。`SECRET_KEY` 由 Render 自動產生。

## 已知限制

- Render 免費方案閒置 15 分鐘會休眠，之後第一次開啟需等約一分鐘。
- 登入限流存在記憶體中，服務重啟後歸零。
- 任何拿到網址的人都看得到名字下拉選單（沒有個人碼無法登入）。
- 房價以房型設定，不區分不同晚上的價格。
