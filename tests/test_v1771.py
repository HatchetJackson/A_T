"""版本 17.7.1：假人可以指定金額（取消的人交來的實際金額），差額由代墊人吸收。"""
from tests.test_flow import admin, login  # noqa: F401


def test_placeholder_fixed_amount(admin):
    admin.post("/api/admin/dates", json={"start": "2030-08-05", "end": "2030-08-06"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2030-08-05")
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": [
        "PF_Payer", "PF_A", "PF_B", "PF_Gone", "PF_Lodge"]}).json()["created"]}
    ids = {n: c["id"] for n, c in made.items()}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['PF_Lodge']}/positions", json={"officer": "", "lodging_manager": True})
    for n in ("PF_Payer", "PF_A", "PF_B", "PF_Gone"):
        entries = [{"date_id": d["id"], "mode": "group" if d["id"] == did else ("day_trip" if not d["lodging"] else "absent")}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        cs[n].put("/api/attendance", json={"entries": entries})
    admin.post("/api/admin/room-types", json={"name": "PF四人房", "capacity": 4, "price": 4000})
    tid = next(t["id"] for t in admin.get("/api/admin/overview").json()["room_types"] if t["name"] == "PF四人房")
    admin.post("/api/admin/rooms", json={"date_id": did, "room_type_id": tid, "count": 1})
    room = next(r for r in next(d for d in admin.get("/api/admin/overview").json()["dates"] if d["id"] == did)["rooms"]
                if r["type"] == "PF四人房")
    for n in ("PF_Payer", "PF_A", "PF_B", "PF_Gone"):
        admin.post(f"/api/admin/rooms/{room['id']}/assign", json={"member_id": ids[n]})
    s = admin.get("/api/admin/overview").json()["settings"]
    admin.put("/api/admin/settings", json={**s, "lodging_payer_id": ids["PF_Payer"]})

    # PF_Gone 取消不去（房間退不掉）
    entries = [{"date_id": d["id"], "mode": "absent" if d["id"] == did else ("day_trip" if not d["lodging"] else "absent")}
               for d in cs["PF_Gone"].get("/api/attendance").json()["dates"]]
    cs["PF_Gone"].put("/api/attendance", json={"entries": entries})
    lodge = cs["PF_Lodge"]
    # 指定金額一定要選誰付；金額要是正整數；一般成員不能操作
    assert lodge.post("/api/admin/placeholders", json={"room_id": room["id"], "amount": 1500}).status_code == 422
    assert lodge.post("/api/admin/placeholders", json={"room_id": room["id"], "payer_id": ids["PF_Gone"], "amount": 0}).status_code == 422
    assert cs["PF_A"].post("/api/admin/placeholders", json={"room_id": room["id"], "payer_id": ids["PF_Gone"]}).status_code == 403
    # 他交來 1500（和平均分攤的 1000 不同）
    r = lodge.post("/api/admin/placeholders", json={"room_id": room["id"], "label": "PF_Gone（取消）",
                                                     "payer_id": ids["PF_Gone"], "amount": 1500})
    assert r.status_code == 200, r.text
    pay = admin.get("/api/payments").json()
    rows = {x["name"]: x for x in pay["rows"]}
    assert rows["PF_Gone"]["total"] == 1500 and rows["PF_A"]["total"] == 1000  # 其他人分攤不變
    assert rows["PF_Gone"]["nights"][0]["fixed"] is True
    net_before = pay["payer"]["net"]
    # 收到他的錢：代墊人實付減少 1500
    admin.post(f"/api/payments/{ids['PF_Gone']}", json={"paid": True})
    assert admin.get("/api/payments").json()["payer"]["net"] == net_before - 1500

    # 修改：改成 1200（例如對帳後），已付的人會出現金額已變動；改成不指定金額 → 回到平均分攤
    ph = next(o for o in next(r for r in next(d for d in admin.get("/api/admin/overview").json()["dates"] if d["id"] == did)["rooms"]
                              if r["id"] == room["id"])["occupants"] if o.get("placeholder"))
    assert ph["amount"] == 1500 and ph["payer_id"] == ids["PF_Gone"]
    url = f"/api/admin/placeholders/{ph['placeholder_id']}"
    assert lodge.put(url, json={"label": "PF_Gone（取消）", "amount": 1200}).status_code == 422  # 沒有付款人
    assert lodge.put("/api/admin/placeholders/999999", json={"label": "x"}).status_code == 404
    assert cs["PF_A"].put(url, json={"label": "x", "payer_id": ids["PF_Gone"], "amount": 1}).status_code == 403
    assert lodge.put(url, json={"label": "PF_Gone（取消）", "payer_id": ids["PF_Gone"], "amount": 1200}).status_code == 200
    rows = {x["name"]: x for x in admin.get("/api/payments").json()["rows"]}
    assert rows["PF_Gone"]["total"] == 1200 and rows["PF_Gone"]["changed"] is True
    assert lodge.put(url, json={"label": "PF_Gone（取消）", "payer_id": ids["PF_Gone"], "amount": None}).status_code == 200
    assert {x["name"]: x for x in admin.get("/api/payments").json()["rows"]}["PF_Gone"]["total"] == 1000
    # 改由別人付：原付款人的費用移走
    assert lodge.put(url, json={"label": "PF_Gone（取消）", "payer_id": ids["PF_B"], "amount": 800}).status_code == 200
    rows = {x["name"]: x for x in admin.get("/api/payments").json()["rows"]}
    assert rows["PF_Gone"]["total"] == 0 and rows["PF_B"]["total"] == 1800
    # 變更紀錄有記下
    hist = admin.get("/api/history").json()
    text = str(hist)
    assert "指定 1500 元" in text and "修改假人" in text
