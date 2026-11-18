"""應用程式進入點。"""
from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import push  # noqa: F401  註冊「寫入後送推播」的事件
from . import routes_admin, routes_auth, routes_member, routes_history, routes_messages, routes_notices, routes_officers, routes_payments, routes_phonebook, routes_push, routes_tactics, routes_transport
from . import demo
from .config import HARDENED, IS_DEMO, IS_PROD, SECRET_KEY, SESSION_COOKIE
from .db import init_db

SITE_DIR = Path(__file__).resolve().parent.parent / "site"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    if IS_DEMO:
        demo.check_demo_database()  # 示範環境只能開在虛構資料上
    yield


# 正式與示範環境關閉自動 API 文件，減少對外暴露的資訊
app = FastAPI(lifespan=lifespan, docs_url=None if HARDENED else "/docs",
              redoc_url=None, openapi_url=None if HARDENED else "/openapi.json")

# Session cookie：HttpOnly（JS 讀不到）、SameSite=Lax、正式環境僅限 HTTPS
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, session_cookie=SESSION_COOKIE,
                   max_age=60 * 60 * 24 * 14, same_site="lax", https_only=IS_PROD)
if IS_DEMO:
    # 示範環境：經過學校代理的請求，session cookie 限定在 /<學號>/ 並加上 Secure（見 app/demo.py）
    app.add_middleware(demo.ProxyCookieMiddleware)

CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
       "connect-src 'self'; manifest-src 'self'; worker-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")

# PWA：manifest 要用正確的 Content-Type（搭配 nosniff）
mimetypes.add_type("application/manifest+json", ".webmanifest")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["Content-Security-Policy"] = CSP
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "same-origin"
    resp.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    else:
        # 前端檔案每次都向伺服器確認是否有新版（沒變時回 304，不會重新下載）
        resp.headers["Cache-Control"] = "no-cache"
    if IS_PROD:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp


@app.api_route("/healthz", methods=["GET", "HEAD"])
def healthz():
    """健康檢查：Render 與 UptimeRobot 用。不連資料庫，避免 Neon 也被一直喚醒而消耗運算時數。
    同時接受 HEAD（有些監測服務預設用 HEAD，只看狀態碼）。"""
    return {"ok": True}


app.include_router(routes_auth.router)
app.include_router(routes_member.router)
app.include_router(routes_admin.router)
app.include_router(routes_admin.lodging)
app.include_router(routes_payments.router)
app.include_router(routes_transport.router)
app.include_router(routes_transport.manage)
app.include_router(routes_transport.fees)
app.include_router(routes_notices.router)
app.include_router(routes_phonebook.router)
app.include_router(routes_push.router)
app.include_router(routes_history.router)
app.include_router(routes_messages.router)
app.include_router(routes_officers.router)
app.include_router(routes_tactics.router)
app.include_router(demo.router)  # 示範身分切換：非示範環境一律回 404（見 demo.demo_only）


class SiteStaticFiles(StaticFiles):
    """只提供白名單內的前端檔案類型（沿用講義 W04 的做法）。"""
    allowed_extensions = {".html", ".css", ".js", ".svg", ".ico", ".png", ".webmanifest"}

    def lookup_path(self, path):
        full, stat = super().lookup_path(path)
        if stat is not None and full and Path(full).is_file() and Path(full).suffix not in self.allowed_extensions:
            return "", None
        return full, stat


app.mount("/", SiteStaticFiles(directory=SITE_DIR, html=True), name="site")
