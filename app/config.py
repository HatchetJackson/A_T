"""集中讀取環境變數。所有機密只從環境變數來，不寫死在程式碼。"""
import os

from dotenv import load_dotenv

load_dotenv()

APP_ENV = os.getenv("APP_ENV", "development")
IS_PROD = APP_ENV == "production"

SECRET_KEY = os.getenv("SECRET_KEY", "")
if IS_PROD and (not SECRET_KEY or SECRET_KEY == "change-me" or len(SECRET_KEY) < 32):
    raise RuntimeError("正式環境必須設定長度至少 32 的 SECRET_KEY")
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
