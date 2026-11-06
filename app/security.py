"""身分驗證、CSRF 與登入限流。所有權限判斷都在後端完成。"""
import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import Member, get_db

# 個人碼字元：去掉容易混淆的 0/O、1/I/L
CODE_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CODE_LENGTH = 6
PBKDF2_ROUNDS = 200_000


def generate_code() -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def hash_code(code: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", code.upper().encode(), salt.encode(), PBKDF2_ROUNDS)
    return digest.hex(), salt


def verify_code(code: str, member: Member) -> bool:
    digest, _ = hash_code(code, member.code_salt)
    return hmac.compare_digest(digest, member.code_hash)


# ---- 登入失敗限流（W11 API 限流）----
class LoginLimiter:
    """同一 IP 或同一名字在時間窗內失敗過多次就暫時拒絕，防止暴力猜碼。"""

    def __init__(self, max_failures: int = 8, window_sec: int = 600):
        self.max_failures = max_failures
        self.window = window_sec
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float):
        q = self._fails[key]
        while q and now - q[0] > self.window:
            q.popleft()

    def blocked(self, *keys: str) -> bool:
        now = time.time()
        with self._lock:
            for k in keys:
                self._prune(k, now)
                if len(self._fails[k]) >= self.max_failures:
                    return True
        return False

    def fail(self, *keys: str):
        now = time.time()
        with self._lock:
            for k in keys:
                self._fails[k].append(now)

    def reset(self, *keys: str):
        with self._lock:
            for k in keys:
                self._fails.pop(k, None)


login_limiter = LoginLimiter()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


# ---- Session 與 CSRF（W10）----
def ensure_csrf(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def check_csrf(request: Request):
    """所有會改資料的請求都必須帶 X-CSRF-Token，且與 session 中的值相同。"""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    sent = request.headers.get("x-csrf-token", "")
    expected = request.session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        raise HTTPException(status_code=403, detail="CSRF 驗證失敗，請重新整理頁面 / Security check failed, please refresh")


def current_member(request: Request, db: Session = Depends(get_db)) -> Member:
    mid = request.session.get("member_id")
    ver = request.session.get("member_ver")
    if mid is None:
        raise HTTPException(status_code=401, detail="請先登入 / Please log in")
    member = db.get(Member, mid)
    if member is None or member.token_version != ver:
        request.session.pop("member_id", None)
        request.session.pop("member_ver", None)
        raise HTTPException(status_code=401, detail="登入已失效，請重新登入 / Session expired, please log in again")
    check_csrf(request)
    return member


def current_lodging_member(member: Member = Depends(current_member)) -> Member:
    """住宿功能：接送駕駛（helper）不能使用。"""
    if member.role == "helper":
        raise HTTPException(status_code=403, detail="接送駕駛不需要使用住宿功能 / Lodging is not available for helper drivers")
    return member


def current_admin(request: Request) -> str:
    from .config import ADMIN_EMAILS

    email = request.session.get("admin_email")
    if not email or email not in ADMIN_EMAILS:
        raise HTTPException(status_code=403, detail="需要管理員權限")
    check_csrf(request)
    return email


def current_member_or_admin(request: Request, db: Session = Depends(get_db)) -> dict:
    """唯讀頁面（例如注意事項）：成員或管理員都可以看。"""
    from .config import ADMIN_EMAILS

    email = request.session.get("admin_email")
    if email and email in ADMIN_EMAILS:
        return {"admin": True, "viewer": True}
    mid = request.session.get("member_id")
    member = db.get(Member, mid) if mid is not None else None
    if member is None or member.token_version != request.session.get("member_ver"):
        raise HTTPException(status_code=401, detail="請先登入 / Please log in")
    return {"admin": False, "viewer": member.is_viewer}


def current_payment_manager(request: Request, db: Session = Depends(get_db)) -> str:
    """付款資料只給管理員或「檢視者」成員。每次請求都重新查資料庫，取消檢視者後立即失效。"""
    from .config import ADMIN_EMAILS

    email = request.session.get("admin_email")
    if email and email in ADMIN_EMAILS:
        check_csrf(request)
        return "admin"
    mid = request.session.get("member_id")
    member = db.get(Member, mid) if mid is not None else None
    if (member is None or member.token_version != request.session.get("member_ver")
            or not member.is_viewer):
        raise HTTPException(status_code=403, detail="需要檢視者權限 / Viewer permission required")
    check_csrf(request)
    return "viewer"
