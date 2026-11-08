"""版本 15.1：電話簿可見範圍、舊通知清理、未讀數。"""
from datetime import datetime, timedelta, timezone

from app import notify as nt
from app.db import Message, MessageRead, SessionLocal
from tests.test_flow import admin, client, login  # noqa: F401


def _members(admin, names):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": names}).json()["created"]}
    return made, {n: login(c["id"], c["code"]) for n, c in made.items()}


def _names(c):
    return {e["name"]: e for e in c.get("/api/phonebook").json()["entries"]}


def test_phonebook_visibility(admin):
    today = nt.today_taipei()
    admin.post("/api/admin/dates", json={"start": today.isoformat(), "end": (today + timedelta(days=1)).isoformat()})
    ids_by_day = {d["day"]: d["id"] for d in admin.get("/api/admin/overview").json()["dates"]}
    today_id = ids_by_day[today.isoformat()]
    made, cs = _members(admin, ["P1_Pres", "P1_Lodge", "P1_Trans", "P1_Driver", "P1_Rider", "P1_Other", "P1_Coach"])
    ids = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['P1_Pres']}/positions", json={"officer": "president"})
    admin.post(f"/api/admin/members/{ids['P1_Lodge']}/positions", json={"officer": "", "lodging_manager": True})
    admin.post(f"/api/admin/members/{ids['P1_Trans']}/positions", json={"officer": "", "transport_manager": True})
    admin.post(f"/api/admin/members/{ids['P1_Coach']}/role", json={"role": "coach"})
    # 格式檢查
    assert cs["P1_Rider"].put("/api/phonebook/me", json={"phone": "12345"}).status_code == 422
    assert cs["P1_Rider"].put("/api/phonebook/me", json={"phone": "+81 90 1234 5678"}).json()["phone"] == "+819012345678"
    for i, n in enumerate(made):
        assert cs[n].put("/api/phonebook/me", json={"phone": f"0912-345-{i:03d}"}).status_code == 200
    assert cs["P1_Rider"].put(f"/api/phonebook/{ids['P1_Other']}", json={"phone": "0911111111"}).status_code == 403

    # 出席：今天當日來回；P1_Rider 也有一起訂（明天）
    for n in made:
        entries = [{"date_id": d["id"], "mode": "day_trip" if d["id"] == today_id else "absent"}
                   for d in cs[n].get("/api/attendance").json()["dates"]]
        assert cs[n].put("/api/attendance", json={"entries": entries}).status_code == 200

    # 完整名單
    assert cs["P1_Coach"].get("/api/phonebook").json()["full"] is True
    assert "P1_Other" in _names(cs["P1_Lodge"]) and "P1_Other" in _names(cs["P1_Trans"])
    assert len(_names(admin)) >= 7
    # 一般成員：只看得到社長；沒有一起訂看不到住宿負責人；不是駕駛看不到交通負責人
    seen = _names(cs["P1_Other"])
    assert "P1_Pres" in seen and seen["P1_Pres"]["phone"] == "0912345000"
    assert "P1_Lodge" not in seen and "P1_Trans" not in seen and "P1_Driver" not in seen

    # 駕駛：看得到交通負責人；同車在安排完畢前看不到
    admin.post("/api/transport/manage/cars", json={"driver_id": ids["P1_Driver"], "seats": 3})
    car = next(c for c in admin.get("/api/transport/manage/overview").json()["cars"] if c["driver"] == "P1_Driver")
    admin.put(f"/api/transport/manage/cars/{car['id']}", json={"seats": 3, "legs": [{"date_id": today_id, "leg": "to_venue"}]})
    assert cs["P1_Rider"].put("/api/transport/choice", json={"date_id": today_id, "leg": "to_venue", "kind": "car",
                                                              "car_id": car["id"]}).status_code == 200
    assert "P1_Trans" in _names(cs["P1_Driver"])
    assert "P1_Rider" not in _names(cs["P1_Driver"]) and "P1_Driver" not in _names(cs["P1_Rider"])
    settings = admin.get("/api/transport/manage/overview").json()["settings"]
    admin.put("/api/transport/manage/settings", json={**settings, "transport_locked": True})
    try:
        d = _names(cs["P1_Driver"])["P1_Rider"]
        assert d["why"][0].startswith("你的乘客") and d["phone"].startswith("09")
        assert _names(cs["P1_Rider"])["P1_Driver"]["why"][0].startswith("你的駕駛")
        assert "P1_Driver" not in _names(cs["P1_Other"])
    finally:
        admin.put("/api/transport/manage/settings", json={**settings, "transport_locked": False})

    # 有一起訂的人看得到住宿負責人
    lodging = [d for d in cs["P1_Rider"].get("/api/attendance").json()["dates"] if d["lodging"]]
    if lodging:
        entries = [{"date_id": d["id"], "mode": "group" if d["id"] == lodging[0]["id"] else "absent"}
                   for d in cs["P1_Other"].get("/api/attendance").json()["dates"]]
        cs["P1_Other"].put("/api/attendance", json={"entries": entries})
        assert "P1_Lodge" in _names(cs["P1_Other"])


def test_ride_window_closes(admin):
    """比賽日之後就看不到；只在當天與前一天顯示。"""
    from app import phonebook as pb
    from app.db import Member
    with SessionLocal() as db:
        drv = db.query(Member).filter(Member.name == "P1_Driver").one()
        real = nt.today_taipei
        try:
            nt.today_taipei = lambda: real() + timedelta(days=5)
            assert pb.ride_links(db, drv.id) == {}
        finally:
            nt.today_taipei = real


def test_old_message_cleanup(admin):
    made, cs = _members(admin, ["Q_Read", "Q_Unread"])
    long_ago = datetime.now(timezone.utc) - timedelta(days=200)
    with SessionLocal() as db:
        read = Message(at=long_ago, kind="direct", sender="管理員", recipient_id=made["Q_Read"]["id"], body="舊的已讀")
        unread = Message(at=long_ago, kind="direct", sender="管理員", recipient_id=made["Q_Unread"]["id"], body="舊的未讀")
        recent = Message(at=datetime.now(timezone.utc), kind="direct", sender="管理員", recipient_id=made["Q_Read"]["id"], body="新的")
        db.add_all([read, unread, recent])
        db.flush()
        db.add(MessageRead(message_id=read.id, member_id=made["Q_Read"]["id"]))
        db.commit()
        nt.cleanup_old_messages(db)
        db.commit()
        bodies = {m.body for m in db.query(Message).all()}
    assert "舊的已讀" not in bodies and "舊的未讀" in bodies and "新的" in bodies
    assert cs["Q_Unread"].get("/api/messages/unread").json()["count"] >= 1
    before = cs["Q_Read"].get("/api/messages/unread").json()["count"]
    cs["Q_Read"].post("/api/messages/read")
    assert before >= 1 and cs["Q_Read"].get("/api/messages/unread").json()["count"] == 0


def test_healthz_head():
    c = client()
    assert c.get("/healthz").json() == {"ok": True}
    assert c.head("/healthz").status_code == 200


def test_pwa_assets():
    c = client()
    m = c.get("/manifest.webmanifest")
    assert m.status_code == 200 and m.headers["content-type"].startswith("application/manifest+json")
    assert m.json()["display"] == "standalone" and any(i["purpose"] == "maskable" for i in m.json()["icons"])
    for path in ("/sw.js", "/offline.html", "/icons/icon-192.png", "/icons/icon-512.png", "/icons/apple-touch-icon.png", "/favicon.ico"):
        assert c.get(path).status_code == 200, path
    csp = c.get("/").headers["content-security-policy"]
    assert "manifest-src 'self'" in csp and "worker-src 'self'" in csp
    assert c.get("/.env").status_code == 404 and c.get("/../app/config.py").status_code == 404


def test_helper_lodging_toggle(admin):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["HL_Helper", "HL_Pres", "HL_Lodge"]}).json()["created"]}
    ids = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['HL_Helper']}/role", json={"role": "helper"})
    admin.post(f"/api/admin/members/{ids['HL_Pres']}/positions", json={"officer": "president"})
    admin.post(f"/api/admin/members/{ids['HL_Lodge']}/positions", json={"officer": "", "lodging_manager": True})
    h = login(made["HL_Helper"]["id"], made["HL_Helper"]["code"])
    pres = login(made["HL_Pres"]["id"], made["HL_Pres"]["code"])
    lodge = login(made["HL_Lodge"]["id"], made["HL_Lodge"]["code"])
    assert h.get("/api/attendance").status_code == 403
    assert h.get("/api/session").json()["member"]["uses_lodging"] is False
    # 住宿負責人不能開放；社長可以
    assert lodge.post(f"/api/officers/{ids['HL_Helper']}/helper-lodging", json={"enabled": True}).status_code == 403
    assert pres.post(f"/api/officers/{ids['HL_Pres']}/helper-lodging", json={"enabled": True}).status_code == 422
    assert pres.post(f"/api/officers/{ids['HL_Helper']}/helper-lodging", json={"enabled": True}).status_code == 200
    assert h.get("/api/session").json()["member"]["uses_lodging"] is True
    dates = h.get("/api/attendance").json()["dates"]
    entries = [{"date_id": d["id"], "mode": "group" if d["lodging"] else "day_trip"} for d in dates]
    assert h.put("/api/attendance", json={"entries": entries}).status_code == 200
    ov = admin.get("/api/admin/overview").json()
    assert next(m for m in ov["members"] if m["name"] == "HL_Helper")["uses_lodging"] is True
    assert any(r["name"] == "HL_Helper" for r in admin.get("/api/payments").json()["rows"])
    # 關閉：出席清除，不再出現在付款名單
    assert admin.post(f"/api/officers/{ids['HL_Helper']}/helper-lodging", json={"enabled": False}).status_code == 200
    assert h.get("/api/attendance").status_code == 403
    assert not any(r["name"] == "HL_Helper" for r in admin.get("/api/payments").json()["rows"])
