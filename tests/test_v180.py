"""版本 18.0：登出讓伺服器端的舊 session 失效、demo cookie 名稱加學號、驗證 Origin。"""
import os
import subprocess
import sys

from app.db import AppSettings, SessionLocal
from tests.test_flow import admin, client, login  # noqa: F401


def _clone(c):
    """模擬「cookie 被複製走」：新的瀏覽器帶著同一份 cookie。"""
    d = client()
    for k, v in c.cookies.items():
        d.cookies.set(k, v)
    d.headers["X-CSRF-Token"] = c.headers["X-CSRF-Token"]
    return d


def test_member_logout_revokes_copied_cookie(admin):
    made = admin.post("/api/admin/members/bulk", json={"names": ["LO_Member"]}).json()["created"][0]
    phone = login(made["id"], made["code"])   # 手機
    pc = login(made["id"], made["code"])      # 電腦（同一個人另一台裝置）
    stolen = _clone(pc)                        # 登出前被複製的 cookie
    assert stolen.get("/api/attendance").status_code == 200
    assert pc.post("/api/logout").status_code == 200
    # 伺服器端已作廢：被複製的 cookie、同一人其他裝置都要重新登入
    assert stolen.get("/api/attendance").status_code == 401
    assert phone.get("/api/attendance").status_code == 401
    # 個人碼不變，可以照常登入
    again = login(made["id"], made["code"])
    assert again.get("/api/attendance").status_code == 200
    assert again.get("/api/session").json()["member"]["name"] == "LO_Member"


def test_admin_logout_revokes_all_admin_sessions(admin):
    with SessionLocal() as db:
        before = db.get(AppSettings, 1).admin_session_ver
    try:
        a1 = client()
        assert a1.get("/__test_admin_login").status_code == 200
        a2 = client()
        a2.get("/__test_admin_login")
        stolen = _clone(a1)
        assert stolen.get("/api/admin/overview").status_code == 200
        assert a1.post("/auth/admin-logout").status_code == 200
        for c in (a1, a2, stolen):
            assert c.get("/api/admin/overview").status_code in (401, 403)
            assert c.get("/api/session").json()["can_admin"] is False
        # 重新 Google 登入（測試用路由）會拿到新版本號，恢復正常
        a3 = client()
        a3.get("/__test_admin_login")
        assert a3.get("/api/admin/overview").status_code == 200
        # 沒有管理員身分的人呼叫登出，不會動到版本號
        with SessionLocal() as db:
            ver = db.get(AppSettings, 1).admin_session_ver
        client().post("/auth/admin-logout")
        with SessionLocal() as db:
            assert db.get(AppSettings, 1).admin_session_ver == ver
    finally:
        with SessionLocal() as db:
            db.get(AppSettings, 1).admin_session_ver = before
            db.commit()


def test_origin_check(admin):
    made = admin.post("/api/admin/members/bulk", json={"names": ["OR_Member"]}).json()["created"][0]
    c = login(made["id"], made["code"])
    body = {"phone": "0912345678"}
    # 別的網站發出的寫入請求：就算帶了正確的 CSRF token 也擋下
    assert c.put("/api/phonebook/me", json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.put("/api/phonebook/me", json=body, headers={"Origin": "null"}).status_code == 403
    # 同一個網站（TestClient 的主機是 testserver）、或沒有 Origin：正常
    assert c.put("/api/phonebook/me", json=body, headers={"Origin": "http://testserver"}).status_code == 200
    assert c.put("/api/phonebook/me", json=body).status_code == 200
    # 讀取（GET）不檢查
    assert c.get("/api/phonebook", headers={"Origin": "https://evil.example"}).status_code == 200


def test_demo_cookie_name():
    env = {**os.environ, "APP_ENV": "demo", "SECRET_KEY": "k" * 40, "DEMO_STUDENT_ID": "s1234567"}
    r = subprocess.run([sys.executable, "-c", "from app import config; print(config.SESSION_COOKIE)"],
                       env=env, capture_output=True, text=True)
    assert r.stdout.strip() == "s1234567_lodging_session", r.stderr
    from app import config
    assert config.SESSION_COOKIE == "lodging_session"  # 正式環境不變，社員不會被登出
