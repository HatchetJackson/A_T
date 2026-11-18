"""身分驗證、CSRF 與登入限流。所有權限判斷都在後端完成。"""
import hashlib
import hmac
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .db import Member, get_db, uses_lodging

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
    from . import config
    if config.IS_DEMO:
        # 示範環境經過學校代理與 portproxy，直接看到的位址是同一個；改用代理附上的來源 IP（見 app/demo.py）
        from .demo import forwarded_ip
        ip = forwarded_ip(request)
        if ip:
            return ip
    return request.client.host if request.client else "unknown"


# ---- Session 與 CSRF（W10）----
def ensure_csrf(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def check_csrf(request: Request):
    """所有會改資料的請求都必須帶 X-CSRF-Token，且與 session 中的值相同。
    18.0 再加一層：瀏覽器有附 Origin 時，必須是本網站（W10 講義的方法 C）。"""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return
    check_origin(request)
    sent = request.headers.get("x-csrf-token", "")
    expected = request.session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent, expected):
        raise HTTPException(status_code=403, detail="CSRF 驗證失敗，請重新整理頁面 / Security check failed, please refresh")


# ---- 管理員模式／成員模式 ----
# 同一個瀏覽器可以同時有管理員登入與成員登入，但同一時間只會在一種模式：
# 管理員模式只套用管理員權限；成員模式只套用該成員自己的權限。切換必須由使用者自己按。
def admin_logged_in(request: Request) -> bool:
    from .config import ADMIN_EMAILS
    email = request.session.get("admin_email")
    if not (email and email in ADMIN_EMAILS):
        return False
    # 18.0：session 上的版本號必須等於資料庫目前的版本號（管理員登出時 +1，舊 session 全部失效）
    return request.session.get("admin_ver", 0) == admin_session_version()


def admin_session_version() -> int:
    from .db import AppSettings, SessionLocal
    with SessionLocal() as db:
        s = db.get(AppSettings, 1)
        return s.admin_session_ver if s else 0


def grant_admin(request: Request, email: str):
    """管理員登入成功：記下 Email 與目前的管理員版本號，進入管理員模式。"""
    request.session["admin_email"] = email
    request.session["admin_ver"] = admin_session_version()
    request.session["mode"] = "admin"


def revoke_admin_sessions(db: Session):
    """管理員登出：版本號 +1，所有裝置上的管理員 session（包括被複製的 cookie）立即失效。"""
    from .db import AppSettings
    s = db.get(AppSettings, 1)
    if s is not None:
        s.admin_session_ver = (s.admin_session_ver or 0) + 1
        db.commit()


def _allowed_origins(request: Request) -> set[str]:
    """本網站的 origin（只比對主機與連接埠）：瀏覽器網址列上的主機。
    正式環境 Render 會保留 Host；demo 經過學校 IIS 時 Host 可能被改成內部 IP，所以另外允許 DEMO_HOST。"""
    from . import config
    allowed = {request.headers.get("host", "").lower()}
    # 反向代理若改寫了 Host，原本的主機通常放在 X-Forwarded-Host；跨站攻擊無法替受害者的瀏覽器設定這個標頭
    allowed.update(h.strip().lower() for h in request.headers.get("x-forwarded-host", "").split(",") if h.strip())
    if config.IS_DEMO:
        allowed.add(config.DEMO_HOST)
    allowed.update(h.strip().lower() for h in os.getenv("ALLOWED_ORIGIN_HOSTS", "").split(",") if h.strip())
    allowed.discard("")
    return allowed


def check_origin(request: Request):
    origin = request.headers.get("origin")
    if origin is None:
        return  # 舊瀏覽器或非瀏覽器工具不一定會附；仍有 CSRF token 與 SameSite 把關
    host = urlsplit(origin).netloc.lower() if origin != "null" else ""
    if not host or host not in _allowed_origins(request):
        raise HTTPException(status_code=403, detail="請求來源不正確 / Request origin not allowed")


def current_mode(request: Request) -> str:
    mode = request.session.get("mode")
    if mode in ("admin", "member"):
        return mode
    return "member" if request.session.get("member_id") is not None or not admin_logged_in(request) else "admin"


def admin_active(request: Request) -> bool:
    return admin_logged_in(request) and current_mode(request) == "admin"


def current_member(request: Request, db: Session = Depends(get_db)) -> Member:
    if current_mode(request) == "admin":
        raise HTTPException(status_code=403, detail="目前是管理員模式，請切換成成員模式 / Switch to member mode")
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
    """住宿功能：接送駕駛（helper）不能使用，除非管理員、社長、副社長幫他開放。"""
    if not uses_lodging(member):
        raise HTTPException(status_code=403, detail="接送駕駛不需要使用住宿功能 / Lodging is not available for helper drivers")
    return member


def current_admin(request: Request) -> str:
    if not admin_active(request):
        detail = "目前是成員模式，請切換到管理員模式" if admin_logged_in(request) else "需要管理員權限"
        raise HTTPException(status_code=403, detail=detail)
    check_csrf(request)
    return request.session["admin_email"]


ALL_PERMS = frozenset({"officer", "lodging", "transport"})
PERM_ZH = {"officer": "社長或副社長", "lodging": "住宿負責人", "transport": "交通負責人"}


def perms_of(member: Member | None) -> set[str]:
    """成員的管理權限：officer（社長、副社長）、lodging（住宿負責人）、transport（交通負責人）。"""
    if member is None:
        return set()
    p = set()
    if member.officer in ("president", "vice_president"):
        # 社長、副社長：幹部指派＋查看住宿費、交通費（唯讀）；要管理住宿或交通需另外擔任負責人
        p.add("officer")
    if member.lodging_manager:
        p.add("lodging")
    if member.transport_manager:
        p.add("transport")
    return p


def position_label(member: Member) -> str:
    """顯示用的職位名稱（發訊息、變更紀錄的「修改者」）。"""
    if member.officer == "president":
        return "社長"
    if member.officer == "vice_president":
        return "副社長"
    parts = []
    if member.lodging_manager:
        parts.append("住宿負責人")
    if member.transport_manager:
        parts.append("交通負責人")
    return "、".join(parts)


def _session_member(request: Request, db: Session) -> Member | None:
    if current_mode(request) == "admin":
        return None  # 管理員模式下不套用成員權限
    mid = request.session.get("member_id")
    member = db.get(Member, mid) if mid is not None else None
    if member is None or member.token_version != request.session.get("member_ver"):
        return None
    return member


def tactics_access(member: Member | None) -> str:
    """戰術板（18.3）：edit＝社長、副社長、教練可以編輯（管理員另外判斷）；view＝領隊與所有球員可以看；其他人沒有權限。"""
    if member is None:
        return ""
    if member.officer in ("president", "vice_president") or member.role == "coach":
        return "edit"
    if member.role in ("player", "leader"):
        return "view"
    return ""


def current_member_or_admin(request: Request, db: Session = Depends(get_db)) -> dict:
    """唯讀頁面（例如注意事項）：成員或管理員都可以看。"""
    if admin_active(request):
        return {"admin": True, "perms": set(ALL_PERMS), "member": None}
    member = _session_member(request, db)
    if member is None:
        raise HTTPException(status_code=401, detail="請先登入 / Please log in")
    return {"admin": False, "perms": perms_of(member), "member": member}


def manager_dependency(required: str | tuple | None):
    """建立權限檢查：required 為 lodging／transport／officer（或其中幾種擇一的 tuple），
    None 代表任何一種負責人或社長、副社長。每次請求都重新查資料庫，取消職位後立即失效。"""
    options = (required,) if isinstance(required, str) else required

    def dep(request: Request, db: Session = Depends(get_db)) -> dict:
        if admin_active(request):
            check_csrf(request)
            return {"admin": True, "perms": set(ALL_PERMS), "member": None}
        member = _session_member(request, db)
        perms = perms_of(member)
        if (options and not perms.intersection(options)) or (not options and not perms):
            need = "或".join(PERM_ZH[o] for o in options) if options else "負責人或社長、副社長"
            raise HTTPException(status_code=403, detail=f"需要{need}權限 / Permission required")
        check_csrf(request)
        return {"admin": False, "perms": perms, "member": member}
    return dep


current_lodging_manager = manager_dependency("lodging")
current_transport_manager = manager_dependency("transport")
current_officer = manager_dependency("officer")
current_any_manager = manager_dependency(None)
current_notice_editor = manager_dependency("officer")  # 注意事項與比賽資訊：社長、副社長（管理員一律可以）
# 查看住宿費／交通費（唯讀）：負責人本人或社長、副社長
current_lodging_fee_viewer = manager_dependency(("lodging", "officer"))
current_transport_fee_viewer = manager_dependency(("transport", "officer"))
