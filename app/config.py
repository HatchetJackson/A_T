"""集中讀取環境變數。所有機密只從環境變數來，不寫死在程式碼。"""
import os

from dotenv import load_dotenv

load_dotenv()

import re

APP_ENV = os.getenv("APP_ENV", "development").strip()
if APP_ENV not in ("development", "production", "demo"):
    raise RuntimeError("APP_ENV 只能是 development、production 或 demo")
IS_PROD = APP_ENV == "production"
# 示範環境（17.4）：在自己的筆電上執行、透過學校反向代理給老師看；只使用虛構資料
IS_DEMO = APP_ENV == "demo"
# 18.3.2：App 名稱。示範環境加上「示範」，安裝到主畫面、收到推播時才分得出和正式站的不同
APP_TITLE = "暨大足球系統（示範）" if IS_DEMO else "暨大足球系統"
APP_SHORT_TITLE = "示範・足球系統" if IS_DEMO else "暨大足球系統"  # 主畫面圖示下的短名稱，把「示範」放前面才不會被截掉
# 正式與示範環境都會被別人連線，安全設定一樣嚴格（例如關閉 API 文件、必須有真正的 SECRET_KEY）
HARDENED = IS_PROD or IS_DEMO

SECRET_KEY = os.getenv("SECRET_KEY", "")
if HARDENED and (not SECRET_KEY or SECRET_KEY == "change-me" or len(SECRET_KEY) < 32):
    raise RuntimeError(f"{APP_ENV} 環境必須設定長度至少 32 的 SECRET_KEY")
if not SECRET_KEY:
    SECRET_KEY = "dev-only-insecure-key-do-not-use-in-production"


def _normalize_db_url(url: str) -> str:
    # Neon 給的是 postgresql:// 或 postgres://，SQLAlchemy 需指定 psycopg 驅動
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


DATABASE_URL = _normalize_db_url(os.getenv("DATABASE_URL", "").strip()) or "sqlite:///./local.db"
if IS_DEMO:
    # 示範環境刻意「不讀」DATABASE_URL：避免 .env 裡的 Neon 正式資料庫網址被拿來示範
    DATABASE_URL = os.getenv("DEMO_DATABASE_URL", "").strip() or "sqlite:///./demo.db"
    if not DATABASE_URL.startswith("sqlite:///"):
        raise RuntimeError("示範環境只能使用本機 SQLite（DEMO_DATABASE_URL 必須是 sqlite:///...）")
if IS_PROD and DATABASE_URL.startswith("sqlite"):
    # Render 免費方案的檔案系統不保證保存，正式環境禁止使用 SQLite
    raise RuntimeError("正式環境必須設定 DATABASE_URL（Neon Postgres）")

GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "")
GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "")
ADMIN_EMAILS = {e.strip().lower() for e in os.getenv("ADMIN_EMAILS", "").split(",") if e.strip()}

# 推播通知（Web Push）：金鑰在自己的電腦用 scripts/gen_vapid.py 產生，只放在 .env 與 Render 環境變數
VAPID_PUBLIC_KEY = os.getenv("VAPID_PUBLIC_KEY", "").strip()
VAPID_PRIVATE_KEY = os.getenv("VAPID_PRIVATE_KEY", "").strip()
VAPID_SUBJECT = os.getenv("VAPID_SUBJECT", "").strip()  # 例如 mailto:you@example.com
PUSH_ENABLED = bool(VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY and VAPID_SUBJECT)

# ---- 示範環境（17.4）----
# 老師看到的網址是 https://<DEMO_HOST>/<DEMO_STUDENT_ID>/ ；學號只放在 .env
DEMO_STUDENT_ID = os.getenv("DEMO_STUDENT_ID", "").strip()
DEMO_HOST = os.getenv("DEMO_HOST", "demo.wke.csie.ncnu.edu.tw").strip().lower()
DEMO_MY_NAME = os.getenv("DEMO_MY_NAME", "").strip()  # 選填：示範資料裡社長的名字
PUBLIC_BASE_URL = ""
DEMO_COOKIE_PATH = "/"
SESSION_COOKIE = "lodging_session"
if IS_DEMO:
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,20}", DEMO_STUDENT_ID):
        raise RuntimeError("示範環境必須在 .env 設定 DEMO_STUDENT_ID（學號，英數字）")
    if not re.fullmatch(r"[a-z0-9.-]{3,100}", DEMO_HOST):
        raise RuntimeError("DEMO_HOST 格式不正確")
    if len(DEMO_MY_NAME) > 30:
        raise RuntimeError("DEMO_MY_NAME 最多 30 字")
    PUBLIC_BASE_URL = f"https://{DEMO_HOST}/{DEMO_STUDENT_ID}/"
    # 18.0：demo 網址全班共用同一個主機，cookie 名稱加上學號，避免和同學的 app 撞名（W10 講義建議）
    DEMO_COOKIE_PATH = f"/{DEMO_STUDENT_ID}/"
    SESSION_COOKIE = f"{DEMO_STUDENT_ID}_lodging_session"
