"""版本 18.2.1：管理員修改成員名字；住宿負責人修改房間名稱（所有晚上一起改）。"""
from tests.test_flow import admin, client, login  # noqa: F401


def test_rename_member_keeps_everything(admin):
    admin.post("/api/admin/dates", json={"start": "2031-05-05", "end": "2031-05-06"})
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["RN_Old", "RN_Other"]}).json()["created"]}
    me = made["RN_Old"]
    c = login(me["id"], me["code"])
    entries = [{"date_id": d["id"], "mode": "group" if d["lodging"] else "day_trip"}
               for d in c.get("/api/attendance").json()["dates"]]
    assert c.put("/api/attendance", json={"entries": entries}).status_code == 200
    admin.post(f"/api/admin/members/{me['id']}/positions",
               json={"officer": "vice_president", "lodging_manager": True, "transport_manager": False})
    c.post("/api/messages", json={"to": "all", "body": "RN 測試公告"})

    # 名字重複、空白 → 拒絕
    assert admin.put(f"/api/admin/members/{me['id']}/name", json={"name": "RN_Other"}).status_code == 409
    assert admin.put(f"/api/admin/members/{me['id']}/name", json={"name": "   "}).status_code == 422
    # 一般成員不能改名
    assert c.put(f"/api/admin/members/{me['id']}/name", json={"name": "RN_Hack"}).status_code in (401, 403)

    assert admin.put(f"/api/admin/members/{me['id']}/name", json={"name": "RN_New"}).status_code == 200
    m = next(x for x in admin.get("/api/admin/overview").json()["members"] if x["id"] == me["id"])
    assert m["name"] == "RN_New" and m["officer"] == "vice_president" and m["lodging_manager"]
    assert all(m["attendance"].get(str(e["date_id"])) == e["mode"] for e in entries)
    # 已登入的 session 不受影響；舊的個人碼仍可登入
    s = c.get("/api/session").json()
    assert s.get("name") == "RN_New" or "RN_New" in str(s)
    login(me["id"], me["code"])
    # 本人收到通知；自己發過的訊息署名更新
    msgs = c.get("/api/messages").json()["messages"]
    assert any("改為「RN_New」" in x["body"] for x in msgs)
    assert all(x["sender"] == "RN_New" for x in msgs if x["body"] == "RN 測試公告")


def test_rename_rooms(admin):
    admin.post("/api/admin/dates", json={"start": "2031-06-02", "end": "2031-06-04"})
    ov = admin.get("/api/admin/overview").json()
    nights = [d["id"] for d in ov["dates"] if d["day"] in ("2031-06-02", "2031-06-03")]
    assert admin.post("/api/admin/room-types", json={"name": "RL雙", "capacity": 2, "price": 2000}).status_code == 200
    tid = next(t["id"] for t in admin.get("/api/admin/overview").json()["room_types"] if t["name"] == "RL雙")
    for d in nights:
        admin.post("/api/admin/rooms", json={"date_id": d, "room_type_id": tid, "count": 2})

    def labels():
        o = admin.get("/api/admin/overview").json()
        return {d["id"]: sorted(r["label"] for r in d["rooms"]) for d in o["dates"] if d["id"] in nights}

    assert labels() == {d: ["RL雙 1", "RL雙 2"] for d in nights}
    # 批次：所有晚上的「RL雙 1」→ 201、「RL雙 2」→ 202
    r = admin.put("/api/admin/room-labels", json={"renames": [{"old": "RL雙 1", "new": "201"}, {"old": "RL雙 2", "new": "202"}]})
    assert r.status_code == 200 and r.json()["changed"] == 4
    assert labels() == {d: ["201", "202"] for d in nights}
    # 互換也可以
    assert admin.put("/api/admin/room-labels", json={"renames": [{"old": "201", "new": "202"}, {"old": "202", "new": "201"}]}).status_code == 200
    # 同一晚重複 → 409，整批不變
    r = admin.put("/api/admin/room-labels", json={"renames": [{"old": "201", "new": "202"}]})
    assert r.status_code == 409 and "不能重複" in r.json()["detail"]
    assert labels() == {d: ["201", "202"] for d in nights}

    # 單間：只改這一晚
    o = admin.get("/api/admin/overview").json()
    room = next(r for d in o["dates"] if d["id"] == nights[0] for r in d["rooms"] if r["label"] == "201")
    assert admin.put(f"/api/admin/rooms/{room['id']}/label", json={"label": "201A", "apply_all": False}).status_code == 200
    assert labels() == {nights[0]: ["201A", "202"], nights[1]: ["201", "202"]}
    # 新增房間時跳過已經存在的名稱，不會重複
    admin.put(f"/api/admin/rooms/{room['id']}/label", json={"label": "RL雙 3", "apply_all": False})
    admin.post("/api/admin/rooms", json={"date_id": nights[0], "room_type_id": tid, "count": 1})
    assert labels()[nights[0]] == ["202", "RL雙 3", "RL雙 4"]
    # 一般成員不能改
    anon = client()
    assert anon.put("/api/admin/room-labels", json={"renames": [{"old": "202", "new": "x"}]}).status_code in (401, 403)
