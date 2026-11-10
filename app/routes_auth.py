"""管理員 Google OAuth 登入（W09）。Client Secret 只存在後端環境變數。"""
from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from .config import ADMIN_EMAILS, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET
from .db import get_db
from .demo import OPERATOR, mark_operator, oauth_redirect_uri
from .security import admin_logged_in, check_csrf, grant_admin, revoke_admin_sessions

router = APIRouter(prefix="/auth")

oauth = OAuth()
oauth.register(
    name="google",
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
    client_kwargs={"scope": "openid email"},
)


@router.get("/google/login")
async def google_login(request: Request):
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        raise HTTPException(status_code=503, detail="尚未設定 Google OAuth")
    # 示範環境經過學校代理時，用公開網址當回呼網址（要先登記在 Google Cloud）
    redirect_uri = oauth_redirect_uri(request) or str(request.url_for("google_callback"))
    # authlib 會自動產生並驗證 state 參數，防止 OAuth CSRF
    return await oauth.google.authorize_redirect(request, redirect_uri)


@router.get("/google/callback", name="google_callback")
async def google_callback(request: Request):
    try:
        token = await oauth.google.authorize_access_token(request)
    except OAuthError:
        return RedirectResponse("../../admin.html?error=oauth", status_code=303)
    info = token.get("userinfo") or {}
    email = (info.get("email") or "").lower()
    if not info.get("email_verified") or email not in ADMIN_EMAILS:
        request.session.pop("admin_email", None)
        return RedirectResponse("../../admin.html?error=forbidden", status_code=303)
    grant_admin(request, email)  # Google 登入後進入管理員模式（記下目前的管理員版本號）
    mark_operator(request, email)  # 示範環境：這個瀏覽器可以切換示範身分
    return RedirectResponse("../../admin.html", status_code=303)


@router.post("/admin-logout")
def admin_logout(request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    # 18.0：不只清掉這個瀏覽器的 cookie，也讓伺服器端的版本號 +1，
    # 之前發出去的所有管理員 session（其他裝置、或被複製走的 cookie）一律失效
    if admin_logged_in(request):
        revoke_admin_sessions(db)
    request.session.pop("admin_email", None)
    request.session.pop("admin_ver", None)
    request.session.pop(OPERATOR, None)
    request.session["mode"] = "member"
    return {"ok": True}
