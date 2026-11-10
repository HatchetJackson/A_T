"""版本 17.4：課堂 Demo 用的示範環境。"""
import os
import subprocess
import sys

from starlette.requests import Request

from app import config, demo
from app.db import AppSettings, SessionLocal
from app.security import client_ip
from tests.test_flow import admin, client  # noqa: F401

KEY = "k" * 40


def _run(code, **env):
    full = {**os.environ, "APP_ENV": "demo", "SECRET_KEY": KEY, "DEMO_STUDENT_ID": "s1234567",
            "DATABASE_URL": "postgresql://neon.example/prod", **env}
    return subprocess.run([sys.executable, "-c", code], env=full, capture_output=True, text=True, cwd=os.getcwd())


def test_demo_config_guards():
    # 示範環境不讀 DATABASE_URL（.env 裡的 Neon 網址不會被拿來示範），預設本機 demo.db
    r = _run("from app import config; print(config.DATABASE_URL, config.PUBLIC_BASE_URL, config.DEMO_COOKIE_PATH)")
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["sqlite:///./demo.db", "https://demo.wke.csie.ncnu.edu.tw/s1234567/", "/s1234567/"]
    assert _run("import app.config", DEMO_DATABASE_URL="postgresql://x/y").returncode != 0
    assert _run("import app.config", DEMO_STUDENT_ID="").returncode != 0
    assert _run("import app.config", DEMO_STUDENT_ID="../x").returncode != 0
    assert _run("import app.config", SECRET_KEY="short").returncode != 0
    assert _run("import app.config", APP_ENV="staging").returncode != 0
    # seed 腳本不在示範環境就拒絕執行
    r = subprocess.run([sys.executable, "-m", "scripts.seed_demo"], env={**os.environ, "APP_ENV": "development"},
                       capture_output=True, text=True)
    assert r.returncode != 0 and "APP_ENV=demo" in r.stderr


def _req(headers, host="10.0.0.5"):
    scope = {"type": "http", "method": "GET", "path": "/", "headers": [(k.encode(), v.encode()) for k, v in headers.items()],
             "client": ("172.20.0.1", 5000), "server": (host, 7777), "scheme": "http", "query_string": b""}
    return Request(scope)


def test_proxy_helpers(monkeypatch):
    monkeypatch.setattr(config, "IS_DEMO", True)
    monkeypatch.setattr(config, "DEMO_COOKIE_PATH", "/s1234567/")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://demo.wke.csie.ncnu.edu.tw/s1234567/")
    # 代理附在最右邊的才是真實來源；沒有代理就用連線位址
    assert client_ip(_req({"x-forwarded-for": "1.1.1.1, 203.0.113.9"})) == "203.0.113.9"
    assert client_ip(_req({})) == "172.20.0.1"
    assert demo.oauth_redirect_uri(_req({"x-forwarded-for": "203.0.113.9"})) == \
        "https://demo.wke.csie.ncnu.edu.tw/s1234567/auth/google/callback"
    assert demo.oauth_redirect_uri(_req({})) == "https://demo.wke.csie.ncnu.edu.tw/s1234567/auth/google/callback"
    assert demo.oauth_redirect_uri(_req({}, host="127.0.0.1")) is None
    c = demo._restrict_cookie("lodging_session=abc; path=/; Max-Age=10; httponly; samesite=lax")
    assert c.endswith("path=/s1234567/; secure") and "path=/;" not in c and "httponly" in c
    monkeypatch.setattr(config, "IS_DEMO", False)
    assert client_ip(_req({"x-forwarded-for": "9.9.9.9"})) == "172.20.0.1"  # 非示範環境不相信這個標頭


def test_identity_switch(admin, monkeypatch):
    made = admin.post("/api/admin/members/bulk", json={"names": ["DM_Player"]}).json()["created"][0]
    c = client()
    # 不是示範環境：路由像不存在一樣
    assert c.get("/api/demo/identities").status_code == 404
    assert c.get("/api/session").json()["demo"] is False

    monkeypatch.setattr(config, "IS_DEMO", True)
    with SessionLocal() as db:
        ver_before = db.get(AppSettings, 1).admin_session_ver
        db.get(AppSettings, 1).demo_data = False
        db.commit()
    assert c.get("/api/demo/identities").status_code == 404  # 資料庫不是示範資料
    with SessionLocal() as db:
        db.get(AppSettings, 1).demo_data = True
        db.commit()
    try:
        s = c.get("/api/session").json()
        assert s["demo"] is True and s["demo_operator"] is False
        # 沒用 Google 登入過的人（例如同學）不能切換
        assert c.get("/api/demo/identities").status_code == 403
        assert c.post("/api/demo/switch", json={"member_id": None}).status_code == 403
        assert c.get("/api/admin/overview").status_code == 403

        # 示範操作者（測試用：直接寫入 session，等同 Google 登入成功）
        from starlette.responses import JSONResponse
        from starlette.routing import Route
        from tests.test_flow import app

        def _op(request):
            request.session["demo_operator"] = "admin@test.dev"
            return JSONResponse({})
        app.router.routes.insert(0, Route("/__test_demo_operator", _op))
        assert c.get("/__test_demo_operator").status_code == 200
        assert c.get("/api/session").json()["demo_operator"] is True
        names = {m["name"] for m in c.get("/api/demo/identities").json()["members"]}
        assert "DM_Player" in names
        # 切換仍要 CSRF
        bare = c.headers.pop("X-CSRF-Token")
        assert c.post("/api/demo/switch", json={"member_id": made["id"]}).status_code == 403
        c.headers["X-CSRF-Token"] = bare
        assert c.post("/api/demo/switch", json={"member_id": 999999}).status_code == 404
        assert c.post("/api/demo/switch", json={"member_id": made["id"]}).status_code == 200
        s = c.get("/api/session").json()
        assert s["member"]["name"] == "DM_Player" and not s["is_admin"] and not s["can_admin"]
        assert c.get("/api/admin/overview").status_code == 403
        assert c.post("/api/demo/switch", json={"member_id": None}).status_code == 200
        s = c.get("/api/session").json()
        assert s["is_admin"] and s["member"] is None
        assert c.get("/api/admin/overview").status_code == 200
        # 登出管理員：切換權限一起取消
        assert c.post("/auth/admin-logout").status_code == 200
        assert c.get("/api/demo/identities").status_code == 403
    finally:
        with SessionLocal() as db:
            st = db.get(AppSettings, 1)
            st.demo_data = False
            st.admin_session_ver = ver_before  # 管理員登出會讓版本號 +1；還原，以免影響同一模組其他測試的管理員
            db.commit()


def test_board_helper_driver_not_warned(admin):
    """接送駕駛不需要這段交通（專程來載人），看板不該顯示「駕駛這段沒有選自己開車」。"""
    admin.post("/api/admin/dates", json={"start": "2029-09-03", "end": "2029-09-03"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2029-09-03")
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["DB_Helper", "DB_Driver"]}).json()["created"]}
    admin.post(f"/api/admin/members/{made['DB_Helper']['id']}/role", json={"role": "helper"})
    from tests.test_flow import login
    drv = login(made["DB_Driver"]["id"], made["DB_Driver"]["code"])
    entries = [{"date_id": d["id"], "mode": "day_trip" if d["id"] == did else "absent"} for d in drv.get("/api/attendance").json()["dates"]]
    drv.put("/api/attendance", json={"entries": entries})
    for n in ("DB_Helper", "DB_Driver"):
        admin.post("/api/transport/manage/cars", json={"driver_id": made[n]["id"], "seats": 3})
    cars = {c["driver"]: c["id"] for c in admin.get("/api/transport/manage/overview").json()["cars"]}
    leg = [{"date_id": did, "leg": "to_venue"}]
    for n in ("DB_Helper", "DB_Driver"):
        admin.put(f"/api/transport/manage/cars/{cars[n]}", json={"seats": 3, "legs": leg})
    board = next(d for d in admin.get("/api/transport/manage/overview").json()["board"] if d["id"] == did)
    got = {c["driver"]: c["driving"] for c in next(l for l in board["legs"] if l["leg"] == "to_venue")["cars"]}
    assert got["DB_Helper"] is True       # 不需要這段：專程接送，算在開
    assert got["DB_Driver"] is True       # 需要這段：預設已改成「自己開車」
    drv.put("/api/transport/choice", json={"date_id": did, "leg": "to_venue", "kind": "self"})
    board = next(d for d in admin.get("/api/transport/manage/overview").json()["board"] if d["id"] == did)
    got = {c["driver"]: c["driving"] for c in next(l for l in board["legs"] if l["leg"] == "to_venue")["cars"]}
    assert got["DB_Driver"] is False      # 自己要去卻沒選開車：照樣提醒
