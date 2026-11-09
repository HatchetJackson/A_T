"""示範環境（17.4）：給課堂 Demo 用，只在 APP_ENV=demo 時啟用。

網路路徑：老師的瀏覽器 → 學校 IIS 反向代理 https://<DEMO_HOST>/<學號>/ → 筆電 Windows（portproxy）→ WSL 的 uvicorn。

這裡處理三件事：
1. Cookie：學校的 demo 網址是「全班共用同一個網域」，cookie 若用 path=/，連到其他同學的網站時也會被送過去。
   經過代理的請求，把 session cookie 限制在 /<學號>/ 並加上 Secure；直接用 http://IP:7777 自我測試時維持一般設定。
2. 真實來源 IP：經過代理與 portproxy 後，所有連線看起來都來自同一個位址，登入限流會變成全部人共用額度，
   所以示範環境改用代理附上的 X-Forwarded-For。這個標頭可以被直接連線的人偽造，因此「只在示範環境」使用。
3. 示範身分切換：一鍵切換成不同身分，展示權限差異。只有「在這個瀏覽器用 Google 登入過的管理員」（示範操作者）能用，
   其他打開 demo 網址的人（例如同學）不能切換；成員仍可用 seed_demo 印出的個人碼登入。
   只有資料庫帶有「示範資料」標記時才會出現，
   不是示範環境、或資料庫不是示範資料時，這些路由一律回 404，就像不存在一樣。
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .db import AppSettings, Member, SessionLocal, get_db
from .security import check_csrf, ensure_csrf
from .tags import all_tags

SESSION_COOKIE = "lodging_session"


def via_proxy(request: Request) -> bool:
    """這個請求是不是經過學校的反向代理（IIS ARR 會附上 X-Forwarded-For）。"""
    return bool(request.headers.get("x-forwarded-for")) or request.url.hostname == config.DEMO_HOST


def forwarded_ip(request: Request) -> str | None:
    """代理附加在最右邊的就是它看到的連線來源。"""
    raw = request.headers.get("x-forwarded-for", "")
    last = raw.split(",")[-1].strip()[:64] if raw else ""
    return last or None


def oauth_redirect_uri(request: Request) -> str | None:
    """示範環境的 Google 回呼網址一律用公開網址（伺服器自己看到的是 http://內部IP:7777，Google 不接受）。
    就算學校代理沒有附 X-Forwarded-For 也能運作；只有在筆電上用 localhost 測試時才用本機網址。"""
    if config.IS_DEMO and request.url.hostname not in ("localhost", "127.0.0.1"):
        return config.PUBLIC_BASE_URL + "auth/google/callback"
    return None


class ProxyCookieMiddleware:
    """純 ASGI middleware：經過代理的回應，把 session cookie 改成 path=/<學號>/; Secure。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers") or [])
        proxied = bool(headers.get(b"x-forwarded-for"))
        if not proxied:
            return await self.app(scope, receive, send)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                fixed = []
                for name, value in message.get("headers", []):
                    if name.lower() == b"set-cookie" and value.startswith(SESSION_COOKIE.encode() + b"="):
                        value = _restrict_cookie(value.decode("latin-1")).encode("latin-1")
                    fixed.append((name, value))
                message["headers"] = fixed
            await send(message)

        await self.app(scope, receive, send_wrapper)


def _restrict_cookie(cookie: str) -> str:
    parts = [p for p in cookie.split("; ") if p.lower() not in ("path=/", "secure")]
    return "; ".join(parts + [f"path={config.DEMO_COOKIE_PATH}", "secure"])


def is_demo_database(db: Session) -> bool:
    s = db.get(AppSettings, 1)
    return bool(s and s.demo_data)


def check_demo_database():
    """啟動時檢查：示範環境只能開在 seed_demo 產生的資料庫上。"""
    with SessionLocal() as db:
        if not is_demo_database(db):
            raise RuntimeError("示範環境的資料庫沒有「示範資料」標記。請先執行：APP_ENV=demo python -m scripts.seed_demo")


# ---- 示範身分切換 ----
router = APIRouter(prefix="/api/demo")


OPERATOR = "demo_operator"  # session 裡記住「這個瀏覽器的 Google 管理員帳號」


def demo_only(request: Request, db: Session = Depends(get_db)):
    if not config.IS_DEMO or not is_demo_database(db):
        raise HTTPException(status_code=404, detail="Not Found")
    email = request.session.get(OPERATOR)
    if not email or email not in config.ADMIN_EMAILS:
        raise HTTPException(status_code=403, detail="請先用 Google 登入管理員，才能切換示範身分 / Admin Google login required")


def mark_operator(request: Request, email: str):
    """Google 登入成功時呼叫：示範環境記住這位操作者。"""
    if config.IS_DEMO:
        request.session[OPERATOR] = email


class SwitchIn(BaseModel):
    member_id: int | None = None  # None = 管理員


@router.get("/identities", dependencies=[Depends(demo_only)])
def identities(db: Session = Depends(get_db)):
    tags = all_tags(db)
    return {"members": [{"id": m.id, "name": m.name, "tags": tags.get(m.id, [])}
                        for m in db.scalars(select(Member).order_by(Member.id))]}


@router.post("/switch", dependencies=[Depends(demo_only)])
def switch(body: SwitchIn, request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    if body.member_id is None:
        request.session.pop("member_id", None)
        request.session.pop("member_ver", None)
        request.session["admin_email"] = request.session[OPERATOR]  # 回到操作者自己的 Google 管理員身分
        request.session["mode"] = "admin"
        return {"ok": True, "to": "admin"}
    m = db.get(Member, body.member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到這位成員 / Member not found")
    # 切換成成員時不保留管理員登入，畫面和真正用個人碼登入的成員完全一樣
    request.session.pop("admin_email", None)
    request.session["member_id"] = m.id
    request.session["member_ver"] = m.token_version
    request.session["mode"] = "member"
    ensure_csrf(request)
    return {"ok": True, "to": m.name}
