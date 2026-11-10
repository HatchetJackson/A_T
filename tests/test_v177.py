"""版本 17.7：代付住宿費（例如社長幫接送駕駛付）。"""
from tests.test_flow import admin, login  # noqa: F401


def _setup(admin):
    admin.post("/api/admin/dates", json={"start": "2030-07-01", "end": "2030-07-02"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2030-07-01")
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": [
        "SP_Pres", "SP_Helper", "SP_Mate", "SP_Lodge", "SP_NoLodge"]}).json()["created"]}
    ids = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['SP_Pres']}/positions", json={"officer": "president"})
    admin.post(f"/api/admin/members/{ids['SP_Lodge']}/positions", json={"officer": "", "lodging_manager": True})
    for n in ("SP_Helper", "SP_NoLodge"):
        admin.post(f"/api/admin/members/{ids[n]}/role", json={"role": "helper"})
    admin.post(f"/api/officers/{ids['SP_Helper']}/helper-lodging", json={"enabled": True})
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    for n in ("SP_Pres", "SP_Helper", "SP_Mate"):
        entries = [{"date_id": d["id"], "mode": "group" if d["id"] == did else ("day_trip" if not d["lodging"] else "absent")}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200
    admin.post("/api/admin/room-types", json={"name": "SP三人房", "capacity": 3, "price": 3000})
    tid = next(t["id"] for t in admin.get("/api/admin/overview").json()["room_types"] if t["name"] == "SP三人房")
    admin.post("/api/admin/rooms", json={"date_id": did, "room_type_id": tid, "count": 1})
    room = next(r for r in next(d for d in admin.get("/api/admin/overview").json()["dates"] if d["id"] == did)["rooms"]
                if r["type"] == "SP三人房")
    for n in ("SP_Pres", "SP_Helper", "SP_Mate"):
        assert admin.post(f"/api/admin/rooms/{room['id']}/assign", json={"member_id": ids[n]}).status_code == 200
    return ids, cs


def _rows(c):
    return {r["name"]: r for r in c.get("/api/payments").json()["rows"]}


def test_sponsor_full_partial_and_permissions(admin):
    ids, cs = _setup(admin)
    before = _rows(admin)
    assert before["SP_Helper"]["total"] == 1000 and before["SP_Pres"]["total"] == 1000
    total_before = sum(r["total"] for r in before.values())
    lodge = cs["SP_Lodge"]
    body = {"sponsor_id": ids["SP_Pres"], "beneficiary_id": ids["SP_Helper"], "note": "接送駕駛住宿"}

    # 權限：社長只能看、一般成員不能看也不能設定
    assert cs["SP_Pres"].post("/api/payments/sponsors", json=body).status_code == 403
    assert cs["SP_Mate"].post("/api/payments/sponsors", json=body).status_code == 403
    assert cs["SP_Mate"].get("/api/payments").status_code == 403
    # 驗證
    assert lodge.post("/api/payments/sponsors", json={**body, "beneficiary_id": ids["SP_Pres"]}).status_code == 422
    assert lodge.post("/api/payments/sponsors", json={**body, "beneficiary_id": ids["SP_NoLodge"]}).status_code == 422
    assert lodge.post("/api/payments/sponsors", json={**body, "amount": 0}).status_code == 422
    assert lodge.post("/api/payments/sponsors", json={**body, "note": "x" * 41}).status_code == 422
    assert lodge.post("/api/payments/sponsors", json={**body, "beneficiary_id": 999999}).status_code == 404

    # 全額
    r = lodge.post("/api/payments/sponsors", json=body)
    assert r.status_code == 200, r.text
    rows = _rows(admin)
    assert rows["SP_Helper"]["total"] == 0 and rows["SP_Pres"]["total"] == 2000
    assert rows["SP_Helper"]["covered"][0]["name"] == "SP_Pres" and rows["SP_Pres"]["covers"][0]["amount"] == 1000
    assert sum(r["total"] for r in rows.values()) == total_before  # 只是轉移，總額不變
    assert lodge.post("/api/payments/sponsors", json=body).status_code == 409
    # 兩個人都收到通知；被代付者的住宿頁看得到
    assert any("SP_Pres 幫你代付住宿費：全額" in m["body"] for m in cs["SP_Helper"].get("/api/messages").json()["messages"])
    assert any("你幫 SP_Helper 代付住宿費" in m["body"] for m in cs["SP_Pres"].get("/api/messages").json()["messages"])
    mine = cs["SP_Helper"].get("/api/board").json()["my_cost"]
    assert mine["total"] == 0 and mine["base"] == 1000 and mine["covered"][0]["note"] == "接送駕駛住宿"
    # 社長查看（唯讀）
    view = cs["SP_Pres"].get("/api/payments").json()
    assert view["can_edit"] is False and view["members"] == [] and view["sponsors"][0]["effective"] == 1000

    # 換成指定金額；金額比房費大時只抵房費
    sid = view["sponsors"][0]["id"]
    assert cs["SP_Pres"].delete(f"/api/payments/sponsors/{sid}").status_code == 403
    assert lodge.delete(f"/api/payments/sponsors/{sid}").status_code == 200
    assert any("設定已取消" in m["body"] for m in cs["SP_Helper"].get("/api/messages").json()["messages"])
    assert _rows(admin)["SP_Helper"]["total"] == 1000
    lodge.post("/api/payments/sponsors", json={**body, "amount": 400})
    rows = _rows(admin)
    assert rows["SP_Helper"]["total"] == 600 and rows["SP_Pres"]["total"] == 1400
    sid = admin.get("/api/payments").json()["sponsors"][0]["id"]
    admin.delete(f"/api/payments/sponsors/{sid}")
    admin.post("/api/payments/sponsors", json={**body, "amount": 5000})
    sp = admin.get("/api/payments").json()["sponsors"][0]
    assert sp["effective"] == 1000 and sp["capped"] is True
    assert _rows(admin)["SP_Pres"]["total"] == 2000

    # 已付款後才設定代付：標示金額已變動
    admin.post(f"/api/payments/{ids['SP_Mate']}", json={"paid": True})
    admin.post("/api/payments/sponsors", json={"sponsor_id": ids["SP_Pres"], "beneficiary_id": ids["SP_Mate"], "amount": 300})
    assert _rows(admin)["SP_Mate"]["changed"] is True

    # 關閉接送駕駛住宿功能：相關代付一併移除
    admin.post(f"/api/officers/{ids['SP_Helper']}/helper-lodging", json={"enabled": False})
    assert not any(s["beneficiary"] == "SP_Helper" for s in admin.get("/api/payments").json()["sponsors"])
    # 刪除成員：相關代付一併移除
    assert admin.delete(f"/api/admin/members/{ids['SP_Pres']}").status_code == 200
    assert admin.get("/api/payments").json()["sponsors"] == []
