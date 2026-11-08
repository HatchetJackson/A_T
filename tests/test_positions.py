"""職位與權限：社長／副社長、住宿負責人、交通負責人、隨行人員、遠近程車資、舊檢視者轉換。"""
from tests.test_flow import admin, client, login  # noqa: F401


def pos(admin, mid, officer="", lodging=False, transport=False):
    r = admin.post(f"/api/admin/members/{mid}/positions",
                   json={"officer": officer, "lodging_manager": lodging, "transport_manager": transport})
    assert r.status_code == 200


def test_positions_and_permissions(admin):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": [
        "P_Pres", "P_Vice", "P_Lodge", "P_Trans", "P_Player", "P_Comp", "P_Helper"]}).json()["created"]}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    ids = {n: c["id"] for n, c in made.items()}
    pos(admin, ids["P_Pres"], "president")
    pos(admin, ids["P_Vice"], "vice_president")
    assert admin.post(f"/api/admin/members/{ids['P_Player']}/positions", json={"officer": "boss"}).status_code == 422
    # 社長、副社長本身沒有住宿／交通負責人的功能，只能唯讀查看費用
    assert cs["P_Pres"].get("/api/session").json()["member"]["perms"] == ["officer"]
    assert cs["P_Pres"].get("/api/admin/overview").status_code == 403
    assert cs["P_Pres"].get("/api/transport/manage/overview").status_code == 403
    pay = cs["P_Pres"].get("/api/payments")
    assert pay.status_code == 200 and pay.json()["can_edit"] is False
    assert cs["P_Pres"].post(f"/api/payments/{ids['P_Player']}", json={"paid": True}).status_code == 403
    fees = cs["P_Pres"].get("/api/transport/fees")
    assert fees.status_code == 200 and fees.json()["can_edit"] is False and "car_debts" in fees.json()
    assert cs["P_Player"].get("/api/transport/fees").status_code == 403

    # 社長、副社長指派負責人；一般成員與負責人都不能指派
    assert cs["P_Player"].get("/api/officers").status_code == 403
    assert cs["P_Pres"].post(f"/api/officers/{ids['P_Lodge']}", json={"lodging_manager": True}).status_code == 200
    assert cs["P_Vice"].post(f"/api/officers/{ids['P_Trans']}", json={"transport_manager": True}).status_code == 200
    assert cs["P_Lodge"].post(f"/api/officers/{ids['P_Player']}", json={"lodging_manager": True}).status_code == 403
    admin.post(f"/api/admin/members/{ids['P_Helper']}/role", json={"role": "helper"})
    assert cs["P_Pres"].post(f"/api/officers/{ids['P_Helper']}", json={"transport_manager": True}).status_code == 422
    rows = {r["name"]: r for r in cs["P_Pres"].get("/api/officers").json()["members"]}
    assert rows["P_Lodge"]["lodging_manager"] and rows["P_Pres"]["officer"] == "社長"

    # 住宿負責人：住宿付款可以、交通管理不行；交通負責人相反
    assert cs["P_Lodge"].get("/api/payments").status_code == 200
    assert cs["P_Lodge"].get("/api/transport/manage/overview").status_code == 403
    assert cs["P_Trans"].get("/api/transport/manage/overview").status_code == 200
    assert cs["P_Trans"].get("/api/payments").status_code == 403
    assert cs["P_Player"].get("/api/payments").status_code == 403
    assert cs["P_Pres"].get("/api/payments").status_code == 200
    # 變更紀錄的類別依權限限制
    assert cs["P_Lodge"].get("/api/history?kind=transport").status_code == 403
    assert cs["P_Trans"].get("/api/history?kind=room").status_code == 403
    assert sorted(cs["P_Lodge"].get("/api/history").json()["kinds"]) == ["attendance", "room"]
    assert cs["P_Player"].get("/api/history").status_code == 403
    # 注意事項：只有社長、副社長（與管理員）能編輯，負責人不行
    assert cs["P_Trans"].get("/api/notices").json()["can_edit"] is False
    assert cs["P_Pres"].get("/api/notices").json()["can_edit"] is True
    assert cs["P_Player"].get("/api/notices").json()["can_edit"] is False
    # 發訊息：負責人可以，署名帶職位
    assert cs["P_Lodge"].post("/api/messages", json={"body": "請繳住宿費"}).status_code == 403
    assert cs["P_Lodge"].post("/api/messages", json={"recipient_id": ids["P_Player"], "body": "請繳住宿費"}).status_code == 200
    assert any(m["sender_role"] == "住宿負責人" and m["sender_name"] == "P_Lodge"
               for m in cs["P_Player"].get("/api/messages").json()["messages"])
    # 小巴代墊人必須有交通權限
    assert admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "bus_payer_id": ids["P_Lodge"]}).status_code == 422
    assert admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "bus_payer_id": ids["P_Trans"]}).status_code == 200
    cs["P_Pres"].post(f"/api/officers/{ids['P_Trans']}", json={"transport_manager": False})
    assert admin.get("/api/transport/manage/overview").json()["settings"]["bus_payer_id"] is None
    # 取消職位後立即失效
    assert cs["P_Trans"].get("/api/transport/manage/overview").status_code == 403

    # 隨行人員：可用住宿與交通，但不算球員
    admin.post(f"/api/admin/members/{ids['P_Comp']}/role", json={"role": "companion"})
    admin.post("/api/admin/dates", json={"start": "2028-03-06", "end": "2028-03-07"})
    days = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    mon, tue = days["2028-03-06"], days["2028-03-07"]
    for n in ("P_Comp", "P_Player"):
        entries = [{"date_id": d["id"], "mode": {mon: "group", tue: "day_trip"}.get(d["id"], "absent")}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200
    b = cs["P_Comp"].get("/api/board").json()
    assert b["staff"]["P_Comp"] == "companion"
    day = next(d for d in b["dates"] if d["id"] == mon)
    assert "P_Comp" in day["lists"]["group"]
    roster = next(d for d in cs["P_Pres"].get("/api/roster").json()["dates"] if d["id"] == mon)
    assert "P_Player" in roster["going"] and "P_Comp" not in roster["going"]
    v = cs["P_Comp"].get("/api/transport").json()
    assert next(d for d in v["dates"] if d["id"] == mon)["players"] >= 1

    # 遠程／近程車資：週二早上住宿處 → 場地是近程，晚上場地 → 學校是遠程
    admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "fare_long": 150, "fare_short": 40})
    admin.post("/api/transport/manage/cars", json={"driver_id": ids["P_Vice"], "seats": 3})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "P_Vice")
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 3, "legs": [
        {"date_id": tue, "leg": "lodging_to_venue"}, {"date_id": tue, "leg": "to_home"}]})
    v = cs["P_Comp"].get("/api/transport").json()
    leg = next(l for l in next(d for d in v["dates"] if d["id"] == tue)["legs"] if l["leg"] == "lodging_to_venue")
    assert next(o for o in leg["options"] if o["kind"] == "car")["fare"] == 40
    for lg in ("lodging_to_venue", "to_home"):
        assert cs["P_Comp"].put("/api/transport/choice", json={"date_id": tue, "leg": lg, "kind": "car",
                                                             "car_id": car["id"]}).status_code == 200
    assert cs["P_Comp"].get("/api/transport").json()["costs"]["car_owe"][0]["total"] == 190
    assert cs["P_Vice"].get("/api/transport").json()["costs"]["receive_total"] == 190


def test_old_viewers_become_managers():
    """升級：舊的「檢視者」自動變成住宿負責人＋交通負責人。"""
    from app.db import AppSettings, Member, SessionLocal, init_db
    from app.security import hash_code
    with SessionLocal() as db:
        h, salt = hash_code("ABCDEF")
        m = Member(name="OldViewer", code_hash=h, code_salt=salt, is_viewer=True)
        db.add(m)
        db.get(AppSettings, 1).viewers_migrated = False
        db.commit()
        mid = m.id
    init_db()
    with SessionLocal() as db:
        m = db.get(Member, mid)
        assert m.lodging_manager and m.transport_manager and not m.is_viewer
