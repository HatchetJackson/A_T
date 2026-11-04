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

    # 一次新增 12/5~12/7 三天連續 + 12/10 單日
    assert admin.post("/api/admin/dates", json={"start": "2026-12-05", "end": "2026-12-07"}).json()["added"] == 3
    assert admin.post("/api/admin/dates", json={"start": "2026-12-10", "end": "2026-12-10"}).status_code == 200
    assert admin.post("/api/admin/dates", json={"start": "2026-12-05", "end": "2026-12-05"}).status_code == 409
    assert admin.post("/api/admin/dates", json={"start": "2026-12-09", "end": "2026-12-01"}).status_code == 422
    ov = admin.get("/api/admin/overview").json()
    lodging = {d["day"]: d["lodging"] for d in ov["dates"]}
    # 只有隔天也有比賽的晚上需要住宿；最後一天與單日不需要
    assert lodging == {"2026-12-05": True, "2026-12-06": True, "2026-12-07": False, "2026-12-10": False}
    d1, d2, d3, d4 = [d["id"] for d in ov["dates"]]

    xss = '<img src=x onerror=alert(1)>'
    r = admin.post("/api/admin/members/bulk", json={"names": ["小明", "小華", "阿強", xss]})
    codes = {c["name"]: (c["id"], c["code"]) for c in r.json()["created"]}
    assert len(codes) == 4 and all(re.fullmatch(r"[2-9A-HJKMNP-Z]{6}", c) for _, c in codes.values())

    # 沒有 CSRF token 的寫入請求必須被拒絕
    bare = TestClient(app)
    bare.get("/api/session")
    mid, code = codes["小明"]
    assert bare.post("/api/login", json={"member_id": mid, "code": code}).status_code == 403
    assert client().post("/api/login", json={"member_id": mid, "code": "AAAAAA"}).status_code == 401

    ming = login(*codes["小明"])
    hua = login(*codes["小華"])
    qiang = login(*codes["阿強"])
    evil = login(*codes[xss])

    def put(c, a, b, c3="day_trip", c4="absent"):
        return c.put("/api/attendance", json={"entries": [
            {"date_id": d1, "mode": a}, {"date_id": d2, "mode": b},
            {"date_id": d3, "mode": c3}, {"date_id": d4, "mode": c4}]}).status_code

    # 必須每天都填；不需住宿的日期不能選一起訂
    assert ming.put("/api/attendance", json={"entries": [{"date_id": d1, "mode": "group"}]}).status_code == 422
    assert put(ming, "group", "group", c3="group") == 422
    assert put(ming, "hack", "group") == 422
    assert put(ming, "group", "group") == 200
    assert put(hua, "group", "self") == 200
    assert put(qiang, "group", "group") == 200
    assert put(evil, "day_trip", "absent") == 200

    b = hua.get("/api/board").json()
    assert b["phase"] == "planning" and b["hotel"] is None
    assert set(b["dates"][0]["group_names"]) == {"小明", "小華", "阿強"} and "rooms" not in b["dates"][0]
    assert "group_names" not in b["dates"][1] and b["dates"][1]["counts"]["group"] == 2
    assert b["dates"][2]["lodging"] is False
    assert "group_names" not in evil.get("/api/board").json()["dates"][0]

    # 旅館未定也可以開放選房
    assert admin.put("/api/admin/settings", json={"phase": "open"}).status_code == 200
    assert admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "x",
                     "hotel_phone": "javascript:alert(1)"}).status_code == 422

    assert admin.post("/api/admin/room-types", json={"name": "雙人房", "capacity": 2}).status_code == 200
    tid = admin.get("/api/admin/overview").json()["room_types"][0]["id"]
    admin.post("/api/admin/rooms", json={"date_id": d1, "room_type_id": tid, "count": 1})
    admin.post("/api/admin/rooms", json={"date_id": d2, "room_type_id": tid, "count": 1})
    # 不需住宿的日期不能建房間
    assert admin.post("/api/admin/rooms", json={"date_id": d3, "room_type_id": tid, "count": 1}).status_code == 422
    rooms = {d["id"]: d["rooms"] for d in admin.get("/api/admin/overview").json()["dates"]}
    r1, r2 = rooms[d1][0]["id"], rooms[d2][0]["id"]

    assert evil.post(f"/api/rooms/{r1}/join").status_code == 403
    assert "rooms" not in evil.get("/api/board").json()["dates"][0]
    assert hua.post(f"/api/rooms/{r2}/join").status_code == 403

    assert ming.post(f"/api/rooms/{r1}/join").status_code == 200
    assert hua.post(f"/api/rooms/{r1}/join").status_code == 200
    assert qiang.post(f"/api/rooms/{r1}/join").status_code == 409

    assert ming.post(f"/api/rooms/{r2}/join").status_code == 200
    assert put(ming, "group", "self") == 200
    assert qiang.get("/api/board").json()["dates"][1]["rooms"][0]["occupants"] == []

    # 刪掉 12/7 → 12/6 變成最後一天，不再需要住宿：房間刪除、一起訂改為會去
    assert put(qiang, "group", "group") == 200
    assert qiang.post(f"/api/rooms/{r2}/join").status_code == 200
    assert admin.delete(f"/api/admin/dates/{d3}").status_code == 200
    ov = admin.get("/api/admin/overview").json()
    day2 = next(d for d in ov["dates"] if d["id"] == d2)
    assert day2["lodging"] is False and day2["rooms"] == []
    assert next(m for m in ov["members"] if m["name"] == "阿強")["attendance"][str(d2)] == "day_trip"

    admin.put("/api/admin/settings", json={"phase": "locked", "hotel_name": "高雄某飯店"})
    assert hua.post("/api/rooms/leave", json={"date_id": d1}).status_code == 409

    r = admin.post(f"/api/admin/members/{codes['小明'][0]}/reset-code")
    assert r.status_code == 200
    assert ming.get("/api/board").status_code == 401

    admin.post("/api/admin/dates", json={"start": "2026-12-20", "end": "2026-12-20"})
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
