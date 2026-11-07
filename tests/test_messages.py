"""訊息通知：發送權限、收件範圍、已讀、系統自動通知（駕駛、檢視者）。"""
from tests.test_flow import admin, client, login  # noqa: F401


def test_messages_and_auto_notifications(admin):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk",
            json={"names": ["M_Player", "M_Other", "M_Coach", "M_Leader", "M_Viewer", "M_Driver"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    ids = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['M_Coach']}/role", json={"role": "coach"})
    admin.post(f"/api/admin/members/{ids['M_Leader']}/role", json={"role": "leader"})
    admin.post(f"/api/admin/members/{ids['M_Viewer']}/positions", json={"officer": "", "lodging_manager": True, "transport_manager": True})

    assert client().get("/api/messages").status_code == 401
    # 球員、領隊不能發；教練、檢視者、管理員可以
    assert cs["M_Player"].post("/api/messages", json={"body": "hi"}).status_code == 403
    assert cs["M_Leader"].post("/api/messages", json={"body": "hi"}).status_code == 403
    # 版本 15：發給所有人只限社長、副社長與管理員；教練、負責人可以發給個人
    assert cs["M_Coach"].post("/api/messages", json={"body": "x"}).status_code == 403
    assert cs["M_Coach"].post("/api/messages", json={"recipient_id": ids["M_Other"], "body": "明天 7:00 集合\n帶水"}).status_code == 200
    assert cs["M_Viewer"].post("/api/messages", json={"recipient_id": ids["M_Player"], "body": "請補繳住宿費"}).status_code == 200
    assert admin.post("/api/messages", json={"body": "   "}).status_code == 422
    assert admin.post("/api/messages", json={"recipient_id": 999999, "body": "x"}).status_code == 404
    assert cs["M_Player"].get("/api/messages").json()["can_send"] is False
    assert cs["M_Coach"].get("/api/messages").json()["can_send"] is True

    # 收件範圍：私訊只有收件人看得到
    p = cs["M_Player"].get("/api/messages").json()["messages"]
    o = cs["M_Other"].get("/api/messages").json()["messages"]
    assert any(m["body"] == "請補繳住宿費" and m["kind"] == "direct" for m in p)
    assert not any(m["body"] == "請補繳住宿費" for m in o)
    assert any(m["body"] == "明天 7:00 集合\n帶水" and m["sender_role"] == "教練" and m["sender_name"] == "M_Coach"
               and m["as_role"] == "個人" and m["category"] == "direct" for m in o)
    assert cs["M_Player"].get("/api/messages/unread").json()["count"] >= 1
    assert cs["M_Player"].post("/api/messages/read").status_code == 200
    assert cs["M_Player"].get("/api/messages/unread").json()["count"] == 0
    # 自己發的不算未讀，但看得到
    v = cs["M_Viewer"].get("/api/messages").json()["messages"]
    assert any(m["sent_by_me"] and m["to"] == "M_Player" for m in v)

    # ---- 系統通知：駕駛 ----
    admin.post("/api/admin/dates", json={"start": "2028-01-10", "end": "2028-01-11"})
    dates = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    mon, tue = dates["2028-01-10"], dates["2028-01-11"]
    for n in ("M_Player", "M_Driver", "M_Other"):
        entries = [{"date_id": d["id"], "mode": {mon: "group", tue: "day_trip"}.get(d["id"], "absent")}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200
    admin.post("/api/transport/manage/cars", json={"driver_id": ids["M_Driver"], "seats": 3 })
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "M_Driver")
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 3, "legs": [
        {"date_id": mon, "leg": "to_venue"}, {"date_id": tue, "leg": "to_home"}]})
    ride = lambda c, d, leg, kind="car": c.put("/api/transport/choice", json={"date_id": d, "leg": leg, "kind": kind,
                                                                              "car_id": car["id"] if kind == "car" else None})
    assert ride(cs["M_Player"], mon, "to_venue").status_code == 200
    assert ride(cs["M_Player"], mon, "to_venue", "self").status_code == 200
    assert ride(cs["M_Other"], tue, "to_home").status_code == 200
    d_msgs = [m["body"] for m in cs["M_Driver"].get("/api/messages").json()["messages"] if m["kind"] == "system"]
    assert any("M_Player 選擇搭你的車" in b for b in d_msgs)
    assert any("M_Player 不再搭你的車" in b and "自行前往" in b for b in d_msgs)

    # 出席變更導致不再需要那一段 → 駕駛收到通知
    admin.put("/api/admin/settings", json={"phase": "open", "hotel_name": "飯店"})
    entries = [{"date_id": d["id"], "mode": {mon: "group"}.get(d["id"], "absent")}
               for d in cs["M_Other"].get("/api/attendance").json()["dates"]]
    assert cs["M_Other"].put("/api/attendance", json={"entries": entries}).status_code == 200
    d_msgs = [m["body"] for m in cs["M_Driver"].get("/api/messages").json()["messages"]]
    assert any("M_Other" in b and "出席變更" in b for b in d_msgs)

    # ---- 系統通知：檢視者（開放選房後，一起訂相關的出席變動）----
    entries = [{"date_id": d["id"], "mode": {mon: "day_trip", tue: "day_trip"}.get(d["id"], "absent")}
               for d in cs["M_Player"].get("/api/attendance").json()["dates"]]
    assert cs["M_Player"].put("/api/attendance", json={"entries": entries}).status_code == 200
    v_msgs = [m["body"] for m in cs["M_Viewer"].get("/api/messages").json()["messages"] if m["kind"] == "system"]
    assert any("【出席變更】M_Player" in b and "和大家一起訂 → 當日返回" in b for b in v_msgs)
    # 一般成員看不到別人的系統通知
    assert not any("【出席變更】M_Player" in m["body"] for m in cs["M_Other"].get("/api/messages").json()["messages"])

    # 管理員減少座位 → 被移出的乘客收到通知
    assert ride(cs["M_Player"], mon, "to_venue").status_code == 200
    assert ride(cs["M_Other"], mon, "to_venue").status_code == 200
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 1, "legs": [
        {"date_id": mon, "leg": "to_venue"}, {"date_id": tue, "leg": "to_home"}]})
    o_msgs = [m["body"] for m in cs["M_Other"].get("/api/messages").json()["messages"]]
    assert any("車位減少" in b for b in o_msgs)
