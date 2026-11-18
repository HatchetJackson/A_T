"""版本 18.3：戰術板。"""
from tests.test_flow import admin, client, login  # noqa: F401


def _attend(c, plays_dates=None):
    entries = []
    for d in c.get("/api/attendance").json()["dates"]:
        go = plays_dates is None or d["day"] in plays_dates
        entries.append({"date_id": d["id"], "mode": ("group" if d["lodging"] else "day_trip") if go else "absent"})
    assert c.put("/api/attendance", json={"entries": entries}).status_code == 200


def test_tactics_permissions_and_board(admin):
    admin.post("/api/admin/dates", json={"start": "2031-07-07", "end": "2031-07-07"})
    day = next(d["id"] for d in admin.get("/api/admin/overview").json()["dates"] if d["day"] == "2031-07-07")
    names = ["TB王小明", "TB陳小明", "TB林大華", "TB教練", "TB領隊", "TB駕駛", "TB社長", "TB缺席"]
    made = {c["name"]: c for c in admin.post("/api/admin/members/bulk", json={"names": names}).json()["created"]}
    ids = {n: c["id"] for n, c in made.items()}
    for n, role in (("TB教練", "coach"), ("TB領隊", "leader"), ("TB駕駛", "helper")):
        assert admin.post(f"/api/admin/members/{ids[n]}/role", json={"role": role}).status_code == 200
    admin.post(f"/api/admin/members/{ids['TB社長']}/positions",
               json={"officer": "president", "lodging_manager": False, "transport_manager": False})
    cs = {n: login(c["id"], c["code"]) for n, c in made.items()}
    for n in names:
        if n != "TB駕駛":
            _attend(cs[n], None if n != "TB缺席" else set())

    # 權限：球員、領隊可看；教練、社長可編輯；接送駕駛不行；未登入不行
    assert cs["TB王小明"].get("/api/session").json()["member"]["tactics"] == "view"
    assert cs["TB領隊"].get("/api/tactics").json()["can_edit"] is False
    assert cs["TB教練"].get("/api/tactics").json()["can_edit"] is True
    assert cs["TB社長"].get("/api/tactics").json()["can_edit"] is True
    assert cs["TB駕駛"].get("/api/tactics").status_code == 403
    assert client().get("/api/tactics").status_code == 401

    d = next(x for x in admin.get("/api/tactics").json()["days"] if x["id"] == day)
    # 18.3.1：還沒儲存過時，對方 11 人預設 4-3-3 擺在上半場
    assert len(d["board"]["opp"]) == 11 and d["board"]["ours"] == []
    assert sorted(round(p["y"], 2) for p in d["board"]["opp"]).count(0.17) == 4 and all(p["y"] < 0.5 for p in d["board"]["opp"])
    plist = {p["name"]: p for p in d["players"]}
    # 只列當天出賽的「球員」：不含教練、領隊、沒去的人
    assert "TB教練" not in plist and "TB領隊" not in plist and "TB缺席" not in plist
    # 名字最後兩個字；兩個人最後兩字相同時用三個字
    assert plist["TB林大華"]["short"] == "大華"
    assert plist["TB王小明"]["short"] == "王小明" and plist["TB陳小明"]["short"] == "陳小明"

    put = lambda c, body: c.put(f"/api/tactics/{day}", json=body)
    good = {"version": 0, "ours": [{"member_id": ids["TB王小明"], "x": 0.5, "y": 0.93, "pos": "GK"},
                                   {"member_id": ids["TB林大華"], "x": 0.5, "y": 0.2, "pos": None}],
            "opp": [{"n": 1, "x": 0.5, "y": 0.05}]}
    assert put(cs["TB王小明"], good).status_code == 403          # 球員不能改
    assert put(cs["TB領隊"], good).status_code == 403
    r = put(cs["TB教練"], good)
    assert r.status_code == 200 and r.json()["version"] == 1
    # 舊版本 → 409（不會默默蓋掉別人的版本）
    r = put(cs["TB社長"], good)
    assert r.status_code == 409 and "TB教練" in r.json()["detail"]

    v = cs["TB王小明"].get("/api/tactics").json()
    board = next(x for x in v["days"] if x["id"] == day)["board"]
    assert board["version"] == 1 and len(board["ours"]) == 2 and board["ours"][0]["pos"] == "GK"
    assert board["ours"][1]["pos"] is None  # 位置可以先不指定（由 ▾ 選）

    # 驗證：兩個門將、重複球員、超過 11 人、座標超出、不是當天出賽的人、不存在的位置
    bad = [
        {"version": 1, "ours": [{"member_id": ids["TB王小明"], "x": .5, "y": .9, "pos": "GK"},
                                {"member_id": ids["TB林大華"], "x": .5, "y": .8, "pos": "GK"}]},
        {"version": 1, "ours": [{"member_id": ids["TB王小明"], "x": .5, "y": .9, "pos": "CB"}] * 2},
        {"version": 1, "opp": [{"n": i % 11 + 1, "x": .5, "y": .1} for i in range(12)]},
        {"version": 1, "ours": [{"member_id": ids["TB王小明"], "x": 1.5, "y": .9, "pos": "CB"}]},
        {"version": 1, "ours": [{"member_id": ids["TB缺席"], "x": .5, "y": .5, "pos": "DM"}]},
        {"version": 1, "ours": [{"member_id": ids["TB教練"], "x": .5, "y": .5, "pos": "DM"}]},
        {"version": 1, "ours": [{"member_id": ids["TB王小明"], "x": .5, "y": .5, "pos": "ST"}]},
    ]
    for b in bad:
        assert put(admin, b).status_code == 422, b
    # 沒有 CSRF token → 403
    login_c = login(made["TB教練"]["id"], made["TB教練"]["code"])
    login_c.headers.pop("X-CSRF-Token", None)
    assert put(login_c, {**good, "version": 1}).status_code == 403

    # 之後改成沒去：自動從戰術板拿掉
    _attend(cs["TB林大華"], set())
    board = next(x for x in admin.get("/api/tactics").json()["days"] if x["id"] == day)["board"]
    assert [p["member_id"] for p in board["ours"]] == [ids["TB王小明"]] and board["dropped"] == 1

    # 刪除日期時戰術板一起刪除
    assert admin.post(f"/api/admin/dates/{day}/delete", json={"keep_lodging": False}).status_code == 200
    assert all(x["id"] != day for x in admin.get("/api/tactics").json()["days"])
