"""版本 15：開車申請、地圖連結、訊息身分與分類、群發給駕駛／所有人、住宿代墊人、假人。"""
from tests.test_flow import admin, client, login  # noqa: F401


def _members(admin, names):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": names}).json()["created"]}
    return made, {n: login(c["id"], c["code"]) for n, c in made.items()}


def test_driver_application(admin):
    made, cs = _members(admin, ["A_Player", "A_Trans"])
    admin.post(f"/api/admin/members/{made['A_Trans']['id']}/positions",
               json={"officer": "", "lodging_manager": False, "transport_manager": True})
    assert cs["A_Player"].post("/api/transport/driver-apply", json={"seats": 0}).status_code == 422
    assert cs["A_Player"].post("/api/transport/driver-apply", json={"seats": 3, "note": "白色休旅車"}).status_code == 200
    assert cs["A_Player"].post("/api/transport/driver-apply", json={"seats": 3}).status_code == 409  # 審核中
    assert cs["A_Player"].get("/api/transport").json()["application"]["status"] == "pending"
    msgs = cs["A_Trans"].get("/api/messages").json()["messages"]
    assert any("【開車申請】A_Player" in m["body"] and m["as_role"] == "交通負責人" and m["category"] == "transport" for m in msgs)
    # 一般成員不能核准
    apps = cs["A_Trans"].get("/api/transport/manage/overview").json()["applications"]
    app_id = next(a["id"] for a in apps if a["name"] == "A_Player")
    assert cs["A_Player"].post(f"/api/transport/manage/applications/{app_id}/approve").status_code == 403
    # 先不核准，再重新申請，然後核准
    assert cs["A_Trans"].post(f"/api/transport/manage/applications/{app_id}/reject").status_code == 200
    assert cs["A_Player"].get("/api/transport").json()["application"]["status"] == "rejected"
    assert cs["A_Player"].post("/api/transport/driver-apply", json={"seats": 4}).status_code == 200
    app_id = next(a["id"] for a in cs["A_Trans"].get("/api/transport/manage/overview").json()["applications"]
                  if a["name"] == "A_Player")
    assert cs["A_Trans"].post(f"/api/transport/manage/applications/{app_id}/approve").status_code == 200
    v = cs["A_Player"].get("/api/transport").json()
    assert v["my_car"]["seats"] == 4 and v["application"] is None
    assert any("已核准" in m["body"] and m["as_role"] == "申請人" for m in cs["A_Player"].get("/api/messages").json()["messages"])
    assert cs["A_Player"].post("/api/transport/driver-apply", json={"seats": 3}).status_code == 409  # 已經是駕駛


def test_map_links(admin):
    s = admin.get("/api/admin/overview").json()["settings"]
    for bad in ("javascript:alert(1)", "http://maps.google.com/x", "https://evil.com/maps", "https://www.google.com/search?q=x",
                "https://maps.google.com.evil.com/", "https://user@maps.app.goo.gl/x"):
        assert admin.put("/api/admin/settings", json={**s, "hotel_map_url": bad}).status_code == 422, bad
    ok = "https://maps.app.goo.gl/AbCdEf123"
    assert admin.put("/api/admin/settings", json={**s, "hotel_map_url": ok}).status_code == 200
    assert admin.get("/api/admin/overview").json()["settings"]["hotel_map_url"] == ok
    admin.put("/api/admin/settings", json=s)


def test_message_roles_and_group_broadcasts(admin):
    made, cs = _members(admin, ["B_Pres", "B_Trans", "B_Driver", "B_Player"])
    ids = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['B_Pres']}/positions", json={"officer": "vice_president"})
    admin.post(f"/api/admin/members/{ids['B_Trans']}/positions",
               json={"officer": "", "lodging_manager": False, "transport_manager": True})
    admin.post("/api/transport/manage/cars", json={"driver_id": ids["B_Driver"], "seats": 3})
    # 給所有駕駛：交通負責人可以；駕駛收到、球員看不到
    assert cs["B_Player"].post("/api/messages", json={"audience": "drivers", "body": "x"}).status_code == 403
    assert cs["B_Trans"].post("/api/messages", json={"audience": "drivers", "body": "駕駛請加油"}).status_code == 200
    assert cs["B_Trans"].post("/api/messages", json={"audience": "all", "body": "x"}).status_code == 403
    d = next(m for m in cs["B_Driver"].get("/api/messages").json()["messages"] if m["body"] == "駕駛請加油")
    assert d["sender_role"] == "交通負責人" and d["as_role"] == "駕駛" and d["category"] == "drivers" and d["to"] == "所有駕駛"
    assert not any(m["body"] == "駕駛請加油" for m in cs["B_Player"].get("/api/messages").json()["messages"])
    # 給所有人：副社長可以；球員以球員身分收到
    assert cs["B_Pres"].post("/api/messages", json={"audience": "all", "body": "明天見"}).status_code == 200
    p = next(m for m in cs["B_Player"].get("/api/messages").json()["messages"] if m["body"] == "明天見")
    assert p["sender_role"] == "副社長" and p["as_role"] == "球員" and p["category"] == "announce"
    rights = cs["B_Pres"].get("/api/messages").json()["rights"]
    assert rights == {"all": True, "drivers": True, "one": True}


def test_lodging_payer_and_placeholder(admin):
    admin.post("/api/admin/dates", json={"start": "2030-03-04", "end": "2030-03-05"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2030-03-04")
    made, cs = _members(admin, ["C_Payer", "C_A", "C_B", "C_Gone"])
    ids = {n: c["id"] for n, c in made.items()}
    for n in made:
        entries = [{"date_id": d["id"], "mode": "group" if d["id"] == did else ("day_trip" if not d["lodging"] else "absent")}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200
    admin.post("/api/admin/room-types", json={"name": "C四人房", "capacity": 4, "price": 4000})
    tid = next(t["id"] for t in admin.get("/api/admin/overview").json()["room_types"] if t["name"] == "C四人房")
    admin.post("/api/admin/rooms", json={"date_id": did, "room_type_id": tid, "count": 1})
    room = next(r for r in next(d for d in admin.get("/api/admin/overview").json()["dates"] if d["id"] == did)["rooms"]
                if r["type"] == "C四人房")
    for n in ("C_Payer", "C_A", "C_B", "C_Gone"):
        assert admin.post(f"/api/admin/rooms/{room['id']}/assign", json={"member_id": ids[n]}).status_code == 200
    s = admin.get("/api/admin/overview").json()["settings"]
    assert admin.put("/api/admin/settings", json={**s, "lodging_payer_id": ids["C_Payer"]}).status_code == 200
    pay = admin.get("/api/payments").json()
    row = {r["name"]: r for r in pay["rows"]}
    assert row["C_A"]["total"] == 1000 and row["C_Payer"]["is_payer"]
    assert admin.post(f"/api/payments/{ids['C_Payer']}", json={"paid": True}).status_code == 422
    for n in ("C_A", "C_Gone"):
        admin.post(f"/api/payments/{ids[n]}", json={"paid": True})

    # C_Gone 臨時不去（已付錢）→ 被移出房間；放一個假人，費用仍算在他身上，其他人分攤不變
    entries = [{"date_id": d["id"], "mode": "absent" if d["id"] == did else ("day_trip" if not d["lodging"] else "absent")}
               for d in cs["C_Gone"].get("/api/attendance").json()["dates"]]
    assert cs["C_Gone"].put("/api/attendance", json={"entries": entries}).status_code == 200
    assert {r["name"]: r for r in admin.get("/api/payments").json()["rows"]}["C_A"]["total"] == 1333
    assert cs["C_A"].post("/api/admin/placeholders", json={"room_id": room["id"]}).status_code == 403
    assert admin.post("/api/admin/placeholders", json={"room_id": room["id"], "label": "假人（C_Gone）",
                                                       "payer_id": ids["C_Gone"]}).status_code == 200
    rows = {r["name"]: r for r in admin.get("/api/payments").json()["rows"]}
    assert rows["C_A"]["total"] == 1000 and rows["C_Gone"]["total"] == 1000 and not rows["C_Gone"]["changed"]
    occ = next(d for d in admin.get("/api/admin/overview").json()["dates"] if d["id"] == did)
    occ = next(r for r in occ["rooms"] if r["id"] == room["id"])["occupants"]
    assert any(o.get("placeholder") and o["payer"] == "C_Gone" for o in occ)
    # 房間滿了不能再加入
    assert admin.post("/api/admin/placeholders", json={"room_id": room["id"]}).status_code == 409
    # 代墊人實付 = 住宿費總額 − 已收
    pay = admin.get("/api/payments").json()
    assert pay["payer"]["net"] == pay["hotel_total"] - pay["payer"]["received"]
    assert pay["payer"]["received"] >= 2000  # 資料庫裡也有其他測試的付款
    ph = next(o for o in occ if o.get("placeholder"))
    assert admin.delete(f"/api/admin/placeholders/{ph['placeholder_id']}").status_code == 200
    admin.put("/api/admin/settings", json=s)
