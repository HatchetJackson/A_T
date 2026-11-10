"""版本 17.7.2：從學校出發的路段，集合可標示校內／校外；選車時看得到集合資訊。"""
from tests.test_flow import admin, login  # noqa: F401


def test_meet_campus(admin):
    admin.post("/api/admin/dates", json={"start": "2030-10-07", "end": "2030-10-08"})
    days = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    mon, tue = days["2030-10-07"], days["2030-10-08"]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["CM_Drv", "CM_Rider"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    for n in made:  # 第一天一起住，第二天比完回家
        entries = [{"date_id": d["id"], "mode": "group" if d["lodging"] else "day_trip"} for d in cs[n].get("/api/attendance").json()["dates"]]
        cs[n].put("/api/attendance", json={"entries": entries})
    admin.post("/api/transport/manage/cars", json={"driver_id": made["CM_Drv"]["id"], "seats": 3})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "CM_Drv")
    legs = [{"date_id": d["id"], "leg": l["leg"]} for d in cs["CM_Rider"].get("/api/transport").json()["dates"]
            for l in d["legs"] if l["needed"]]
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 3, "legs": legs})
    origin_leg = next(l for l in legs if l["leg"] in ("origin_to_lodging", "to_venue"))
    other_leg = next((l for l in legs if l["leg"] == "lodging_to_venue"), None)
    drv = cs["CM_Drv"]
    # 不合法的值
    assert drv.put("/api/transport/my-car/meet", json={**origin_leg, "time": "07:00", "place": "校門", "campus": "maybe"}).status_code == 422
    assert drv.put("/api/transport/my-car/meet", json={**origin_leg, "time": "07:00", "place": "校門", "campus": "out"}).status_code == 200
    # 從住宿處出發的路段：校內／校外不適用，存成空白
    if other_leg:
        assert drv.put("/api/transport/my-car/meet", json={**other_leg, "time": "08:00", "place": "旅館", "campus": "in"}).status_code == 200
    # 乘客選車時就看得到集合資訊與校外
    v = cs["CM_Rider"].get("/api/transport").json()
    assert v["origin_legs"] == ["origin_to_lodging", "to_venue"]
    leg = next(l for d in v["dates"] if d["id"] == origin_leg["date_id"] for l in d["legs"] if l["leg"] == origin_leg["leg"])
    opt = next(o for o in leg["options"] if o.get("car_id") == car["id"])
    assert opt["meet"]["campus"] == "out" and opt["meet"]["time"] == "07:00"
    if other_leg:
        leg2 = next(l for d in v["dates"] if d["id"] == other_leg["date_id"] for l in d["legs"] if l["leg"] == "lodging_to_venue")
        assert next(o for o in leg2["options"] if o.get("car_id") == car["id"])["meet"]["campus"] == ""
    # 上車後通知內容包含「校外」
    cs["CM_Rider"].put("/api/transport/choice", json={**origin_leg, "kind": "car", "car_id": car["id"]})
    assert drv.post("/api/transport/my-car/meet/notify", json=origin_leg).json()["sent"] == 1
    assert any("在 校外 校門 集合" in m["body"] for m in cs["CM_Rider"].get("/api/messages").json()["messages"])
    # 交通看板也有
    board = admin.get("/api/transport/manage/overview").json()["board"]
    cars = [c for d in board if d["id"] == origin_leg["date_id"] for l in d["legs"] if l["leg"] == origin_leg["leg"] for c in l["cars"] if c["driver"] == "CM_Drv"]
    assert cars[0]["meet"]["campus"] == "out"
