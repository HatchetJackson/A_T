"""版本 14：管理員／成員模式分離、駕駛預設自己開車、集合資訊與通知、駕駛改變通知、比賽資訊、單則已讀。"""
from tests.test_flow import admin, client, login  # noqa: F401


def test_mode_separation(admin):
    made = admin.post("/api/admin/members/bulk", json={"names": ["WV_Both"]}).json()["created"][0]
    c = client()
    assert c.get("/__test_admin_login").status_code == 200
    s = c.get("/api/session").json()
    assert s["mode"] == "admin" and s["is_admin"] and s["member"] is None
    # 同一個瀏覽器再用成員登入：進入成員模式，管理功能與管理員收件匣都關閉
    assert c.post("/api/login", json={"member_id": made["id"], "code": made["code"]}).status_code == 200
    s = c.get("/api/session").json()
    assert s["mode"] == "member" and not s["is_admin"] and s["can_admin"] and s["member"]["name"] == "WV_Both"
    assert c.get("/api/admin/overview").status_code == 403
    # 自己切回管理員模式：成員頁的 API 不再當成員
    assert c.post("/api/mode", json={"mode": "admin"}).status_code == 200
    assert c.get("/api/admin/overview").status_code == 200
    assert c.get("/api/attendance").status_code == 403
    # 管理員模式用管理員自己的未讀（和另一個管理員視窗一樣），不是成員的
    assert c.get("/api/messages/unread").json()["count"] == admin.get("/api/messages/unread").json()["count"]
    # 沒有管理員登入的人不能切到管理員模式
    p = login(made["id"], made["code"])
    assert p.post("/api/mode", json={"mode": "admin"}).status_code == 403
    assert p.post("/api/mode", json={"mode": "boss"}).status_code == 422


def test_driver_default_meet_and_notifications(admin):
    admin.post("/api/admin/dates", json={"start": "2029-04-02", "end": "2029-04-03"})  # 一、二
    ids = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    mon, tue = ids["2029-04-02"], ids["2029-04-03"]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": [
        "WD_Driver", "WD_Rider", "WD_Trans"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    mid = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{mid['WD_Trans']}/positions",
               json={"officer": "", "lodging_manager": False, "transport_manager": True})
    for n in ("WD_Driver", "WD_Rider"):
        entries = [{"date_id": d["id"], "mode": "day_trip" if d["id"] in (mon, tue) else "absent"}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200

    # 交通負責人設定路段 → 駕駛的選擇自動變成「自己開車」
    admin.post("/api/transport/manage/cars", json={"driver_id": mid["WD_Driver"], "seats": 3})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "WD_Driver")
    legs = [{"date_id": mon, "leg": "to_venue"}, {"date_id": mon, "leg": "to_home"}]
    assert cs["WD_Trans"].put(f"/api/transport/manage/cars/{car['id']}",
                             json={"seats": 3, "legs": legs}).status_code == 200
    v = cs["WD_Driver"].get("/api/transport").json()
    day = next(d for d in v["dates"] if d["id"] == mon)
    assert {l["leg"]: (l["choice"] or {}).get("kind") for l in day["legs"] if l["needed"]} == \
        {"to_venue": "drive", "to_home": "drive"}

    # 乘客上車；駕駛設定集合時間地點並一鍵通知
    assert cs["WD_Rider"].put("/api/transport/choice", json={"date_id": mon, "leg": "to_venue", "kind": "car",
                                                            "car_id": car["id"]}).status_code == 200
    assert cs["WD_Driver"].put("/api/transport/my-car/meet", json={"date_id": mon, "leg": "to_home",
                                                                 "time": "07:00", "place": "校門"}).status_code == 422
    assert cs["WD_Driver"].put("/api/transport/my-car/meet", json={"date_id": mon, "leg": "to_venue",
                                                                 "time": "7:00", "place": "校門"}).status_code == 422
    assert cs["WD_Rider"].put("/api/transport/my-car/meet", json={"date_id": mon, "leg": "to_venue",
                                                                "time": "07:00", "place": "校門"}).status_code == 403
    assert cs["WD_Driver"].put("/api/transport/my-car/meet", json={"date_id": mon, "leg": "to_venue",
                                                                 "time": "07:00", "place": "<b>校門</b>"}).status_code == 200
    r = cs["WD_Driver"].post("/api/transport/my-car/meet/notify", json={"date_id": mon, "leg": "to_venue"})
    assert r.status_code == 200 and r.json()["sent"] == 1
    msgs = cs["WD_Rider"].get("/api/messages").json()["messages"]
    assert any(m["body"].startswith("【集合】") and "07:00" in m["body"] and m["sender_role"] == "駕駛"
               and m["sender_name"] == "WD_Driver" and m["as_role"] == "乘客" and m["category"] == "meet" for m in msgs)
    rv = cs["WD_Rider"].get("/api/transport").json()
    leg = next(l for l in next(d for d in rv["dates"] if d["id"] == mon)["legs"] if l["leg"] == "to_venue")
    assert leg["choice"]["meet"] == {"time": "07:00", "place": "<b>校門</b>", "map_url": "", "campus": ""} and leg["choice"]["driver"] == "WD_Driver"

    # 安排看板與交通費分開
    ov = cs["WD_Trans"].get("/api/transport/manage/overview").json()
    bd = next(d for d in ov["board"] if d["id"] == mon)
    cv = next(l for l in bd["legs"] if l["leg"] == "to_venue")["cars"][0]
    assert cv["driver"] == "WD_Driver" and cv["passengers"] == ["WD_Rider"] and cv["driving"]
    assert cs["WD_Trans"].get("/api/transport/fees").json()["can_edit"] is True

    # 安排完畢後：駕駛改成不開車 → 通知交通負責人與乘客
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "transport_locked": True})
    r = admin.put("/api/transport/manage/choice", json={"member_id": mid["WD_Driver"], "date_id": mon,
                                                        "leg": "to_venue", "kind": "self"})
    assert r.status_code == 200, r.text
    assert any("【駕駛變更】" in m["body"] for m in cs["WD_Trans"].get("/api/messages").json()["messages"])
    assert any("駕駛已改為不開車" in m["body"] for m in cs["WD_Rider"].get("/api/messages").json()["messages"])
    # 路段變更也通知交通負責人；取消的段集合資訊一併刪除
    assert admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 3, "legs": [
        {"date_id": mon, "leg": "to_home"}, {"date_id": tue, "leg": "to_venue"}]}).status_code == 200
    assert any("【車輛路段變更】" in m["body"] for m in cs["WD_Trans"].get("/api/messages").json()["messages"])
    my = cs["WD_Driver"].get("/api/transport").json()["my_drives"]
    assert all(d["meet"] is None for d in my)
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "transport_locked": False})


def test_match_info_and_single_read(admin):
    admin.post("/api/admin/dates", json={"start": "2029-05-07", "end": "2029-05-07"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2029-05-07")
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["WN_Player", "WN_Pres"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    admin.post(f"/api/admin/members/{made['WN_Pres']['id']}/positions", json={"officer": "president"})
    body = {"matches": [{"opponent": "台大", "jersey": "白", "kickoff": "10:00", "assemble": "09:00"}]}
    assert cs["WN_Player"].put(f"/api/notices/matches/{did}", json=body).status_code == 403
    assert cs["WN_Pres"].put(f"/api/notices/matches/{did}", json={"matches": [{"kickoff": "25:00"}]}).status_code == 422
    assert cs["WN_Pres"].put(f"/api/notices/matches/{did}", json=body).status_code == 200
    day = next(d for d in cs["WN_Player"].get("/api/notices").json()["days"] if d["id"] == did)
    assert day["matches"][0]["opponent"] == "台大" and day["matches"][0]["assemble"] == "09:00"

    # 單則標為已讀
    admin.post("/api/messages", json={"recipient_id": made["WN_Player"]["id"], "body": "單則測試"})
    msgs = cs["WN_Player"].get("/api/messages").json()["messages"]
    m = next(x for x in msgs if x["body"] == "單則測試")
    assert m["unread"]
    before = cs["WN_Player"].get("/api/messages/unread").json()["count"]
    assert cs["WN_Player"].post(f"/api/messages/{m['id']}/read").status_code == 200
    assert cs["WN_Player"].get("/api/messages/unread").json()["count"] == before - 1
    other = login(made["WN_Pres"]["id"], made["WN_Pres"]["code"])
    assert other.post(f"/api/messages/{m['id']}/read").status_code == 404  # 別人的私訊


def test_lodging_notice_groups(admin):
    """開放選房後：一起訂（含只住宿不比賽）與其他選項兩組之間移動、或第一次填寫，都通知住宿負責人。"""
    admin.post("/api/admin/dates", json={"start": "2029-06-04", "end": "2029-06-05"})
    mon = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2029-06-04")
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["G_Lodge", "G_New", "G_Old"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    admin.post(f"/api/admin/members/{made['G_Lodge']['id']}/positions", json={"officer": "", "lodging_manager": True})

    def put(name, mon_mode, plays=True):
        entries = [{"date_id": d["id"], "mode": mon_mode if d["id"] == mon else ("day_trip" if not d["lodging"] else "absent"),
                    "plays": plays if d["id"] == mon else True}
                   for d in cs[name].get("/api/attendance").json()["dates"]]
        assert cs[name].put("/api/attendance", json={"entries": entries}).status_code == 200

    def notes(name):
        return [m["body"] for m in cs["G_Lodge"].get("/api/messages").json()["messages"] if name in m["body"]]

    settings = admin.get("/api/admin/overview").json()["settings"]
    phase = lambda p: admin.put("/api/admin/settings", json={**settings, "phase": p})
    phase("planning")
    put("G_Old", "self")  # 規劃中：不通知
    phase("open")
    assert notes("G_Old") == []
    put("G_Old", "day_trip")  # 自己訂 → 當日返回：同一組，不通知
    assert notes("G_Old") == []
    put("G_Old", "group", plays=False)  # 當日返回 → 一起訂（只住宿）：跨組，通知
    assert len(notes("G_Old")) == 1
    put("G_Old", "group")  # 一起訂（只住宿）→ 一起訂：同一組，不通知
    assert len(notes("G_Old")) == 1
    put("G_Old", "absent")  # 一起訂 → 沒有去：跨組，通知
    assert len(notes("G_Old")) == 2
    put("G_New", "self")  # 第一次填寫：通知
    assert any("【新填寫】G_New" in b for b in notes("G_New"))
    phase(settings["phase"])
