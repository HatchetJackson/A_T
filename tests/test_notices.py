"""注意事項與球員出席名單的權限測試。"""
from fastapi.testclient import TestClient

from app.main import app
from tests.test_flow import admin, client, login  # noqa: F401


def test_notices_and_roster(admin):
    anon = client()
    assert anon.get("/api/notices").status_code == 401
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk",
            json={"names": ["N_Player", "N_Coach", "N_Viewer", "N_Absent"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}

    # 預設內容已放好，所有登入者可看
    r = cs["N_Player"].get("/api/notices").json()
    assert r["can_edit"] is False
    titles = [s["title"] for s in r["sections"]]
    assert any("所有人" in t for t in titles) and any("領隊" in t for t in titles)
    assert any("護脛" in i for i in r["sections"][0]["items"])
    assert r["sections"][1]["audience"] == "staff"

    # 一般成員不能編輯；檢視者可以
    new = {"sections": [{"title": "集合時間 Meeting time", "audience": "all", "body": "7:00 校門口\n\n  帶水壺  "}]}
    assert cs["N_Player"].put("/api/notices", json=new).status_code == 403
    # 版本 16.2.1：住宿、交通負責人不能編輯；只有社長、副社長與管理員可以
    admin.post(f"/api/admin/members/{made['N_Viewer']['id']}/positions", json={"officer": "", "lodging_manager": True, "transport_manager": True})
    assert cs["N_Viewer"].get("/api/notices").json()["can_edit"] is False
    assert cs["N_Viewer"].put("/api/notices", json=new).status_code == 403
    admin.post(f"/api/admin/members/{made['N_Viewer']['id']}/positions", json={"officer": "vice_president"})
    assert cs["N_Viewer"].get("/api/notices").json()["can_edit"] is True
    assert cs["N_Viewer"].put("/api/notices", json=new).status_code == 200
    r = cs["N_Player"].get("/api/notices").json()
    assert r["sections"] == [{"title": "集合時間 Meeting time", "audience": "all", "items": ["7:00 校門口", "帶水壺"]}]
    assert cs["N_Viewer"].put("/api/notices", json={"sections": [{"title": "x", "audience": "boss", "body": ""}]}).status_code == 422
    # 內容以純文字儲存與回傳（前端用 textContent 顯示）
    xss = {"sections": [{"title": "<script>alert(1)</script>", "audience": "all", "body": "<img src=x onerror=alert(1)>"}]}
    assert admin.put("/api/notices", json=xss).status_code == 200
    assert admin.get("/api/notices").json()["sections"][0]["items"] == ["<img src=x onerror=alert(1)>"]

    # 球員出席名單：教練、領隊、檢視者看得到；一般球員看不到
    admin.post("/api/admin/dates", json={"start": "2027-09-01", "end": "2027-09-01"})
    admin.post(f"/api/admin/members/{made['N_Coach']['id']}/role", json={"role": "coach"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2027-09-01")
    for name, mode in (("N_Player", "day_trip"), ("N_Absent", "absent")):
        entries = [{"date_id": d["id"], "mode": mode if d["id"] == did else "absent"}
                   for d in cs[name].get("/api/attendance").json()["dates"]]
        assert cs[name].put("/api/attendance", json={"entries": entries}).status_code == 200
    day = lambda c: next(d for d in c.get("/api/board").json()["dates"] if d["id"] == did)
    assert "roster" not in day(cs["N_Player"])
    roster = day(cs["N_Coach"])["roster"]
    assert "N_Player" in roster["going"] and "N_Absent" in roster["absent"]
    assert "N_Coach" not in roster["going"] + roster["absent"] + roster["unfilled"]  # 教練不算球員
    assert "roster" in day(cs["N_Viewer"])


def test_history_helper_roster(admin):
    admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "飯店"})
    admin.post("/api/admin/dates", json={"start": "2027-11-01", "end": "2027-11-02"})
    ids = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    mon, tue = ids["2027-11-01"], ids["2027-11-02"]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk",
            json={"names": ["H_Player", "H_Helper", "H_Viewer", "H_Leader"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    admin.post(f"/api/admin/members/{made['H_Helper']['id']}/role", json={"role": "helper"})
    admin.post(f"/api/admin/members/{made['H_Leader']['id']}/role", json={"role": "leader"})
    admin.post(f"/api/admin/members/{made['H_Viewer']['id']}/positions", json={"officer": "", "lodging_manager": True, "transport_manager": True})

    def att(c, rows):
        entries = [{"date_id": d["id"], "mode": rows.get(d["id"], "absent")} for d in c.get("/api/attendance").json()["dates"]]
        return c.put("/api/attendance", json={"entries": entries}).status_code

    # 接送駕駛不能用住宿功能，但可以用交通與注意事項
    assert cs["H_Helper"].get("/api/board").status_code == 403
    assert cs["H_Helper"].get("/api/attendance").status_code == 403
    assert cs["H_Helper"].get("/api/transport").status_code == 200
    assert cs["H_Helper"].get("/api/notices").status_code == 200
    assert cs["H_Helper"].get("/api/session").json()["member"]["role"] == "helper"

    # 一起訂 → 選房 → 改當日返回：紀錄出席變更與系統自動移出房間
    assert att(cs["H_Player"], {mon: "group", tue: "day_trip"}) == 200
    tid = admin.get("/api/admin/overview").json()["room_types"][0]["id"]
    admin.post("/api/admin/rooms", json={"date_id": mon, "room_type_id": tid, "count": 1})
    room = next(d for d in admin.get("/api/admin/overview").json()["dates"] if d["id"] == mon)["rooms"][0]
    assert cs["H_Player"].post(f"/api/rooms/{room['id']}/join").status_code == 200
    assert att(cs["H_Player"], {mon: "day_trip", tue: "day_trip"}) == 200

    # 不會出現在住宿名單（接送駕駛）
    lists = next(d for d in cs["H_Player"].get("/api/board").json()["dates"] if d["id"] == mon)["lists"]
    assert "H_Helper" not in sum(lists.values(), [])

    # 只有管理員、檢視者可看變更紀錄
    assert cs["H_Player"].get("/api/history").status_code == 403
    rows = cs["H_Viewer"].get(f"/api/history?member_id={made['H_Player']['id']}").json()["rows"]
    att_rows = [r for r in rows if r["kind"] == "attendance" and r["day"] == "2027-11-01"]
    assert [(r["before"], r["after"]) for r in att_rows] == [("和大家一起訂", "當日返回"), ("未填寫", "和大家一起訂")]
    room_rows = [r for r in rows if r["kind"] == "room"]
    assert room_rows[0]["after"] == "未選房" and "系統" in room_rows[0]["actor"]
    assert room_rows[1]["before"] == "未選房" and room_rows[1]["actor"] == "H_Player"
    assert att_rows[0]["phase"] == "open"
    assert admin.get("/api/history?kind=room").status_code == 200
    assert admin.get("/api/history?day=bad").status_code == 422

    # 交通代改也會留下紀錄（標示代改者）
    cs["H_Viewer"].put("/api/transport/manage/choice", json={"member_id": made["H_Player"]["id"], "date_id": tue,
                       "leg": "to_venue", "kind": "self"})
    t = admin.get(f"/api/history?member_id={made['H_Player']['id']}&kind=transport").json()["rows"][0]
    assert t["after"] == "自行前往" and "代改" in t["actor"] and "H_Viewer" in t["actor"]

    # 球員出席名單頁：教練/領隊/檢視者/管理員可看
    assert cs["H_Player"].get("/api/roster").status_code == 403
    assert cs["H_Leader"].get("/api/roster").status_code == 200
    assert admin.get("/api/roster").status_code == 200
    r = next(d for d in cs["H_Viewer"].get("/api/roster").json()["dates"] if d["id"] == mon)
    assert "H_Player" in r["going"] and "H_Helper" not in sum((r[k] for k in ("going", "absent", "stay_only", "unfilled")), [])
