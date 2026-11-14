"""版本 17.0：推播通知（送出的部分用假的 sender 取代，不連外網）。"""
import json

import pytest

from app import config
from app import push as pu
from tests.test_flow import admin, client, login  # noqa: F401


class Resp:
    def __init__(self, status):
        self.status_code = status


class Gone(Exception):
    def __init__(self):
        self.response = Resp(410)


@pytest.fixture
def sent(monkeypatch):
    out = []

    def fake(info, payload):
        if info["endpoint"].endswith("/gone"):
            raise Gone()
        out.append((info["endpoint"], json.loads(payload)))
    monkeypatch.setattr(config, "PUSH_ENABLED", True)
    monkeypatch.setattr(config, "VAPID_PUBLIC_KEY", "BPublicKeyForTests")
    monkeypatch.setattr(pu, "_sender", fake)
    monkeypatch.setattr(pu, "SYNC", True)
    return out


def sub(name):
    return {"endpoint": f"https://push.example.com/{name}",
            "keys": {"p256dh": "B" + "a" * 86, "auth": "c" * 22}}


def test_push_flow(admin, sent):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["PU_Pres", "PU_A", "PU_B"]}).json()["created"]}
    ids = {n: c["id"] for n, c in made.items()}
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    admin.post(f"/api/admin/members/{ids['PU_Pres']}/positions", json={"officer": "president"})
    cfg = cs["PU_A"].get("/api/push/config").json()
    assert cfg["enabled"] and cfg["public_key"] and cfg["preview"] is False
    assert admin.get("/api/push/config").json()["enabled"] is False  # 管理員不收推播
    # 格式檢查
    bad = sub("x"); bad["endpoint"] = "http://push.example.com/x"
    assert cs["PU_A"].post("/api/push/subscribe", json=bad).status_code == 422
    bad = sub("x"); bad["keys"]["auth"] = "<script>"
    assert cs["PU_A"].post("/api/push/subscribe", json=bad).status_code == 422
    assert cs["PU_A"].post("/api/push/subscribe", json=sub("a1")).status_code == 200
    assert cs["PU_B"].post("/api/push/subscribe", json=sub("b1")).status_code == 200
    assert cs["PU_Pres"].post("/api/push/subscribe", json=sub("p1")).status_code == 200

    # 社長公告 → A、B 收到，發送人自己不收；預設只顯示分類
    sent.clear()
    cs["PU_Pres"].post("/api/messages", json={"audience": "all", "body": "PU明天見"})
    got = {e: p for e, p in sent}
    assert "https://push.example.com/a1" in got and "https://push.example.com/b1" in got
    assert "https://push.example.com/p1" not in got
    assert got["https://push.example.com/a1"]["body"] == "你有一則新的公告" and "PU明天見" not in json.dumps(got, ensure_ascii=False)
    # App 圖示徽章：推播附上收件人目前的未讀數（和網站側邊欄一致）
    unread_a = cs["PU_A"].get("/api/messages/unread").json()["count"]
    assert got["https://push.example.com/a1"]["badge"] == unread_a >= 1
    cs["PU_A"].post("/api/messages/read")
    sent.clear()
    cs["PU_Pres"].post("/api/messages", json={"recipient_id": ids["PU_A"], "body": "PU徽章"})
    assert sent[0][1]["badge"] == 1

    # A 改成顯示內容
    assert cs["PU_A"].put("/api/push/preview", json={"preview": True}).status_code == 200
    sent.clear()
    cs["PU_Pres"].post("/api/messages", json={"recipient_id": ids["PU_A"], "body": "PU私訊內容"})
    assert len(sent) == 1 and "PU私訊內容" in sent[0][1]["body"] and sent[0][1]["url"] == "messages.html?box=messages"

    # 同一台裝置換 B 登入 → claim 解除 A 的綁定
    assert cs["PU_B"].post("/api/push/claim", json={"endpoint": sub("a1")["endpoint"]}).json() == {"mine": False}
    sent.clear()
    cs["PU_Pres"].post("/api/messages", json={"recipient_id": ids["PU_A"], "body": "PU第二則"})
    assert sent == []
    assert cs["PU_B"].post("/api/push/claim", json={"endpoint": sub("b1")["endpoint"]}).json() == {"mine": True}

    # 失效的裝置自動刪除；測試推播
    assert cs["PU_B"].post("/api/push/subscribe", json=sub("gone")).status_code == 200
    r = cs["PU_B"].post("/api/push/test").json()
    assert r["devices"] == 2 and r["sent"] == 1
    assert cs["PU_B"].get("/api/push/config").json()["devices"] == 1
    # 取消訂閱只能取消自己的
    assert cs["PU_A"].post("/api/push/unsubscribe", json={"endpoint": sub("b1")["endpoint"]}).status_code == 200
    assert cs["PU_B"].get("/api/push/config").json()["devices"] == 1
    assert cs["PU_B"].post("/api/push/unsubscribe", json={"endpoint": sub("b1")["endpoint"]}).status_code == 200
    assert cs["PU_B"].get("/api/push/config").json()["devices"] == 0


def test_push_disabled_without_keys(admin, monkeypatch):
    monkeypatch.setattr(config, "PUSH_ENABLED", False)
    made = admin.post("/api/admin/members/bulk", json={"names": ["PU_Off"]}).json()["created"][0]
    c = login(made["id"], made["code"])
    assert c.get("/api/push/config").json()["enabled"] is False
    assert c.post("/api/push/subscribe", json=sub("off")).status_code == 503
