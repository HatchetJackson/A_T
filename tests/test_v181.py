"""版本 18.1：賽程變動（新增／刪除比賽日）的住宿、交通、費用、通知與變更紀錄；交通其他費用。"""
from app.db import AppSettings, ChangeLog, Message, SessionLocal
from tests.test_flow import admin, login  # noqa: F401

DAYS = ("2031-03-03", "2031-03-04", "2031-03-05")  # 一～三：一、二晚住宿


def _setup(admin, prefix):
    admin.post("/api/admin/dates", json={"start": DAYS[0], "end": DAYS[-1]})
    ids = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    did = [ids[d] for d in DAYS]
    names = [f"{prefix}_{n}" for n in ("A", "B", "Drv", "Trans", "Lodge")]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": names}).json()["created"]}
    mid = {n: c["id"] for n, c in made.items()}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    admin.post(f"/api/admin/members/{mid[prefix + '_Trans']}/positions", json={"officer": "", "transport_manager": True})
    admin.post(f"/api/admin/members/{mid[prefix + '_Lodge']}/positions", json={"officer": "", "lodging_manager": True})
    for n in names:
        entries = [{"date_id": d["id"], "mode": ("group" if d["lodging"] else "day_trip") if d["id"] in did else "absent"}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200
    admin.post("/api/admin/room-types", json={"name": f"{prefix}五人房", "capacity": 5, "price": 5000})
    tid = next(t["id"] for t in admin.get("/api/admin/overview").json()["room_types"] if t["name"] == f"{prefix}五人房")
    for d in did[:2]:
        admin.post("/api/admin/rooms", json={"date_id": d, "room_type_id": tid, "count": 1})
        room = next(r for r in next(x for x in admin.get("/api/admin/overview").json()["dates"] if x["id"] == d)["rooms"]
                    if r["type"] == f"{prefix}五人房")
        for n in names:
            admin.post(f"/api/admin/rooms/{room['id']}/assign", json={"member_id": mid[n]})
    return did, mid, cs


def _cleanup(admin, did):
    for d in did:
        admin.delete(f"/api/admin/dates/{d}")


def _counts():
    with SessionLocal() as db:
        return (db.query(Message).count(), db.query(ChangeLog).count())


def test_add_date_reopens(admin):
    did, mid, cs = _setup(admin, "AD")
    try:
        s = admin.get("/api/admin/overview").json()["settings"]
        admin.put("/api/admin/settings", json={**s, "phase": "locked"})
        ts = admin.get("/api/transport/manage/overview").json()["settings"]
        admin.put("/api/transport/manage/settings", json={**ts, "transport_locked": True})
        r = admin.post("/api/admin/dates", json={"start": "2031-03-06", "end": "2031-03-06"}).json()
        assert r == {"added": 1, "reopened_lodging": True, "reopened_transport": True}
        assert admin.get("/api/admin/overview").json()["settings"]["phase"] == "open"
        assert admin.get("/api/transport/manage/overview").json()["settings"]["transport_locked"] is False
        msgs = cs["AD_A"].get("/api/messages").json()["messages"]
        assert any("【賽程變更】新增比賽日 3/6" in m["body"] and "住宿已重新開放選房" in m["body"] for m in msgs)
        # 新的一天要重新填出席（而且可以填）
        att = cs["AD_A"].get("/api/attendance").json()
        assert att["submitted"] is False and att["phase"] == "open"
        new_id = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2031-03-06")
        did.append(new_id)
        admin.put("/api/admin/settings", json={**s, "phase": s["phase"]})
    finally:
        _cleanup(admin, did)


def test_delete_preview_and_keep_lodging(admin):
    did, mid, cs = _setup(admin, "DK")
    try:
        before_rows = {r["name"]: r for r in admin.get("/api/payments").json()["rows"]}
        assert before_rows["DK_A"]["total"] == 2000  # 兩晚 × 5000/5
        admin.post(f"/api/payments/{mid['DK_A']}", json={"paid": True})
        hotel_before = admin.get("/api/admin/overview").json()
        # 預覽：不改資料、不發通知
        c0 = _counts()
        r = admin.get(f"/api/admin/dates/{did[2]}/impact").json()
        assert _counts() == c0
        assert r["nights"] == [DAYS[1]] and r["rooms"] == 1 and r["assignments"] == 5
        dues = {x["name"]: x for x in r["dues"]}
        assert dues["DK_A"]["before"] == 2000 and dues["DK_A"]["after"] == 1000 and dues["DK_A"]["paid"]
        r2 = admin.get(f"/api/admin/dates/{did[2]}/impact?keep_lodging=true").json()
        assert r2["kept_total"] == 5000 and not any(x["name"].startswith("DK_") for x in r2["dues"])
        # 權限：非管理員不能預覽、不能刪除
        assert cs["DK_Lodge"].get(f"/api/admin/dates/{did[2]}/impact").status_code == 403
        assert cs["DK_Lodge"].post(f"/api/admin/dates/{did[2]}/delete", json={}).status_code == 403
        # 刪除（保留住宿費）：大家應付不變，住宿費總額不變，已付的人不會變成「金額已變動」
        res = admin.post(f"/api/admin/dates/{did[2]}/delete", json={"keep_lodging": True}).json()
        assert res["kept_total"] == 5000
        pay = admin.get("/api/payments").json()
        rows = {r["name"]: r for r in pay["rows"]}
        assert rows["DK_A"]["total"] == 2000 and rows["DK_A"]["changed"] is False
        assert any(n.get("kept") for n in rows["DK_A"]["nights"])
        kept = next(k for k in pay["kept"] if k["day"] == DAYS[1])
        assert kept["hotel_amount"] == 5000 and len(kept["charges"]) == 5
        # 變更紀錄與公告
        hist = str(admin.get("/api/history").json())
        assert "刪除比賽日 3/5" in hist and "已取消（費用保留）" in hist
        assert any("【賽程變更】3/5 的比賽已取消" in m["body"] for m in cs["DK_B"].get("/api/messages").json()["messages"])
        # 旅館部分退費：調整金額；住宿負責人可以，一般成員不行
        ch = next(c for c in kept["charges"] if c["name"] == "DK_A")
        assert cs["DK_A"].put(f"/api/payments/kept-charges/{ch['id']}", json={"amount": 1}).status_code == 403
        assert cs["DK_Lodge"].put(f"/api/payments/kept-charges/{ch['id']}", json={"amount": 600}).status_code == 200
        assert cs["DK_Lodge"].put(f"/api/payments/kept/{kept['id']}", json={"amount": 3000}).status_code == 200
        rows = {r["name"]: r for r in admin.get("/api/payments").json()["rows"]}
        assert rows["DK_A"]["total"] == 1600 and rows["DK_A"]["changed"] is True
        assert any("改為 600 元" in m["body"] for m in cs["DK_A"].get("/api/messages").json()["messages"])
        # 全額退費：整筆取消
        assert cs["DK_Lodge"].delete(f"/api/payments/kept/{kept['id']}").status_code == 200
        rows = {r["name"]: r for r in admin.get("/api/payments").json()["rows"]}
        assert rows["DK_A"]["total"] == 1000
        assert hotel_before  # 只是確認前面有讀到
    finally:
        _cleanup(admin, did[:2])


def test_delete_transport_and_bus_fee(admin):
    did, mid, cs = _setup(admin, "DB")
    try:
        trans = cs["DB_Trans"]
        ts = admin.get("/api/transport/manage/overview").json()["settings"]
        admin.put("/api/transport/manage/settings", json={**ts, "bus_enabled": True, "bus_payer_id": mid["DB_Trans"]})
        # 車：第二天比完回住宿處的那段（刪掉第三天後就沒人需要）
        admin.post("/api/transport/manage/cars", json={"driver_id": mid["DB_Drv"], "seats": 4})
        car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "DB_Drv")
        legs = [{"date_id": did[1], "leg": "to_lodging"}, {"date_id": did[1], "leg": "lodging_to_venue"}]
        assert trans.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 4, "legs": legs}).status_code == 200
        assert cs["DB_A"].put("/api/transport/choice", json={**legs[0], "kind": "car", "car_id": car["id"]}).status_code == 200
        # 第三天的小巴：A、B 登記
        trans.put(f"/api/transport/manage/minibus/{did[2]}", json={"price": 6000, "capacity": 0, "legs": ["lodging_to_venue", "to_home"]})
        for n in ("DB_A", "DB_B"):
            assert cs[n].put("/api/transport/choice", json={"date_id": did[2], "leg": "to_home", "kind": "minibus"}).status_code == 200
        admin.put("/api/transport/manage/settings", json={**ts, "bus_enabled": True, "bus_payer_id": mid["DB_Trans"],
                                                          "transport_locked": True})
        imp = admin.get(f"/api/admin/dates/{did[2]}/impact").json()
        assert imp["bus"]["price"] == 6000 and sorted(imp["bus"]["riders"]) == ["DB_A", "DB_B"]
        assert any(x["driver"] == "DB_Drv" for x in imp["car_legs_removed"])
        assert any(x["name"] == "DB_A" and x["day"] == DAYS[1] for x in imp["new_undecided"])
        # 取消費超過上限 → 422；沒有東西被刪
        assert admin.post(f"/api/admin/dates/{did[2]}/delete", json={"bus_fee": -1}).status_code == 422
        res = admin.post(f"/api/admin/dates/{did[2]}/delete", json={"bus_fee": 1000}).json()
        assert res["transport_unlocked"] is True and res["bus"]["fee"] == 1000
        # 車上不再需要的路段被移除、駕駛收到通知
        car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "DB_Drv")
        assert {"date_id": did[1], "leg": "to_lodging"} not in car["legs"]
        assert any("已從你的車移除" in m["body"] for m in cs["DB_Drv"].get("/api/messages").json()["messages"])
        # 需要新路段（第二天比完回家）的人收到通知
        assert any("比賽日變更" in m["body"] and "請到交通頁選擇" in m["body"] for m in cs["DB_B"].get("/api/messages").json()["messages"])
        # 小巴取消費：A、B 各 500，付給小巴費代墊人
        fees = trans.get("/api/transport/fees").json()
        ex = next(e for e in fees["extras"] if e["title"] == "3/5 小巴取消費")
        assert ex["paid_by"] == "DB_Trans" and sorted((s["name"], s["amount"]) for s in ex["shares"]) == [("DB_A", 500), ("DB_B", 500)]
        mine = cs["DB_A"].get("/api/transport").json()["costs"]["extras"]
        assert mine["owe"][0]["amount"] == 500 and mine["owe"][0]["pay_to"] == "DB_Trans"
        assert trans.get("/api/transport").json()["costs"]["extras"]["receive"][0]["due"] == 1000
    finally:
        _cleanup(admin, did[:2])


def test_bus_fee_without_riders_rolls_back(admin):
    did, mid, cs = _setup(admin, "DN")
    try:
        cs["DN_Trans"].put(f"/api/transport/manage/minibus/{did[2]}", json={"price": 3000, "capacity": 0, "legs": ["to_home"]})
        r = admin.post(f"/api/admin/dates/{did[2]}/delete", json={"bus_fee": 500})
        assert r.status_code == 422 and "沒有人登記搭小巴" in r.json()["detail"]
        assert any(d["id"] == did[2] for d in admin.get("/api/admin/overview").json()["dates"])  # 什麼都沒刪
    finally:
        _cleanup(admin, did)


def test_transport_extras(admin):
    did, mid, cs = _setup(admin, "EX")
    try:
        trans = cs["EX_Trans"]
        base = {"title": "比賽場地停車費", "amount": 300, "day": DAYS[0]}
        # 驗證
        assert trans.post("/api/transport/fees/extras", json={**base, "club": False, "member_ids": []}).status_code == 422
        assert trans.post("/api/transport/fees/extras", json={**base, "club": True}).status_code == 422  # 社費要指定先墊錢的人
        assert trans.post("/api/transport/fees/extras", json={**base, "club": True, "paid_by_id": mid["EX_Drv"],
                                                             "member_ids": [mid["EX_A"]]}).status_code == 422
        assert trans.post("/api/transport/fees/extras", json={**base, "title": " ", "club": True, "paid_by_id": mid["EX_Drv"]}).status_code == 422
        assert trans.post("/api/transport/fees/extras", json={**base, "member_ids": [999999]}).status_code == 404
        # 權限：一般成員不能新增
        assert cs["EX_A"].post("/api/transport/fees/extras", json={**base, "club": True, "paid_by_id": mid["EX_Drv"]}).status_code == 403
        # 社費負擔：駕駛幫忙載人的停車費
        r = trans.post("/api/transport/fees/extras", json={**base, "club": True, "paid_by_id": mid["EX_Drv"]})
        assert r.status_code == 200
        club_id = r.json()["id"]
        assert any("由社費負擔" in m["body"] for m in cs["EX_Drv"].get("/api/messages").json()["messages"])
        assert trans.post(f"/api/transport/fees/extras/{club_id}/club-settled", json={"paid": True}).status_code == 200
        # 分攤：A、B 平均分攤過路費，付給駕駛
        r = trans.post("/api/transport/fees/extras", json={"title": "過路費", "amount": 101, "paid_by_id": mid["EX_Drv"],
                                                           "member_ids": [mid["EX_A"], mid["EX_B"]]})
        split_id = r.json()["id"]
        assert any("過路費" in m["body"] and "51 元" in m["body"] for m in cs["EX_A"].get("/api/messages").json()["messages"])
        assert trans.post(f"/api/transport/fees/extras/{split_id}/shares/{mid['EX_A']}", json={"paid": True}).status_code == 200
        assert trans.post(f"/api/transport/fees/extras/{split_id}/shares/{mid['EX_Lodge']}", json={"paid": True}).status_code == 404
        fees = trans.get("/api/transport/fees").json()
        club = next(e for e in fees["extras"] if e["id"] == club_id)
        split = next(e for e in fees["extras"] if e["id"] == split_id)
        assert club["club"] and club["club_settled"] and club["shares"] == []
        assert split["collected"] == 51 and fees["members"]
        drv = cs["EX_Drv"].get("/api/transport").json()["costs"]["extras"]["receive"]
        assert {e["title"] for e in drv} == {"比賽場地停車費", "過路費"}
        # 刪除：分攤的人收到取消通知
        assert cs["EX_A"].delete(f"/api/transport/fees/extras/{split_id}").status_code == 403
        assert trans.delete(f"/api/transport/fees/extras/{split_id}").status_code == 200
        assert any("「過路費」這筆費用已取消" in m["body"] for m in cs["EX_B"].get("/api/messages").json()["messages"])
        trans.delete(f"/api/transport/fees/extras/{club_id}")
    finally:
        _cleanup(admin, did)


def test_locked_lodging_does_not_trap_attendance(admin):
    """前端修正的後端前提：鎖定時 GET /api/attendance 回報 phase=locked（前端據此不強制填寫）。"""
    with SessionLocal() as db:
        st = db.get(AppSettings, 1)
        old = st.phase
        st.phase = "locked"
        db.commit()
    try:
        made = admin.post("/api/admin/members/bulk", json={"names": ["LK_X"]}).json()["created"][0]
        att = login(made["id"], made["code"]).get("/api/attendance").json()
        assert att["phase"] == "locked" and att["submitted"] is False
    finally:
        with SessionLocal() as db:
            db.get(AppSettings, 1).phase = old
            db.commit()
