"""產生課堂 Demo 用的虛構資料（17.4）。

用法（在 club-lodging 資料夾、啟動虛擬環境後）：
    APP_ENV=demo python -m scripts.seed_demo

會「整個重建」示範資料庫（預設 ./demo.db），每次報告前執行一次就能回到同一套乾淨的資料。
安全設計：
- 只在 APP_ENV=demo 時執行；示範環境的設定只接受本機 SQLite，不可能碰到 Neon 正式資料庫。
- 所有資料都透過網站自己的 API 建立（和真人操作走同一套檢查與通知），不直接寫資料表。
- 姓名、電話、旅館、地點全部是虛構的；電話一律用 0900-000-0xx。
"""
import io
import os
import sys
from datetime import timedelta
from pathlib import Path

if os.getenv("APP_ENV") != "demo":
    sys.exit("請用示範環境執行：APP_ENV=demo python -m scripts.seed_demo")

from app import config  # noqa: E402  先讀設定，確認是示範環境

if not config.IS_DEMO or not config.DATABASE_URL.startswith("sqlite:///"):
    sys.exit("只能在示範環境、本機 SQLite 上執行")

DB_FILE = Path(config.DATABASE_URL[len("sqlite:///"):])
for suffix in ("", "-wal", "-shm", "-journal"):
    Path(str(DB_FILE) + suffix).unlink(missing_ok=True)

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from starlette.responses import JSONResponse  # noqa: E402
from starlette.routing import Route  # noqa: E402

from app import notify as nt  # noqa: E402
from app.db import AppSettings, SessionLocal, init_db  # noqa: E402

# 先建立資料表並蓋上「示範資料」標記，網站啟動時的檢查才會通過
init_db()
with SessionLocal() as db:
    db.get(AppSettings, 1).demo_data = True
    db.commit()

from app.main import app  # noqa: E402

# ---- 虛構成員（10 位）----
PRESIDENT = config.DEMO_MY_NAME or "林冠宇"
PEOPLE = [  # 名字, 身分 role, 幹部職位 officer, 住宿負責人, 交通負責人
    (PRESIDENT, "player", "president", False, False),
    ("陳宥廷", "player", "vice_president", False, False),
    ("王思妤", "player", "", True, False),
    ("張家豪", "player", "", False, True),
    ("李建宏", "coach", "", False, False),
    ("黃柏翰", "player", "", False, False),
    ("劉子晴", "player", "", False, False),
    ("蔡承恩", "player", "", False, False),
    ("吳品妍", "player", "", False, False),
    ("周芷涵", "helper", "", False, False),
]
if len({p[0] for p in PEOPLE}) != len(PEOPLE):
    sys.exit(f"DEMO_MY_NAME「{PRESIDENT}」和示範成員重名，請換一個名字")

MATCHES = [  # 每天一場：對手、球衣、比賽時間、所有人應抵達賽場的時間
    ("東海大學", "深色(紅)", "10:00", "08:30"),
    ("中興大學", "淺色(白)", "14:00", "12:30"),
    ("逢甲大學", "深色(紅)", "09:30", "08:00"),
]


def ok(r, what):
    if r.status_code >= 400:
        raise SystemExit(f"建立示範資料失敗：{what} → {r.status_code} {r.text[:200]}")
    return r.json()


def shirt(color, outline):
    img = Image.new("RGB", (800, 800), (238, 238, 238))
    d = ImageDraw.Draw(img)
    d.polygon([(230, 170), (330, 130), (470, 130), (570, 170), (680, 300), (590, 350), (550, 300),
               (550, 670), (250, 670), (250, 300), (210, 350), (120, 300)], fill=color, outline=outline, width=6)
    d.ellipse((350, 115, 450, 175), fill=(238, 238, 238), outline=outline, width=6)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


SEED_ADMIN = "seed@demo.invalid"  # 只在這支腳本執行期間暫時加入管理員名單


def main():
    config.ADMIN_EMAILS.add(SEED_ADMIN)
    def _admin(request):  # 只存在於這支腳本的行程裡，網站本身沒有這個路徑
        request.session["admin_email"] = SEED_ADMIN
        request.session["mode"] = "admin"
        return JSONResponse({})
    app.router.routes.insert(0, Route("/__seed_admin", _admin))

    with TestClient(app) as admin:
        admin.headers["X-CSRF-Token"] = admin.get("/api/session").json()["csrf"]
        ok(admin.get("/__seed_admin"), "管理員")

        def member_client(mid, code):
            c = TestClient(app)
            c.headers["X-CSRF-Token"] = c.get("/api/session").json()["csrf"]
            ok(c.post("/api/login", json={"member_id": mid, "code": code}), "成員登入")
            return c

        # 比賽日：明天起連續三天（這樣「比賽當天與前一天」才看得到的電話簿功能也能示範）
        start = nt.today_taipei() + timedelta(days=1)
        ok(admin.post("/api/admin/dates", json={"start": start.isoformat(), "end": (start + timedelta(days=2)).isoformat()}), "比賽日")
        dates = sorted(ok(admin.get("/api/admin/overview"), "總覽")["dates"], key=lambda d: d["day"])
        day_ids = [d["id"] for d in dates]

        created = {c["name"]: c for c in ok(admin.post("/api/admin/members/bulk", json={"names": [p[0] for p in PEOPLE]}), "成員")["created"]}
        ids = {n: c["id"] for n, c in created.items()}
        codes = {n: c["code"] for n, c in created.items()}
        for name, role, officer, lodge, trans in PEOPLE:
            if role != "player":
                ok(admin.post(f"/api/admin/members/{ids[name]}/role", json={"role": role}), "身分")
            if officer or lodge or trans:
                ok(admin.post(f"/api/admin/members/{ids[name]}/positions",
                              json={"officer": officer, "lodging_manager": lodge, "transport_manager": trans}), "職位")
        cs = {n: member_client(ids[n], codes[n]) for n in ids}
        for i, n in enumerate(ids, start=1):
            ok(cs[n].put("/api/phonebook/me", json={"phone": f"0900-000-{i:03d}"}), "電話")

        # 住宿：旅館、房型、房間（開放選房後再填出席，住宿負責人會收到「新填寫」通知）
        settings = {"phase": "open", "hotel_name": "示範旅館（虛構）", "hotel_address": "南投縣埔里鎮示範路 100 號（虛構地址）",
                    "hotel_phone": "049-000-0000", "hotel_map_url": "", "lodging_payer_id": ids["王思妤"]}
        ok(admin.put("/api/admin/settings", json=settings), "旅館")
        ok(admin.post("/api/admin/room-types", json={"name": "四人房", "capacity": 4, "price": 4000}), "房型")
        ok(admin.post("/api/admin/room-types", json={"name": "雙人房", "capacity": 2, "price": 2400}), "房型")
        types = {t["name"]: t["id"] for t in ok(admin.get("/api/admin/overview"), "總覽")["room_types"]}
        lodging_days = [d["id"] for d in dates if d.get("lodging", d["id"] != day_ids[-1])]
        for did in lodging_days:
            ok(admin.post("/api/admin/rooms", json={"date_id": did, "room_type_id": types["四人房"], "count": 2}), "房間")
            ok(admin.post("/api/admin/rooms", json={"date_id": did, "room_type_id": types["雙人房"], "count": 1}), "房間")

        special = {  # 和大部分人不一樣的出席選擇，讓各種統計與名單都有內容
            "蔡承恩": {0: ("self", True)},          # 第一晚自己訂
            "吳品妍": {0: ("day_trip", True), 1: ("day_trip", True)},
            "劉子晴": {0: ("group", False)},         # 只住宿不比賽
            "黃柏翰": {2: ("absent", True)},
        }
        # 接送駕駛預設不使用住宿；示範「社長開放她一起住、並幫她付住宿費」
        ok(cs[PRESIDENT].post(f"/api/officers/{ids['周芷涵']}/helper-lodging", json={"enabled": True}), "開放住宿")
        for name in ids:
            entries = []
            for i, d in enumerate(ok(cs[name].get("/api/attendance"), "出席")["dates"]):
                mode, plays = special.get(name, {}).get(i, ("group" if d["lodging"] else "day_trip", True))
                if not d["lodging"] and mode in ("group", "self"):
                    mode = "day_trip"
                entries.append({"date_id": d["id"], "mode": mode, "plays": plays})
            ok(cs[name].put("/api/attendance", json={"entries": entries}), "出席")

        # 選房：大部分人選好，留一兩位還沒選，畫面上才看得到「尚未選房」
        board = ok(cs[PRESIDENT].get("/api/board"), "選房看板")
        order = [PRESIDENT, "陳宥廷", "張家豪", "黃柏翰", "王思妤", "劉子晴", "李建宏", "周芷涵"]
        for d in board["dates"]:
            rooms = [r for r in d.get("rooms", [])]
            if not rooms:
                continue
            for name in order:
                for r in rooms:
                    if cs[name].post(f"/api/rooms/{r['id']}/join").status_code == 200:
                        break
        ok(cs["王思妤"].post("/api/payments/sponsors", json={"sponsor_id": ids[PRESIDENT], "beneficiary_id": ids["周芷涵"],
                                                            "note": "接送駕駛住宿"}), "代付")
        ok(admin.post(f"/api/payments/{ids[PRESIDENT]}", json={"paid": True}), "付款")
        ok(admin.post(f"/api/payments/{ids['陳宥廷']}", json={"paid": True}), "付款")

        # 比賽資訊與球衣
        for did, (opp, jersey, kickoff, assemble) in zip(day_ids, MATCHES):
            ok(admin.put(f"/api/notices/matches/{did}", json={"matches": [
                {"opponent": opp, "jersey": jersey, "kickoff": kickoff, "assemble": assemble}]}), "比賽資訊")
        for kind, color, line in (("dark", (160, 28, 40), (90, 10, 20)), ("light", (250, 250, 250), (120, 120, 120))):
            ok(admin.put(f"/api/notices/jersey/{kind}", content=shirt(color, line), headers={"Content-Type": "image/png"}), "球衣")

        # 交通：三台車（社長、交通負責人、接送駕駛），路段依大家實際需要的設定
        ok(admin.put("/api/transport/manage/settings", json={"origin_name": "學校", "transport_locked": False,
                                                              "bus_enabled": False, "fare_long": 150, "fare_short": 50}), "交通設定")
        drivers = [PRESIDENT, "張家豪", "周芷涵"]
        for name in drivers:
            ok(admin.post("/api/transport/manage/cars", json={"driver_id": ids[name], "seats": 3}), "車輛")
        cars = {c["driver"]: c for c in ok(admin.get("/api/transport/manage/overview"), "交通總覽")["cars"]}
        # 每個人自己需要的路段（住宿的人、當日來回、只住宿不比賽的人需要的路段都不同）
        need_of = {}
        for name in ids:
            view = cs[name].get("/api/transport")
            if view.status_code == 200:
                need_of[name] = [{"date_id": d["id"], "leg": leg["leg"]}
                                 for d in view.json()["dates"] for leg in d["legs"] if leg.get("needed")]
        needed = []
        for legs in need_of.values():
            needed += [x for x in legs if x not in needed]
        # 社長、交通負責人只開自己也要去的路段；其他人需要、但他們不走的路段交給接送駕駛
        own = need_of[PRESIDENT] + [x for x in need_of["張家豪"] if x not in need_of[PRESIDENT]]
        car_legs = {PRESIDENT: need_of[PRESIDENT], "張家豪": need_of["張家豪"],
                    "周芷涵": [x for x in needed if x not in own] + needed[:1]}
        for name in drivers:
            ok(admin.put(f"/api/transport/manage/cars/{cars[name]['id']}", json={"seats": 3, "legs": car_legs[name]}), "路段")
        riders = ["陳宥廷", "黃柏翰", "王思妤", "劉子晴", "李建宏", "蔡承恩"]
        for i, name in enumerate(riders):
            for leg in need_of.get(name, []):
                for d in (drivers[i % 2], drivers[(i + 1) % 2], drivers[2]):  # 第一台滿了就換下一台
                    r = cs[name].put("/api/transport/choice", json={**leg, "kind": "car", "car_id": cars[d]["id"]})
                    if r.status_code == 200:
                        break
        first = need_of[PRESIDENT][0]
        ok(cs[PRESIDENT].put("/api/transport/my-car/meet", json={**first, "time": "07:30", "place": "學校大門口（示範）",
                                                                  "map_url": "", "campus": "out"}), "集合")
        first_tm = need_of["張家豪"][0]  # 交通負責人的車：在校內集合（示範校內／校外的差別）
        ok(cs["張家豪"].put("/api/transport/my-car/meet", json={**first_tm, "time": "07:20", "place": "宿舍區停車場（示範）",
                                                               "map_url": "", "campus": "in"}), "集合")
        ok(cs[PRESIDENT].post("/api/transport/my-car/meet/notify", json=first), "集合通知")
        ok(cs["吳品妍"].post("/api/transport/driver-apply", json={"seats": 2, "note": "第一天可以幫忙載人"}), "開車申請")

        # 通知：公告、給駕駛、回覆與反應
        ok(cs[PRESIDENT].post("/api/messages", json={"audience": "all", "body": "【示範】大家好，這週末的比賽請記得帶兩套球衣與學生證。"}), "公告")
        ok(cs["張家豪"].post("/api/messages", json={"audience": "drivers", "body": "【示範】各位駕駛：出發前一晚請確認油量，集合時間請提早 10 分鐘。"}), "駕駛通知")
        notice = next(m for m in ok(cs["黃柏翰"].get("/api/messages"), "收件匣")["messages"] if "兩套球衣" in m["body"])
        ok(cs["黃柏翰"].post(f"/api/messages/{notice['id']}/reply", json={"body": "收到！請問學生證要帶正本嗎？"}), "回覆")
        cs["劉子晴"].post(f"/api/messages/{notice['id']}/react", json={"kind": "ok"})

    print("示範資料已建立：", DB_FILE)
    print(f"比賽日：{start} 起連續三天")
    print("成員個人碼（虛構帳號，可用來示範個人碼登入）：")
    for name, role, officer, lodge, trans in PEOPLE:
        label = "、".join(x for x in [{"president": "社長", "vice_president": "副社長"}.get(officer, ""),
                                      "住宿負責人" if lodge else "", "交通負責人" if trans else "",
                                      {"coach": "教練", "helper": "接送駕駛"}.get(role, "")] if x) or "球員"
        print(f"  {name:<6}{label:<10}{codes[name]}")


if __name__ == "__main__":
    main()
