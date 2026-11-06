"""交通功能測試：依出席決定需要的段、權限、車位與小巴名額、費用計算。"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///./test.db")

from fastapi.testclient import TestClient

from app.main import app
from tests.test_flow import admin, client, login  # noqa: F401  共用 fixture 與工具


def setup_trip(admin):
    admin.post("/api/admin/dates", json={"start": "2027-05-03", "end": "2027-05-07"})  # 一～五
    ov = admin.get("/api/admin/overview").json()
    ids = {d["day"]: d["id"] for d in ov["dates"]}
    days = [ids[f"2027-05-0{i}"] for i in range(3, 8)]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk",
            json={"names": ["T_Stay", "T_Day", "T_Driver", "T_Boss", "T_Coach"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    return days, made, cs


def attend(c, modes_by_id):
    entries = [{"date_id": d["id"], "mode": modes_by_id.get(d["id"], "absent")}
               for d in c.get("/api/attendance").json()["dates"]]
    r = c.put("/api/attendance", json={"entries": entries})
    assert r.status_code == 200, r.text


def legs_of(view, date_id):
    d = next(x for x in view["dates"] if x["id"] == date_id)
    return [l["leg"] for l in d["legs"] if l["needed"]]


def test_transport(admin):
    days, made, cs = setup_trip(admin)
    mon, tue, wed, thu, fri = days
    # 一～四一起訂、五當天回
    attend(cs["T_Stay"], {mon: "group", tue: "group", wed: "group", thu: "group", fri: "day_trip"})
    # 只有週一當日往返、週三起自己訂住一晚
    attend(cs["T_Day"], {mon: "day_trip", wed: "self", thu: "day_trip"})
    attend(cs["T_Driver"], {mon: "day_trip"})
    attend(cs["T_Boss"], {mon: "day_trip"})
    attend(cs["T_Coach"], {mon: "day_trip"})

    v = cs["T_Stay"].get("/api/transport").json()
    assert legs_of(v, mon) == ["to_venue", "to_lodging"]
    assert legs_of(v, tue) == ["lodging_to_venue", "to_lodging"]
    assert legs_of(v, fri) == ["lodging_to_venue", "to_home"]
    v = cs["T_Day"].get("/api/transport").json()
    assert legs_of(v, mon) == ["to_venue", "to_home"]
    assert legs_of(v, tue) == []
    assert legs_of(v, wed) == ["to_venue", "to_lodging"]
    assert legs_of(v, thu) == ["lodging_to_venue", "to_home"]
    assert "T_Day" in next(x for x in cs["T_Stay"].get("/api/transport").json()["dates"] if x["id"] == tue)["not_going"]

    # 一般成員不能管理交通
    assert cs["T_Stay"].get("/api/transport/manage/overview").status_code == 403
    assert cs["T_Stay"].put(f"/api/transport/manage/minibus/{mon}", json={"price": 3000, "legs": ["to_venue"]}).status_code == 403

    # 管理員設定：出發地名稱、小巴週一兩段、駕駛一台車（1 個座位、每趟 100）
    assert admin.put("/api/transport/manage/settings", json={"origin_name": "暨大", "transport_locked": False, "bus_enabled": True,
                     "fare_long": 100, "fare_short": 30}).status_code == 200
    assert admin.put(f"/api/transport/manage/minibus/{mon}",
                     json={"price": 3000, "capacity": 2, "legs": ["to_venue", "to_home", "to_lodging"]}).status_code == 200
    assert admin.post("/api/transport/manage/cars", json={"driver_id": made["T_Driver"]["id"], "seats": 1, "fare": 100}).status_code == 200
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "T_Driver")
    assert admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 1, "fare": 100, "legs": [
        {"date_id": mon, "leg": "to_venue"}, {"date_id": mon, "leg": "to_home"}]}).status_code == 200
    v = cs["T_Stay"].get("/api/transport").json()
    assert v["labels"]["to_venue"]["zh"] == "暨大 → 比賽場地"

    put = lambda c, d, leg, kind, car_id=None: c.put("/api/transport/choice", json={
        "date_id": d, "leg": leg, "kind": kind, "car_id": car_id}).status_code
    # 不需要的段不能選；沒開的小巴不能選
    assert put(cs["T_Day"], tue, "to_venue", "self") == 422
    assert put(cs["T_Stay"], tue, "lodging_to_venue", "minibus") == 422
    # 駕駛只能選自己開車；別人不能選 drive
    assert put(cs["T_Driver"], mon, "to_venue", "car", car["id"]) == 422
    assert put(cs["T_Driver"], mon, "to_venue", "drive", car["id"]) == 200
    assert put(cs["T_Boss"], mon, "to_venue", "drive", car["id"]) == 403
    # 車位 1 個
    assert put(cs["T_Day"], mon, "to_venue", "car", car["id"]) == 200
    assert put(cs["T_Boss"], mon, "to_venue", "car", car["id"]) == 409
    assert put(cs["T_Day"], mon, "to_home", "car", car["id"]) == 200
    # 小巴名額 2（每段）
    assert put(cs["T_Stay"], mon, "to_venue", "minibus") == 200
    assert put(cs["T_Boss"], mon, "to_venue", "minibus") == 200
    assert put(cs["T_Coach"], mon, "to_venue", "minibus") == 409
    assert put(cs["T_Stay"], mon, "to_lodging", "minibus") == 200
    assert put(cs["T_Coach"], mon, "to_home", "self") == 200

    # 小巴費：週一 3000 ÷ 2 人（T_Stay、T_Boss，T_Stay 搭兩段只算一次）
    v = cs["T_Stay"].get("/api/transport").json()
    assert v["costs"]["bus"]["total"] == 1500
    # 汽車費：T_Day 搭兩趟 × 100 給 T_Driver
    v = cs["T_Day"].get("/api/transport").json()
    assert v["costs"]["car_owe"] == [{"driver": "T_Driver", "total": 200, "rides": v["costs"]["car_owe"][0]["rides"]}]
    v = cs["T_Driver"].get("/api/transport").json()
    assert v["costs"]["receive_total"] == 200 and v["costs"]["car_receive"][0]["debtor"] == "T_Day"

    # 檢視者可管理；代墊人必須是檢視者
    assert admin.put("/api/transport/manage/settings", json={"origin_name": "暨大", "bus_enabled": True, "fare_long": 100, "bus_payer_id": made["T_Boss"]["id"]}).status_code == 422
    admin.post(f"/api/admin/members/{made['T_Boss']['id']}/positions", json={"officer": "", "lodging_manager": True, "transport_manager": True})
    assert cs["T_Boss"].put("/api/transport/manage/settings", json={"origin_name": "暨大", "bus_enabled": True, "fare_long": 100, "bus_payer_id": made["T_Boss"]["id"]}).status_code == 200
    ov = cs["T_Boss"].get("/api/transport/manage/overview").json()
    row = next(r for r in ov["bus_payments"]["rows"] if r["name"] == "T_Stay")
    assert row["total"] == 1500 and ov["bus_payments"]["payer"] == "T_Boss"
    t_debt = next(d for d in ov["car_debts"] if d["driver"] == "T_Driver")
    assert t_debt["total"] == 200
    assert cs["T_Boss"].post(f"/api/transport/manage/bus-payments/{made['T_Stay']['id']}", json={"paid": True}).status_code == 200
    assert cs["T_Stay"].get("/api/transport").json()["costs"]["bus"]["paid"] is True
    # 檢視者代改別人的選擇（不受鎖定影響）
    cs["T_Boss"].put("/api/transport/manage/settings", json={"origin_name": "暨大", "bus_enabled": True, "transport_locked": True, "bus_payer_id": made["T_Boss"]["id"]})
    assert put(cs["T_Coach"], mon, "to_venue", "self") == 409
    assert cs["T_Boss"].put("/api/transport/manage/choice", json={"member_id": made["T_Coach"]["id"], "date_id": mon,
                            "leg": "to_venue", "kind": "self"}).status_code == 200
    admin.put("/api/transport/manage/settings", json={"origin_name": "暨大", "bus_enabled": True, "transport_locked": False, "bus_payer_id": made["T_Boss"]["id"]})

    # 出席改變 → 不需要的段自動清除，車位釋出
    attend(cs["T_Day"], {wed: "self", thu: "day_trip"})
    assert put(cs["T_Boss"], mon, "to_venue", "car", car["id"]) == 200
    # 取消小巴的段 → 原本選小巴的人變回未選擇
    admin.put(f"/api/transport/manage/minibus/{mon}", json={"price": 3000, "capacity": 0, "legs": ["to_venue"]})
    v = cs["T_Stay"].get("/api/transport").json()
    leg = next(l for l in next(d for d in v["dates"] if d["id"] == mon)["legs"] if l["leg"] == "to_lodging")
    assert leg["choice"] is None

    # 教練 / 領隊身分
    assert admin.post(f"/api/admin/members/{made['T_Coach']['id']}/role", json={"role": "coach"}).status_code == 200
    assert admin.post(f"/api/admin/members/{made['T_Coach']['id']}/role", json={"role": "boss"}).status_code == 422
    assert "T_Coach" in cs["T_Stay"].get("/api/board").json()["staff"]

    # 刪除駕駛 → 車與乘客選擇一併刪除
    admin.delete(f"/api/admin/members/{made['T_Driver']['id']}")
    assert not any(c["driver"] == "T_Driver" for c in admin.get("/api/transport/manage/overview").json()["cars"])


def test_stay_only_bus_toggle_driver_schedule(admin):
    admin.post("/api/admin/dates", json={"start": "2027-06-07", "end": "2027-06-09"})  # 一～三
    ov = admin.get("/api/admin/overview").json()
    ids = {d["day"]: d["id"] for d in ov["dates"]}
    mon, tue, wed = ids["2027-06-07"], ids["2027-06-08"], ids["2027-06-09"]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk",
            json={"names": ["S_Rest", "S_Player", "S_Night"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}

    def put_att(c, rows):
        entries = []
        for d in c.get("/api/attendance").json()["dates"]:
            mode, plays = rows.get(d["id"], ("absent", True))
            entries.append({"date_id": d["id"], "mode": mode, "plays": plays})
        return c.put("/api/attendance", json={"entries": entries}).status_code

    # 只住宿不比賽只能搭配一起訂／自己訂
    assert put_att(cs["S_Rest"], {mon: ("day_trip", False)}) == 422
    # 週一晚上才來住、不比賽；週二比賽後回家
    assert put_att(cs["S_Rest"], {mon: ("group", False), tue: ("day_trip", True)}) == 200
    assert put_att(cs["S_Player"], {mon: ("group", True), tue: ("day_trip", True)}) == 200
    assert put_att(cs["S_Night"], {}) == 200  # 駕駛本人都沒去比賽

    v = cs["S_Rest"].get("/api/transport").json()
    day = lambda v, did: next(x for x in v["dates"] if x["id"] == did)
    assert [l["leg"] for l in day(v, mon)["legs"] if l["needed"]] == ["origin_to_lodging"]
    assert [l["leg"] for l in day(v, tue)["legs"] if l["needed"]] == ["lodging_to_venue", "to_home"]
    # 出賽球員人數不含只住宿的人
    assert day(v, mon)["players"] == 1
    b = cs["S_Player"].get("/api/board").json()
    lists = next(d for d in b["dates"] if d["id"] == mon)["lists"]
    assert "S_Rest" in lists["group"] and lists["not_playing"] == ["S_Rest"]

    # 小巴關閉時不能選，也不出現在選項
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "bus_enabled": False})
    admin.put(f"/api/transport/manage/minibus/{mon}", json={"price": 1000, "legs": ["origin_to_lodging", "to_venue"]})
    leg = next(l for l in day(cs["S_Rest"].get("/api/transport").json(), mon)["legs"] if l["leg"] == "origin_to_lodging")
    assert all(o["kind"] != "minibus" for o in leg["options"])
    assert cs["S_Rest"].put("/api/transport/choice", json={"date_id": mon, "leg": "origin_to_lodging", "kind": "minibus"}).status_code == 422
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "bus_enabled": True})
    assert cs["S_Rest"].put("/api/transport/choice", json={"date_id": mon, "leg": "origin_to_lodging", "kind": "minibus"}).status_code == 200
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "bus_enabled": False})
    leg = next(l for l in day(cs["S_Rest"].get("/api/transport").json(), mon)["legs"] if l["leg"] == "origin_to_lodging")
    assert leg["choice"] is None  # 關閉後原本的小巴選擇自動清除

    # 晚上才來載人的駕駛：本人沒去比賽，也能開放路段給別人搭，並看到自己的行程
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "bus_enabled": False, "fare_long": 80, "fare_short": 30})
    admin.post("/api/transport/manage/cars", json={"driver_id": made["S_Night"]["id"], "seats": 3})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "S_Night")
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 3, "fare": 80, "legs": [{"date_id": tue, "leg": "to_home"}]})
    assert cs["S_Player"].put("/api/transport/choice", json={"date_id": tue, "leg": "to_home", "kind": "car", "car_id": car["id"]}).status_code == 200
    v = cs["S_Night"].get("/api/transport").json()
    assert v["my_drives"] == [{"date_id": tue, "day": "2027-06-08", "leg": "to_home", "passengers": ["S_Player"],
                               "driving": True, "meet": None, "can_meet": False}]
    assert v["costs"]["receive_total"] == 80
    assert all(not l["needed"] for d in v["dates"] for l in d["legs"])


def test_lodging_to_origin_and_shuttle_driver(admin):
    admin.post("/api/admin/dates", json={"start": "2027-07-05", "end": "2027-07-06"})  # 一、二
    ov = admin.get("/api/admin/overview").json()
    ids = {d["day"]: d["id"] for d in ov["dates"]}
    mon, tue = ids["2027-07-05"], ids["2027-07-06"]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk",
            json={"names": ["L_Leave", "L_Arrive", "L_Shuttle"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}

    def put_att(c, rows):
        entries = [{"date_id": d["id"], "mode": rows.get(d["id"], ("absent", True))[0],
                    "plays": rows.get(d["id"], ("absent", True))[1]} for d in c.get("/api/attendance").json()["dates"]]
        assert c.put("/api/attendance", json={"entries": entries}).status_code == 200

    put_att(cs["L_Leave"], {mon: ("group", True)})          # 週一比賽後住，週二不比賽直接回學校
    put_att(cs["L_Arrive"], {mon: ("group", False), tue: ("day_trip", True)})  # 週一晚上才來住
    put_att(cs["L_Shuttle"], {})                             # 接送駕駛：本人都沒去比賽

    day = lambda v, did: next(x for x in v["dates"] if x["id"] == did)
    v = cs["L_Leave"].get("/api/transport").json()
    assert [l["leg"] for l in day(v, tue)["legs"] if l["needed"]] == ["lodging_to_origin"]
    assert day(v, tue)["attending"] is False and "L_Leave" in day(v, tue)["not_going"]
    assert v["labels"]["lodging_to_origin"]["en"] == "Lodging → Origin"

    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "fare_long": 50, "fare_short": 20})
    admin.post("/api/transport/manage/cars", json={"driver_id": made["L_Shuttle"]["id"], "seats": 2})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "L_Shuttle")
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 2, "fare": 50, "legs": [
        {"date_id": mon, "leg": "origin_to_lodging"}, {"date_id": tue, "leg": "lodging_to_origin"}]})
    put = lambda c, d, leg: c.put("/api/transport/choice", json={"date_id": d, "leg": leg, "kind": "car", "car_id": car["id"]}).status_code
    assert put(cs["L_Arrive"], mon, "origin_to_lodging") == 200
    assert put(cs["L_Leave"], tue, "lodging_to_origin") == 200
    v = cs["L_Shuttle"].get("/api/transport").json()
    assert [(t["leg"], t["passengers"]) for t in v["my_drives"]] == [
        ("origin_to_lodging", ["L_Arrive"]), ("lodging_to_origin", ["L_Leave"])]
    assert v["costs"]["receive_total"] == 100


def test_driver_edits_own_car(admin):
    admin.post("/api/admin/dates", json={"start": "2027-10-04", "end": "2027-10-04"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2027-10-04")
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["D_Driver", "D_Rider", "D_Other"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    for c in cs.values():
        entries = [{"date_id": d["id"], "mode": "day_trip" if d["id"] == did else "absent"} for d in c.get("/api/attendance").json()["dates"]]
        assert c.put("/api/attendance", json={"entries": entries}).status_code == 200

    # 不是駕駛不能改
    assert cs["D_Other"].put("/api/transport/my-car", json={"seats": 3, "legs": []}).status_code == 403
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "fare_long": 120, "fare_short": 40})
    admin.post("/api/transport/manage/cars", json={"driver_id": made["D_Driver"]["id"], "seats": 2})
    # 駕駛自己開放兩段、改成 3 人
    r = cs["D_Driver"].put("/api/transport/my-car", json={"seats": 3, "legs": [
        {"date_id": did, "leg": "to_venue"}, {"date_id": did, "leg": "to_home"}]})
    assert r.status_code == 200
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "D_Driver")
    assert car["seats"] == 3 and len(car["legs"]) == 2
    # 駕駛送出車資欄位會被忽略，也不能改統一車資（只有交通負責人能改）
    cs["D_Driver"].put("/api/transport/my-car", json={"seats": 3, "fare": 1, "legs": car["legs"]})
    assert cs["D_Driver"].put("/api/transport/manage/settings", json={"origin_name": "學校", "fare_long": 1}).status_code == 403
    assert admin.get("/api/transport/manage/overview").json()["settings"]["fare_long"] == 120

    # 有乘客的路段不能自己取消，也不能把人數降到少於乘客數
    assert cs["D_Rider"].put("/api/transport/choice", json={"date_id": did, "leg": "to_venue", "kind": "car", "car_id": car["id"]}).status_code == 200
    assert cs["D_Other"].put("/api/transport/choice", json={"date_id": did, "leg": "to_venue", "kind": "car", "car_id": car["id"]}).status_code == 200
    assert cs["D_Driver"].put("/api/transport/my-car", json={"seats": 3, "legs": [{"date_id": did, "leg": "to_home"}]}).status_code == 409
    assert cs["D_Driver"].put("/api/transport/my-car", json={"seats": 1, "legs": car["legs"]}).status_code == 409
    # 沒乘客的路段可以取消
    assert cs["D_Driver"].put("/api/transport/my-car", json={"seats": 2, "legs": [{"date_id": did, "leg": "to_venue"}]}).status_code == 200
    v = cs["D_Driver"].get("/api/transport").json()
    assert [(t["leg"], t["date_id"]) for t in v["my_drives"]] == [("to_venue", did)]
    # 鎖定後駕駛不能改
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "transport_locked": True})
    assert cs["D_Driver"].put("/api/transport/my-car", json={"seats": 3, "legs": [{"date_id": did, "leg": "to_venue"}]}).status_code == 409
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "transport_locked": False})
