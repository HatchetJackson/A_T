# 課堂 Demo 操作手冊（版本 17.4）

老師看到的網址：`https://demo.wke.csie.ncnu.edu.tw/<學號>/`
連線路徑：老師的瀏覽器 → 學校 IIS 反向代理 → 筆電 Windows（portproxy）→ WSL 裡的 uvicorn（Port 7777）

示範環境只使用**筆電上的虛構資料**（`demo.db`），不會連到 Neon 正式資料庫，也不會推播給真正的社員。

---

## 一、事前準備（在宿舍做一次）

### 1. 更新套件（17.3 起多了 Pillow）

```bash
cd ~/A_T/club-lodging
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. 在 `.env` 加上示範設定

`.env` 不會進 git，學號只放在這裡：

```
DEMO_STUDENT_ID=你的學號
DEMO_MY_NAME=你的名字（選填，會成為示範資料裡的社長）
```

另外確認：
- `SECRET_KEY` 至少 32 個字元（示範環境和正式環境一樣嚴格）。沒有的話執行
  `python -c "import secrets;print(secrets.token_urlsafe(48))"` 產生，貼到 `.env`。
- `ADMIN_EMAILS` 有你自己的 Gmail。
- `GOOGLE_CLIENT_ID`、`GOOGLE_CLIENT_SECRET` 有填（和正式網站同一組即可）。
- 推播（選填）：執行 `python scripts/gen_vapid.py`，把三行 VAPID 設定貼進 `.env`。建議和 Render 用不同的一組。

### 3. 在 Google Cloud 登記 demo 的回呼網址

Google Cloud Console → API 和服務 → 憑證 → 你的 OAuth 用戶端 → 「已授權的重新導向 URI」新增：

```
https://demo.wke.csie.ncnu.edu.tw/<學號>/auth/google/callback
```

原本 Render 的網址不要刪。儲存後可能要等幾分鐘才生效。

### 4. 產生虛構資料

```bash
APP_ENV=demo python -m scripts.seed_demo
```

會印出 10 位虛構成員的個人碼，**抄下來或截圖**，用來示範「個人碼登入」。
每次重跑都會整個重建，比賽日固定是「執行當天的隔天起連續三天」，所以 **demo 前一天或當天早上再跑一次**。

### 5. Windows 防火牆（只做一次）

PowerShell（系統管理員）：

```powershell
New-NetFirewallRule -DisplayName "Web-Demo-7777" -Direction Inbound -LocalPort 7777 -Protocol TCP -Action Allow -ErrorAction SilentlyContinue
```

---

## 二、Demo 當天（到教室、連上學校 Wi-Fi 後）

### 1. 啟動伺服器（WSL）

```bash
cd ~/A_T/club-lodging
source .venv/bin/activate
APP_ENV=demo uvicorn app.main:app --host 0.0.0.0 --port 7777
```

看到 `Uvicorn running on http://0.0.0.0:7777` 後，這個視窗**不要關、不要按 Ctrl+C**。
如果出現「示範環境的資料庫沒有『示範資料』標記」，代表還沒跑第一部分的第 4 步。

### 2. 重設 portproxy（PowerShell 系統管理員；每次開機後都要）

WSL 的內部 IP 重開機會變，先刪掉舊規則再重設：

```powershell
netsh interface portproxy delete v4tov4 listenaddress=0.0.0.0 listenport=7777
$wslIp = (wsl hostname -I).Trim().Split(" ")[0]
netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=7777 connectaddress=$wslIp connectport=7777
netsh interface portproxy show v4tov4
```

### 3. 自我驗證

```powershell
ipconfig                                  # 記下 Wi-Fi 的 IPv4（10.x.x.x）
curl.exe -i http://127.0.0.1:7777/healthz
curl.exe -i http://<校內IPv4>:7777/healthz
```

兩次都要看到 `HTTP/1.1 200 OK` 與 `{"ok":true}`。
再用手機（同一個 Wi-Fi）打開 `http://<校內IPv4>:7777/`，畫面與樣式正常即可。

> 用 `http://IP` 直接連時不是 HTTPS，所以「離線功能、推播、安裝成 App」不會出現，這是正常的；
> 透過學校的 `https://demo...` 網址才會有。

### 4. 給助教：學號、校內 IPv4、Port 7777

助教設定好後打開 `https://demo.wke.csie.ncnu.edu.tw/<學號>/`（結尾要有 `/`）。

---

## 三、Demo 時的建議流程

1. **個人碼登入**：用一位虛構球員的個人碼登入，展示住宿、交通、注意事項（比賽資訊、球衣圖片）。
2. **Google 登入管理員**：登出 → 「管理員登入」→ 用你的 Google 帳號。
3. **示範身分切換**：Google 登入後，頁面最上方會出現「示範身分」選單，可以一鍵切換成社長、住宿負責人、
   交通負責人、教練、駕駛、接送駕駛，展示「同一頁、不同身分看到的不同內容」——權限都由後端判斷。
   只有用 Google 登入過的瀏覽器能切換；其他人打開網址只能用個人碼登入。
4. **推播與安裝**（選填）：用手機打開 https 網址 → 安裝到主畫面 → 在通知頁開啟推播 →
   在電腦上用另一個身分發通知給該成員。

## 四、示範環境的安全設計（老師問到可以說明）

| 問題 | 做法 |
| --- | --- |
| 全班共用 `demo.wke...` 同一個網域 | 經過代理時，登入 cookie 限定 `Path=/<學號>/` 並加上 `Secure`，不會被送到其他同學的網站；cookie 名稱是 `<學號>_lodging_session`，不會和同學撞名（18.0）；Service Worker 的快取名稱加上路徑前綴，不會互相清除 |
| 登出後 cookie 被複製還能用嗎 | 不能（18.0）：登出時伺服器端的版本號 +1，舊 cookie 一律失效 |
| 別的網站送來的請求 | CSRF token、SameSite=Lax，再加上檢查 `Origin` 必須是本網站（18.0） |
| 不能拿真實個資示範 | 示範環境刻意不讀 `DATABASE_URL`，只能用本機 SQLite；啟動時若資料庫沒有「示範資料」標記就拒絕啟動 |
| 經過代理後伺服器看不到真實來源 | 示範環境用代理附上的 `X-Forwarded-For` 做登入限流；這個標頭可被偽造，所以只在示範環境使用 |
| Google 回呼網址 | 經過代理時改用公開網址 `https://demo.../<學號>/auth/google/callback`，不用伺服器自己看到的內部 IP |
| 身分切換是不是後門 | 只在示範環境、示範資料庫、且這個瀏覽器用 Google 登入過管理員時才能用；其他環境呼叫一律 404 |
| 為什麼前端路徑不加 `/` | 全部用相對路徑（`api/...`、`css/...`），掛在 `/<學號>/` 子路徑下才不會 404；後端轉址也是相對的（`../../admin.html`） |
