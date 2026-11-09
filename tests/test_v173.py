"""版本 17.3：開車行程顯示當天比賽時間；球衣樣式圖片（只有管理員能上傳）。"""
import io

from PIL import Image

from tests.test_flow import admin, login  # noqa: F401


def _png(w=40, h=30, color=(200, 30, 30)):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


def test_jersey_upload(admin):
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": ["J_Player", "J_Pres"]}).json()["created"]}
    p = login(made["J_Player"]["id"], made["J_Player"]["code"])
    pres = login(made["J_Pres"]["id"], made["J_Pres"]["code"])
    admin.post(f"/api/admin/members/{made['J_Pres']['id']}/positions", json={"officer": "president"})
    hdr = {"Content-Type": "image/png"}
    # 只有管理員能上傳（社長、一般成員都不行）
    assert p.put("/api/notices/jersey/dark", content=_png(), headers=hdr).status_code == 403
    assert pres.put("/api/notices/jersey/dark", content=_png(), headers=hdr).status_code == 403
    assert admin.put("/api/notices/jersey/purple", content=_png(), headers=hdr).status_code == 422
    # 不是圖片、偽裝的副檔名、太大：拒絕
    assert admin.put("/api/notices/jersey/dark", content=b"<script>alert(1)</script>", headers=hdr).status_code == 422
    gif = io.BytesIO(); Image.new("RGB", (5, 5)).save(gif, "GIF")
    assert admin.put("/api/notices/jersey/dark", content=gif.getvalue(), headers=hdr).status_code == 422
    assert admin.put("/api/notices/jersey/dark", content=b"x" * (5 * 1024 * 1024 + 1), headers=hdr).status_code == 413
    # 正常上傳 → 存成 WebP，所有登入者看得到
    assert p.get("/api/notices").json()["jerseys"] == {} or "dark" not in p.get("/api/notices").json()["jerseys"]
    r = admin.put("/api/notices/jersey/dark", content=_png(3000, 2000), headers=hdr)
    assert r.status_code == 200, r.text
    n = p.get("/api/notices").json()
    assert n["jerseys"]["dark"] == 1 and n["can_upload_jersey"] is False and admin.get("/api/notices").json()["can_upload_jersey"]
    img = p.get("/api/notices/jersey/dark")
    assert img.status_code == 200 and img.headers["content-type"] == "image/webp" and img.headers["x-content-type-options"] == "nosniff"
    with Image.open(io.BytesIO(img.content)) as im:
        assert im.format == "WEBP" and max(im.size) <= 1200
    assert p.get("/api/notices/jersey/light").status_code == 404
    # 更換 → 版本 +1；刪除
    admin.put("/api/notices/jersey/dark", content=_png(color=(0, 0, 0)), headers=hdr)
    assert p.get("/api/notices").json()["jerseys"]["dark"] == 2
    assert pres.delete("/api/notices/jersey/dark").status_code == 403
    assert admin.delete("/api/notices/jersey/dark").status_code == 200
    assert "dark" not in p.get("/api/notices").json()["jerseys"]


def test_match_info_in_transport_view(admin):
    admin.post("/api/admin/dates", json={"start": "2029-08-06", "end": "2029-08-06"})
    did = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2029-08-06")
    admin.put(f"/api/notices/matches/{did}", json={"matches": [{"opponent": "聯合大學", "kickoff": "13:40", "assemble": "12:10", "jersey": "深色"}]})
    made = admin.post("/api/admin/members/bulk", json={"names": ["J_Drv"]}).json()["created"][0]
    v = login(made["id"], made["code"]).get("/api/transport").json()
    assert v["matches"][str(did)] == [{"opponent": "聯合大學", "kickoff": "13:40", "assemble": "12:10"}]
