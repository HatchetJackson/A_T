"""版本 18.2：訊息與系統通知分開；集合通知改成分行格式；交通看板拖曳後一次儲存。"""
from tests.test_flow import admin, login  # noqa: F401


def _setup(admin, names, start, end, seats=2):
    admin.post("/api/admin/dates", json={"start": start, "end": end})
    days = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": names}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    for n in made:
        entries = [{"date_id": d["id"], "mode": "group" if d["lodging"] else "day_trip"}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        cs[n].put("/api/attendance", json={"entries": entries})
    return days, made, cs


def _car(admin, driver, member_client, seats, date_id):
    admin.post("/api/transport/manage/cars", json={"driver_id": driver["id"], "seats": seats})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == driver["name"])
    legs = [{"date_id": d["id"], "leg": l["leg"]} for d in member_client.get("/api/transport").json()["dates"]
            for l in d["legs"] if l["needed"] and d["id"] == date_id]
    assert admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": seats, "legs": legs}).status_code == 200
    return car, legs


def test_inbox_split_and_meet_format(admin):
    days, made, cs = _setup(admin, ["IB_Drv", "IB_Rider"], "2031-03-03", "2031-03-04")
    did = days["2031-03-03"]
    car, legs = _car(admin, made["IB_Drv"], cs["IB_Rider"], 3, did)
    leg = next(l for l in legs if l["leg"] in ("origin_to_lodging", "to_venue"))
    cs["IB_Rider"].put("/api/transport/choice", json={**leg, "kind": "car", "car_id": car["id"]})
    drv = cs["IB_Drv"]
    drv.put("/api/transport/my-car/meet", json={**leg, "time": "10:00", "place": "85度C", "campus": "out",
                                                 "map_url": "https://maps.app.goo.gl/abc"})
    assert drv.post("/api/transport/my-car/meet/notify", json=leg).json()["sent"] == 1

    msgs = cs["IB_Rider"].get("/api/messages").json()["messages"]
    meet = next(m for m in msgs if m["category"] == "meet")
    lines = meet["body"].split("\n")
    assert lines[0].startswith("【集合】") and lines[1] == "駕駛：IB_Drv"
    assert lines[2] == "集合時間：10:00" and lines[3] == "集合地點：校外 85度C"
    assert lines[4] == "導航 Map：https://maps.app.goo.gl/abc" and "Meet at" not in meet["body"]
    # 集合通知是駕駛發的 → 訊息；比賽日異動是系統自動產生的 → 系統通知
    assert meet["box"] == "messages"
    sched = [m for m in msgs if m["sender_role"] == "系統"]
    assert sched and all(m["box"] == "system" for m in sched)

    # 各自的未讀數，可以只把一個分頁標為已讀
    u = cs["IB_Rider"].get("/api/messages/unread").json()
    assert u["messages"] >= 1 and u["system"] >= 1 and u["count"] == u["messages"] + u["system"]
    assert cs["IB_Rider"].post("/api/messages/read?box=bad").status_code == 422
    assert cs["IB_Rider"].post("/api/messages/read?box=system").status_code == 200
    u2 = cs["IB_Rider"].get("/api/messages/unread").json()
    assert u2["system"] == 0 and u2["messages"] == u["messages"]

    # 管理員看到的比賽日系統公告不再被當成「管理員自己發的」
    am = admin.get("/api/messages").json()["messages"]
    assert all(not m["sent_by_me"] for m in am if m["sender_role"] == "系統")
    # 系統公告不能按快速回應
    sys_id = sched[0]["id"]
    assert cs["IB_Rider"].post(f"/api/messages/{sys_id}/react", json={"kind": "ok"}).status_code == 422


def test_arrange_board(admin):
    days, made, cs = _setup(admin, ["AB_D1", "AB_D2", "AB_P1", "AB_P2", "AB_P3"], "2031-04-07", "2031-04-07")
    did = days["2031-04-07"]
    car1, legs = _car(admin, made["AB_D1"], cs["AB_P1"], 1, did)
    car2, _ = _car(admin, made["AB_D2"], cs["AB_P1"], 1, did)
    leg = legs[0]["leg"]
    ids = {n: c["id"] for n, c in made.items()}
    put = lambda moves: admin.put("/api/transport/manage/arrange", json={"date_id": did, "moves": moves})

    # 看板帶 id，未選擇的人可以拖進空位
    board = next(d for d in admin.get("/api/transport/manage/overview").json()["board"] if d["id"] == did)
    bl = next(l for l in board["legs"] if l["leg"] == leg)
    assert ids["AB_P1"] in bl["undecided_ids"] and len(bl["undecided_ids"]) == len(bl["undecided"])
    assert {c["car_id"]: c["driver_id"] for c in bl["cars"]}[car1["id"]] == ids["AB_D1"]

    r = put([{"member_id": ids["AB_P1"], "leg": leg, "kind": "car", "car_id": car1["id"]},
             {"member_id": ids["AB_P2"], "leg": leg, "kind": "car", "car_id": car2["id"]},
             {"member_id": ids["AB_P3"], "leg": leg, "kind": "self"}])
    assert r.status_code == 200, r.text
    assert r.json()["changed"] == 3
    # 兩台都滿（各 1 位）：互換一次儲存成功（中途暫時超過不算）
    r = put([{"member_id": ids["AB_P1"], "leg": leg, "kind": "car", "car_id": car2["id"]},
             {"member_id": ids["AB_P2"], "leg": leg, "kind": "car", "car_id": car1["id"]}])
    assert r.status_code == 200, r.text
    board = next(d for d in admin.get("/api/transport/manage/overview").json()["board"] if d["id"] == did)
    bl = next(l for l in board["legs"] if l["leg"] == leg)
    pax = {c["car_id"]: c["passenger_ids"] for c in bl["cars"]}
    assert pax[car1["id"]] == [ids["AB_P2"]] and pax[car2["id"]] == [ids["AB_P1"]]
    # 被調整的人與駕駛都收到通知
    assert any("【交通安排】" in m["body"] for m in cs["AB_P1"].get("/api/messages").json()["messages"])
    assert any("AB_P2 選擇搭你的車" in m["body"] for m in cs["AB_D1"].get("/api/messages").json()["messages"])

    # 超過座位：整批取消，原本的安排不變
    r = put([{"member_id": ids["AB_P3"], "leg": leg, "kind": "car", "car_id": car1["id"]},
             {"member_id": ids["AB_P1"], "leg": leg, "kind": None}])
    assert r.status_code == 409 and "超過座位數" in r.json()["detail"]
    board = next(d for d in admin.get("/api/transport/manage/overview").json()["board"] if d["id"] == did)
    bl = next(l for l in board["legs"] if l["leg"] == leg)
    assert ids["AB_P3"] in bl["self_ids"] and ids["AB_P1"] not in bl["undecided_ids"]

    # 駕駛不能當自己車的乘客；不能替人選「自己開車」；一般成員沒有權限
    assert put([{"member_id": ids["AB_D1"], "leg": leg, "kind": "car", "car_id": car1["id"]}]).status_code == 422
    assert put([{"member_id": ids["AB_P3"], "leg": leg, "kind": "drive", "car_id": car1["id"]}]).status_code == 422
    assert cs["AB_P1"].put("/api/transport/manage/arrange", json={"date_id": did, "moves": [
        {"member_id": ids["AB_P1"], "leg": leg, "kind": "self"}]}).status_code == 403
    # 移回未選擇
    assert put([{"member_id": ids["AB_P3"], "leg": leg, "kind": None}]).status_code == 200
    board = next(d for d in admin.get("/api/transport/manage/overview").json()["board"] if d["id"] == did)
    assert ids["AB_P3"] in next(l for l in board["legs"] if l["leg"] == leg)["undecided_ids"]
