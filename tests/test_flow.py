"""端到端測試：權限、CSRF、XSS 字串、選房規則與容量。"""
import os
import re

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
os.environ["APP_ENV"] = "development"
if os.path.exists("test.db"):
    os.remove("test.db")

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.security import login_limiter


def client():
    c = TestClient(app)
    c.headers["X-CSRF-Token"] = c.get("/api/session").json()["csrf"]
    return c


@pytest.fixture(scope="module")
def admin():
    with TestClient(app) as c:
        csrf = c.get("/api/session").json()["csrf"]
        c.headers["X-CSRF-Token"] = csrf
        # 測試用：直接在 session 寫入管理員（正式程式碼沒有任何繞過登入的路徑）
        from app import config
        config.ADMIN_EMAILS.add("admin@test.dev")

        from starlette.responses import JSONResponse
        from starlette.routing import Route

        def _t(request):
            request.session["admin_email"] = "admin@test.dev"
            return JSONResponse({})
        app.router.routes.insert(0, Route("/__test_admin_login", _t))
        assert c.get("/__test_admin_login").status_code == 200
        yield c


def login(name_id, code):
    c = client()
    r = c.post("/api/login", json={"member_id": name_id, "code": code})
    assert r.status_code == 200, r.text
    return c


def test_full_flow(admin):
    anon = client()
    assert anon.get("/api/admin/overview").status_code == 403
    assert anon.get("/api/board").status_code == 401

    assert admin.post("/api/admin/dates", json={"day": "2026-12-05"}).status_code == 200
    assert admin.post("/api/admin/dates", json={"day": "2026-12-06"}).status_code == 200
    xss = '<img src=x onerror=alert(1)>'
    r = admin.post("/api/admin/members/bulk", json={"names": ["小明", "小華", "阿強", xss]})
    codes = {c["name"]: (c["id"], c["code"]) for c in r.json()["created"]}
    assert len(codes) == 4 and all(re.fullmatch(r"[2-9A-HJKMNP-Z]{6}", c) for _, c in codes.values())

    # 沒有 CSRF token 的寫入請求必須被拒絕
    bare = TestClient(app)
    bare.get("/api/session")
    mid, code = codes["小明"]
    assert bare.post("/api/login", json={"member_id": mid, "code": code}).status_code == 403

    # 錯誤個人碼
    assert client().post("/api/login", json={"member_id": mid, "code": "AAAAAA"}).status_code == 401

    ming = login(*codes["小明"])
    hua = login(*codes["小華"])
    qiang = login(*codes["阿強"])
    evil = login(*codes[xss])
    d1, d2 = [d["id"] for d in admin.get("/api/admin/overview").json()["dates"]]

    # 必須每天都填
    assert ming.put("/api/attendance", json={"entries": [{"date_id": d1, "mode": "group"}]}).status_code == 422
    assert ming.put("/api/attendance", json={"entries": [{"date_id": d1, "mode": "hack"}, {"date_id": d2, "mode": "group"}]}).status_code == 422
    ok = lambda c, a, b: c.put("/api/attendance", json={"entries": [{"date_id": d1, "mode": a}, {"date_id": d2, "mode": b}]}).status_code
    assert ok(ming, "group", "group") == 200
    assert ok(hua, "group", "self") == 200
    assert ok(qiang, "group", "group") == 200
    assert ok(evil, "day_trip", "absent") == 200

    # 規劃階段：一起訂的人看得到名單但沒有 rooms；非一起訂的人看不到名單
    b = hua.get("/api/board").json()
    assert b["phase"] == "planning" and b["hotel"] is None
    day1, day2 = b["dates"]
    assert set(day1["group_names"]) == {"小明", "小華", "阿強"} and "rooms" not in day1
    assert "group_names" not in day2 and day2["counts"]["group"] == 2
    assert "group_names" not in evil.get("/api/board").json()["dates"][0]

    # 未填旅館不能開放選房
    assert admin.put("/api/admin/settings", json={"phase": "open"}).status_code == 422
    assert admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "高雄某飯店",
                     "hotel_phone": "07-1234567"}).status_code == 200
    assert admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "x",
                     "hotel_phone": "javascript:alert(1)"}).status_code == 422

    assert admin.post("/api/admin/room-types", json={"name": "雙人房", "capacity": 2}).status_code == 200
    tid = admin.get("/api/admin/overview").json()["room_types"][0]["id"]
    admin.post("/api/admin/rooms", json={"date_id": d1, "room_type_id": tid, "count": 1})
    admin.post("/api/admin/rooms", json={"date_id": d2, "room_type_id": tid, "count": 1})
    rooms = {d["id"]: d["rooms"] for d in admin.get("/api/admin/overview").json()["dates"]}
    r1, r2 = rooms[d1][0]["id"], rooms[d2][0]["id"]

    # 非一起訂的人不能選房、也看不到分房
    assert evil.post(f"/api/rooms/{r1}/join").status_code == 403
    assert "rooms" not in evil.get("/api/board").json()["dates"][0]
    assert hua.post(f"/api/rooms/{r2}/join").status_code == 403  # 小華第二天自己訂

    # 容量檢查
    assert ming.post(f"/api/rooms/{r1}/join").status_code == 200
    assert hua.post(f"/api/rooms/{r1}/join").status_code == 200
    assert qiang.post(f"/api/rooms/{r1}/join").status_code == 409

    # 改成自己訂 → 自動從房間移出
    assert ming.post(f"/api/rooms/{r2}/join").status_code == 200
    assert ok(ming, "group", "self") == 200
    b = qiang.get("/api/board").json()
    assert b["dates"][1]["rooms"][0]["occupants"] == []
    assert qiang.post(f"/api/rooms/{r1}/join").status_code == 409

    # 鎖定後不能改
    admin.put("/api/admin/settings", json={"phase": "locked", "hotel_name": "高雄某飯店"})
    assert ok(ming, "self", "self") == 409
    assert hua.post("/api/rooms/leave", json={"date_id": d1}).status_code == 409

    # 重設個人碼後舊 session 失效
    r = admin.post(f"/api/admin/members/{codes['小明'][0]}/reset-code")
    assert r.status_code == 200
    assert ming.get("/api/board").status_code == 401

    # 新增日期後所有人 submitted 重設
    admin.post("/api/admin/dates", json={"day": "2026-12-07"})
    assert hua.get("/api/attendance").json()["submitted"] is False


def test_rate_limit():
    login_limiter.reset("ip:testclient")
    c = client()
    codes = [c.post("/api/login", json={"member_id": 2, "code": "ZZZZZZ"}).status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[-1] == 429
    login_limiter.reset("ip:testclient", "m:2")


def test_static_whitelist_and_headers():
    c = TestClient(app)
    r = c.get("/")
    assert r.status_code == 200 and "script-src 'self'" in r.headers["content-security-policy"]
    assert c.get("/js/app.js").status_code == 200
