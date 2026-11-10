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
            from app.security import grant_admin
            grant_admin(request, "admin@test.dev")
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


def test_prices_viewer_payments(admin):
    admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "飯店"})
    admin.post("/api/admin/dates", json={"start": "2027-01-10", "end": "2027-01-12"})
    ov = admin.get("/api/admin/overview").json()
    n1, n2 = [d["id"] for d in ov["dates"] if d["day"] in ("2027-01-10", "2027-01-11")]
    assert admin.post("/api/admin/room-types", json={"name": "三人房", "capacity": 3, "price": 3000}).status_code == 200
    assert admin.post("/api/admin/room-types", json={"name": "貴房", "capacity": 2, "price": -5}).status_code == 422
    tid = next(t["id"] for t in admin.get("/api/admin/overview").json()["room_types"] if t["name"] == "三人房")
    for n in (n1, n2):
        admin.post("/api/admin/rooms", json={"date_id": n, "room_type_id": tid, "count": 1})
    names = admin.post("/api/admin/members/bulk", json={"names": ["P1", "P2", "Boss"]}).json()["created"]
    cs = {c["name"]: login(c["id"], c["code"]) for c in names}
    ids = {c["name"]: c["id"] for c in names}
    for c in cs.values():
        entries = [{"date_id": d["id"], "mode": ("group" if d["id"] in (n1, n2) else "day_trip") if d["lodging"] else "day_trip"}
                   for d in c.get("/api/attendance").json()["dates"]]
        assert c.put("/api/attendance", json={"entries": entries}).status_code == 200
    rooms = {d["id"]: d["rooms"] for d in admin.get("/api/admin/overview").json()["dates"]}
    r1 = next(r["id"] for r in rooms[n1] if r["type"] == "三人房")
    r2 = next(r["id"] for r in rooms[n2] if r["type"] == "三人房")
    cs["P1"].post(f"/api/rooms/{r1}/join"); cs["P2"].post(f"/api/rooms/{r1}/join"); cs["P1"].post(f"/api/rooms/{r2}/join")
    b = cs["P1"].get("/api/board").json()
    # 實際入住人數分攤：第一晚 3000/2=1500，第二晚一人住 3000
    assert b["my_cost"]["total"] == 4500 and b["perms"] == []
    room = next(r for r in next(d for d in b["dates"] if d["id"] == n1)["rooms"] if r["id"] == r1)
    assert room["share_now"] == 1500 and room["share_full"] == 1000
    # 任何人都看得到各類別名單（含未填寫）
    lists = next(d for d in b["dates"] if d["id"] == n1)["lists"]
    assert {"P1", "P2", "Boss"} <= set(lists["group"]) and isinstance(lists["unfilled"], list)

    # 一般成員不能看付款或標記
    assert cs["P1"].get("/api/payments").status_code == 403
    assert cs["P1"].post(f"/api/payments/{ids['P1']}", json={"paid": True}).status_code == 403
    # 設為檢視者後可以
    assert admin.post(f"/api/admin/members/{ids['Boss']}/positions", json={"officer": "", "lodging_manager": True, "transport_manager": True}).status_code == 200
    pay = cs["Boss"].get("/api/payments")
    assert pay.status_code == 200
    row = next(r for r in pay.json()["rows"] if r["name"] == "P1")
    assert row["total"] == 4500 and len(row["nights"]) == 2
    assert cs["Boss"].post(f"/api/payments/{ids['P1']}", json={"paid": True}).status_code == 200
    assert cs["P1"].get("/api/board").json()["my_cost"]["paid"] is True
    # 檢視者不能動管理功能
    # 住宿負責人可以管理住宿（房型、房間、分配），但不能動日期與成員
    assert cs["Boss"].get("/api/admin/overview").status_code == 200
    assert cs["Boss"].post("/api/admin/members", json={"name": "X"}).status_code == 403
    # 金額變動要提醒
    admin.put(f"/api/admin/room-types/{tid}", json={"price": 3600})
    c = cs["P1"].get("/api/board").json()["my_cost"]
    assert c["total"] == 5400 and c["changed"] is True and c["paid_amount"] == 4500
    # 取消檢視者後立即失效
    admin.post(f"/api/admin/members/{ids['Boss']}/positions", json={"officer": "", "lodging_manager": False, "transport_manager": False})
    assert cs["Boss"].get("/api/payments").status_code == 403
    assert admin.get("/api/payments").status_code == 200


def test_reserve_and_assign(admin):
    admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "飯店"})
    admin.post("/api/admin/dates", json={"start": "2027-03-01", "end": "2027-03-05"})
    admin.post("/api/admin/room-types", json={"name": "女生雙人房", "capacity": 2, "price": 2000})
    admin.post("/api/admin/room-types", json={"name": "男生四人房", "capacity": 4, "price": 4000})
    ov = admin.get("/api/admin/overview").json()
    nights = [d["id"] for d in ov["dates"] if "2027-03-01" <= d["day"] <= "2027-03-04"]
    types = {t["name"]: t["id"] for t in ov["room_types"]}
    for n in nights:
        admin.post("/api/admin/rooms", json={"date_id": n, "room_type_id": types["女生雙人房"], "count": 1})
        admin.post("/api/admin/rooms", json={"date_id": n, "room_type_id": types["男生四人房"], "count": 1})
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["GirlA", "GirlB", "Boy1"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    def attend(c, group_nights):
        entries = [{"date_id": d["id"], "mode": ("group" if d["id"] in group_nights else "day_trip") if d["lodging"] else "day_trip"}
                   for d in c.get("/api/attendance").json()["dates"]]
        assert c.put("/api/attendance", json={"entries": entries}).status_code == 200
    attend(cs["GirlA"], nights); attend(cs["GirlB"], nights[3:]); attend(cs["Boy1"], nights)

    rooms = {d["id"]: d["rooms"] for d in admin.get("/api/admin/overview").json()["dates"]}
    girl = {n: next(r["id"] for r in rooms[n] if r["type"] == "女生雙人房") for n in nights}
    boy = {n: next(r["id"] for r in rooms[n] if r["type"] == "男生四人房") for n in nights}

    # 保留四晚的女生房
    assert admin.put(f"/api/admin/rooms/{girl[nights[0]]}/reserve", json={"reserved": True, "apply_all": True}).json()["updated"] >= 4
    # 指定 GirlA 四晚、GirlB 只有最後一晚一起訂
    r = admin.post(f"/api/admin/rooms/{girl[nights[0]]}/assign", json={"member_id": made["GirlA"]["id"], "apply_all": True}).json()
    assert len(r["assigned"]) == 4
    r = admin.post(f"/api/admin/rooms/{girl[nights[0]]}/assign", json={"member_id": made["GirlB"]["id"], "apply_all": True})
    assert r.status_code == 422  # 第一晚 GirlB 沒有一起訂
    r = admin.post(f"/api/admin/rooms/{girl[nights[3]]}/assign", json={"member_id": made["GirlB"]["id"], "apply_all": True}).json()
    assert r["assigned"] == ["2027-03-04"]

    # 男生不能選進保留房；女生不能自行離開或換房
    assert cs["Boy1"].post(f"/api/rooms/{girl[nights[1]]}/join").status_code == 403
    assert cs["GirlA"].post("/api/rooms/leave", json={"date_id": nights[0]}).status_code == 403
    assert cs["GirlA"].post(f"/api/rooms/{boy[nights[0]]}/join").status_code == 403
    assert cs["Boy1"].post(f"/api/rooms/{boy[nights[0]]}/join").status_code == 200
    # 一般成員不能呼叫管理 API
    assert cs["Boy1"].post(f"/api/admin/rooms/{girl[nights[0]]}/assign", json={"member_id": made["Boy1"]["id"]}).status_code == 403
    # 房間已滿
    assert admin.post(f"/api/admin/rooms/{girl[nights[3]]}/assign", json={"member_id": made["Boy1"]["id"]}).status_code == 409
    b = cs["GirlA"].get("/api/board").json()
    d0 = next(d for d in b["dates"] if d["id"] == nights[0])
    assert next(x for x in d0["rooms"] if x["id"] == girl[nights[0]])["reserved"] is True
    assert b["my_cost"]["total"] == 2000 * 3 + 1000
    # 取消保留後可自行離開
    admin.put(f"/api/admin/rooms/{girl[nights[0]]}/reserve", json={"reserved": False, "apply_all": False})
    assert cs["GirlA"].post("/api/rooms/leave", json={"date_id": nights[0]}).status_code == 200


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
