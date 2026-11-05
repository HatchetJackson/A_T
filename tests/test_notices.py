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
    admin.post(f"/api/admin/members/{made['N_Viewer']['id']}/viewer", json={"is_viewer": True})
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
