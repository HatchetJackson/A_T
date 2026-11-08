"""版本 16.2.4：回覆、快速回應、管理員看不到私人訊息、身分標籤、非球員分開計算。"""
from app.db import Message, SessionLocal
from app import notify as nt
from tests.test_flow import admin, client, login  # noqa: F401


def _members(admin, names):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": names}).json()["created"]}
    return made, {n: login(c["id"], c["code"]) for n, c in made.items()}


def _msgs(c):
    return c.get("/api/messages").json()["messages"]


def test_replies_reactions_and_privacy(admin):
    made, cs = _members(admin, ["R_Pres", "R_Coach", "R_Player", "R_Other", "R_Lodge", "R_Trans"])
    ids = {n: c["id"] for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['R_Pres']}/positions", json={"officer": "president", "transport_manager": True})
    admin.post(f"/api/admin/members/{ids['R_Lodge']}/positions", json={"officer": "", "lodging_manager": True})
    admin.post(f"/api/admin/members/{ids['R_Trans']}/positions", json={"officer": "", "transport_manager": True})
    admin.post(f"/api/admin/members/{ids['R_Coach']}/role", json={"role": "coach"})

    # 教練私訊球員 → 球員回覆給教練；管理員看不到這段私訊
    assert cs["R_Coach"].post("/api/messages", json={"recipient_id": ids["R_Player"], "body": "R私訊"}).status_code == 200
    m = next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R私訊")
    assert m["sender_tags"] == ["教練"] and m["can_reply"] and m["can_react"]
    r = cs["R_Player"].post(f"/api/messages/{m['id']}/reply", json={"body": "R收到，謝謝"})
    assert r.status_code == 200 and r.json()["to"] == "R_Coach"
    got = next(x for x in _msgs(cs["R_Coach"]) if x["body"] == "R收到，謝謝")
    assert got["category"] == "reply" and got["reply_to"]["snippet"] == "R私訊" and got["as_role"] == "原發送人"
    assert not any(x["body"] in ("R私訊", "R收到，謝謝") for x in _msgs(cs["R_Other"]))
    assert not any(x["body"] in ("R私訊", "R收到，謝謝") for x in _msgs(admin))
    # 不能回覆自己的、不能回覆看不到的
    assert cs["R_Coach"].post(f"/api/messages/{got['id']}/reply", json={"body": "x"}).status_code == 200
    mine = next(x for x in _msgs(cs["R_Coach"]) if x["body"] == "R私訊")
    assert cs["R_Coach"].post(f"/api/messages/{mine['id']}/reply", json={"body": "x"}).status_code == 422
    assert cs["R_Other"].post(f"/api/messages/{m['id']}/reply", json={"body": "x"}).status_code == 404

    # 社長公告 → 快速回應統計；公告的回覆只給社長
    cs["R_Pres"].post("/api/messages", json={"audience": "all", "body": "R公告"})
    a = next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R公告")
    assert "社長" in a["sender_tags"] and "交通負責人" in a["sender_tags"]
    assert cs["R_Player"].post(f"/api/messages/{a['id']}/react", json={"kind": "ok"}).status_code == 200
    assert cs["R_Other"].post(f"/api/messages/{a['id']}/react", json={"kind": "question"}).status_code == 200
    assert cs["R_Pres"].post(f"/api/messages/{a['id']}/react", json={"kind": "ok"}).status_code == 422
    stats = next(x for x in _msgs(cs["R_Pres"]) if x["body"] == "R公告")["reactions"]
    assert "R_Player" in stats["ok"] and "R_Other" in stats["question"] and "R_Coach" in stats["none"]
    assert next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R公告")["my_reaction"] == "ok"
    cs["R_Player"].post(f"/api/messages/{a['id']}/react", json={"kind": None})
    assert next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R公告")["my_reaction"] is None
    cs["R_Other"].post(f"/api/messages/{a['id']}/reply", json={"body": "R公告問題"})
    assert any(x["body"] == "R公告問題" for x in _msgs(cs["R_Pres"]))
    assert not any(x["body"] == "R公告問題" for x in _msgs(cs["R_Player"]))
    assert any(x["body"] == "R公告" for x in _msgs(admin))  # 公告管理員看得到

    # 系統通知 → 回覆給負責人與管理員；不能快速回應
    with SessionLocal() as db:
        nt.send(db, ids["R_Player"], "R你的車被取消了", category="transport")
        nt.send(db, ids["R_Player"], "R出席變更通知", category="lodging")
        db.commit()
    sysm = next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R你的車被取消了")
    assert not sysm["can_react"] and cs["R_Player"].post(f"/api/messages/{sysm['id']}/react", json={"kind": "ok"}).status_code == 422
    assert not any(x["body"] == "R你的車被取消了" for x in _msgs(admin))  # 管理員看不到給成員的系統通知
    assert cs["R_Player"].post(f"/api/messages/{sysm['id']}/reply", json={"body": "R那我怎麼去"}).json()["to"] == "交通負責人與管理員"
    lsys = next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R出席變更通知")
    cs["R_Player"].post(f"/api/messages/{lsys['id']}/reply", json={"body": "R住宿問題"})
    t = next(x for x in _msgs(cs["R_Trans"]) if x["body"] == "R那我怎麼去")
    assert t["as_role"] == "交通負責人" and t["reply_to"]["snippet"] == "R你的車被取消了"
    assert not any(x["body"] == "R那我怎麼去" for x in _msgs(cs["R_Lodge"]))
    assert any(x["body"] == "R住宿問題" for x in _msgs(cs["R_Lodge"]))
    adm = next(x for x in _msgs(admin) if x["body"] == "R那我怎麼去")
    assert adm["unread"] and adm["can_reply"]
    # 管理員回覆 → 回到成員；管理員有自己的未讀
    assert admin.get("/api/messages/unread").json()["count"] >= 1
    assert admin.post(f"/api/messages/{adm['id']}/reply", json={"body": "R管理員回覆"}).json()["to"] == "R_Player"
    back = next(x for x in _msgs(cs["R_Player"]) if x["body"] == "R管理員回覆")
    assert back["sender_role"] == "管理員"
    # 回覆給管理員
    assert cs["R_Player"].post(f"/api/messages/{back['id']}/reply", json={"body": "R謝謝管理員"}).json()["to"] == "管理員"
    assert any(x["body"] == "R謝謝管理員" for x in _msgs(admin))
    assert not any(x["body"] == "R謝謝管理員" for x in _msgs(cs["R_Trans"]))
    # 發給負責人的系統通知，管理員也收到一份；給個別成員的系統通知管理員看不到
    with SessionLocal() as db:
        nt.to_managers(db, "transport", "R給負責人的系統通知")
        db.commit()
    assert any(x["body"] == "R給負責人的系統通知" and x["as_role"] == "管理員" for x in _msgs(admin))
    assert any(x["body"] == "R給負責人的系統通知" for x in _msgs(cs["R_Trans"]))
    assert sum(1 for x in _msgs(cs["R_Trans"]) if x["body"] == "R給負責人的系統通知") == 1
    admin.post("/api/messages/read")
    assert admin.get("/api/messages/unread").json()["count"] == 0


def test_reply_rate_limit(admin):
    made, cs = _members(admin, ["RL_Coach", "RL_Player"])
    admin.post(f"/api/admin/members/{made['RL_Coach']['id']}/role", json={"role": "coach"})
    cs["RL_Coach"].post("/api/messages", json={"recipient_id": made["RL_Player"]["id"], "body": "RL"})
    m = next(x for x in _msgs(cs["RL_Player"]) if x["body"] == "RL")
    codes = [cs["RL_Player"].post(f"/api/messages/{m['id']}/reply", json={"body": f"r{i}"}).status_code for i in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429
