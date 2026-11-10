"""交通的商業規則：依出席資料算出每個人每天需要哪幾段交通、可選的方式、費用。

四段交通（每人每天依出席自動決定需要哪幾段）：
- to_venue          出發地 → 場地：當天有去，且前一晚沒有住宿
- lodging_to_venue  住宿處 → 場地：當天有去，且前一晚有住宿（一起訂或自己訂）
- to_lodging        場地 → 住宿處：當晚有住宿
- to_home           場地 → 出發地：當天有去，且當晚沒有住宿
"""
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import notify as nt
from . import services as sv
from .db import (lodging_member_filter, LEGS, SHORT_LEGS, CarMeet, Attendance, Car, CarLeg, Member, MinibusDay, MinibusLeg,
                 TransportChoice)

STAY_MODES = ("group", "self")
ATTEND_MODES = ("group", "self", "day_trip")


def leg_labels(origin: str) -> dict[str, dict]:
    return {
        "origin_to_lodging": {"zh": f"{origin} → 住宿處", "en": "Origin → Lodging"},
        "to_venue": {"zh": f"{origin} → 比賽場地", "en": "Origin → Venue"},
        "lodging_to_venue": {"zh": "住宿處 → 比賽場地", "en": "Lodging → Venue"},
        "to_lodging": {"zh": "比賽場地 → 住宿處", "en": "Venue → Lodging"},
        "to_home": {"zh": f"比賽場地 → {origin}", "en": "Venue → Origin"},
        "lodging_to_origin": {"zh": f"住宿處 → {origin}", "en": "Lodging → Origin"},
    }


def required_legs(db: Session) -> dict[int, dict[int, list[str]]]:
    """{member_id: {date_id: [需要的段]}}；沒去或沒填寫的日期不需要交通。"""
    ds = sv.dates(db)
    lodging = sv.lodging_ids(ds)
    by_day = {d.day: d.id for d in ds}
    prev = {d.id: by_day.get(d.day - timedelta(days=1)) for d in ds}
    rows = list(db.scalars(select(Attendance)))
    att = {(a.member_id, a.date_id): a.mode for a in rows}
    plays = {(a.member_id, a.date_id): a.plays for a in rows}
    out: dict[int, dict[int, list[str]]] = {}
    for mid in db.scalars(select(Member.id)):
        per = {}
        for d in ds:
            mode = att.get((mid, d.id))
            p = prev[d.id]
            stayed_prev = p is not None and p in lodging and att.get((mid, p)) in STAY_MODES
            if mode not in ATTEND_MODES:
                # 前一晚有住、今天沒去比賽：從住宿處直接回出發地
                per[d.id] = ["lodging_to_origin"] if mode == "absent" and stayed_prev else []
                continue
            stays = d.id in lodging and mode in STAY_MODES
            if not plays.get((mid, d.id), True):
                # 只住宿、不去比賽：前一晚沒住的人要從出發地直接到住宿處；已經住著就不需要交通
                per[d.id] = [] if stayed_prev else ["origin_to_lodging"]
                continue
            legs = ["lodging_to_venue" if stayed_prev else "to_venue"]
            legs.append("to_lodging" if stays else "to_home")
            per[d.id] = [leg for leg in LEGS if leg in legs]  # 依固定順序排列
        out[mid] = per
    return out


def not_going_names(db: Session, date_id: int) -> list[str]:
    """當天沒有去比賽的人（沒去、只住宿、未填寫）。"""
    rows = {a.member_id: a for a in db.scalars(select(Attendance).where(Attendance.date_id == date_id))}
    out = []
    for m in db.scalars(select(Member).where(lodging_member_filter()).order_by(Member.name)):
        a = rows.get(m.id)
        if a is None or a.mode not in ATTEND_MODES or not a.plays:
            out.append(m.name)
    return out


def plays_on(db: Session, member_id: int, date_id: int) -> bool:
    a = db.scalar(select(Attendance).where(Attendance.member_id == member_id, Attendance.date_id == date_id))
    return bool(a and a.mode in ATTEND_MODES and a.plays)


def players_count(db: Session, date_id: int) -> dict:
    """當天出賽球員人數：有去比賽，且身分是球員（不含教練、領隊、只住宿的人）。"""
    roles = dict(db.execute(select(Member.id, Member.role)).all())
    players = staff = 0
    staff_roles: list[str] = []
    for a in db.scalars(select(Attendance).where(Attendance.date_id == date_id)):
        if a.mode in ATTEND_MODES and a.plays:
            if roles.get(a.member_id) == "player":
                players += 1
            else:
                staff += 1
                staff_roles.append(roles.get(a.member_id, ""))
    # staff_roles：非球員各自的身分，讓畫面分開顯示教練、領隊、隨行人員
    return {"players": players, "staff": staff, "staff_roles": staff_roles}


def availability(db: Session):
    bus_legs = {(b.date_id, b.leg) for b in db.scalars(select(MinibusLeg))}
    car_legs = {(c.car_id, c.date_id, c.leg) for c in db.scalars(select(CarLeg))}
    return bus_legs, car_legs


def valid_choices(db: Session) -> list[TransportChoice]:
    """只留下仍然有效的選擇（出席變動、車輛或小巴取消後，舊選擇自動失效）。"""
    req = required_legs(db)
    bus_legs, car_legs = availability(db)
    bus_on = sv.settings(db).bus_enabled
    cars = {c.id: c for c in db.scalars(select(Car))}
    ok = []
    for c in db.scalars(select(TransportChoice)):
        if c.leg not in req.get(c.member_id, {}).get(c.date_id, []):
            continue
        if c.kind == "minibus" and (not bus_on or (c.date_id, c.leg) not in bus_legs):
            continue
        if c.kind in ("car", "drive"):
            car = cars.get(c.car_id)
            if car is None or (c.car_id, c.date_id, c.leg) not in car_legs:
                continue
            if c.kind == "drive" and car.driver_id != c.member_id:
                continue
            if c.kind == "car" and car.driver_id == c.member_id:
                continue
        ok.append(c)
    return ok


def prune(db: Session):
    """刪除已失效的選擇，避免占用車位或小巴名額；並通知受影響的駕駛與乘客。"""
    keep = {c.id for c in valid_choices(db)}
    stale = [c for c in db.scalars(select(TransportChoice)) if c.id not in keep]
    if not stale:
        return
    req = required_legs(db)
    labels = leg_labels(sv.settings(db).origin_name)
    names = dict(db.execute(select(Member.id, Member.name)).all())
    for c in stale:
        where = f"{nt.day_text(db, c.date_id)} {labels[c.leg]['zh']}" if c.leg in labels else nt.day_text(db, c.date_id)
        still_needed = c.leg in req.get(c.member_id, {}).get(c.date_id, [])
        if c.kind == "car":
            driver = nt.driver_of(db, c.car_id)
            if driver and driver != c.member_id:
                reason = "車輛路段取消" if still_needed else "出席變更"
                nt.send(db, driver, f"【搭車變更】{names.get(c.member_id, '?')} 在 {where} 不再搭你的車（{reason}）。", as_role="駕駛")
        # 這段還需要交通、卻因為車輛或小巴取消而失效：提醒乘客重新選擇
        if still_needed and c.kind in ("car", "minibus"):
            nt.send(db, c.member_id, f"【交通】你在 {where} 原本的交通方式已取消，請到交通頁重新選擇。 "
                                     f"Your transport for {where} was cancelled. Please choose again.",
                    as_role="乘客" if c.kind == "car" else "小巴乘客")
    db.execute(delete(TransportChoice).where(TransportChoice.id.in_([c.id for c in stale])))


def bus_fees(db: Session, choices: list[TransportChoice]) -> dict[int, dict]:
    """小巴費：每天的價格 ÷ 當天搭小巴的人數（不論搭幾段，一天算一次）。"""
    prices = {b.date_id: b.price for b in db.scalars(select(MinibusDay))}
    days = {d.id: d.day.isoformat() for d in sv.dates(db)}
    riders: dict[int, set[int]] = {}
    for c in choices:
        if c.kind == "minibus":
            riders.setdefault(c.date_id, set()).add(c.member_id)
    out: dict[int, dict] = {}
    for did, members in riders.items():
        share = sv.share_of(prices.get(did, 0), len(members))
        for mid in members:
            e = out.setdefault(mid, {"total": 0, "days": []})
            e["days"].append({"day": days.get(did, ""), "share": share, "riders": len(members)})
            e["total"] += share
    for e in out.values():
        e["days"].sort(key=lambda x: x["day"])
    return out


def fare_for(st, leg: str) -> int:
    """車資依路段遠近：住宿處 ↔ 場地為近程，其餘（出發地相關）為遠程。所有駕駛同一價格。"""
    return st.fare_short if leg in SHORT_LEGS else st.fare_long


def car_debts(db: Session, choices: list[TransportChoice]) -> list[dict]:
    """汽車費：每位乘客每搭一趟付固定車資給駕駛。回傳 (乘客, 駕駛) 的彙總。"""
    cars = {c.id: c for c in db.scalars(select(Car))}
    days = {d.id: d.day.isoformat() for d in sv.dates(db)}
    st = sv.settings(db)
    agg: dict[tuple[int, int], dict] = {}
    for c in choices:
        if c.kind != "car":
            continue
        car = cars[c.car_id]
        e = agg.setdefault((c.member_id, car.driver_id),
                           {"debtor_id": c.member_id, "driver_id": car.driver_id, "total": 0, "rides": []})
        fare = fare_for(st, c.leg)
        e["rides"].append({"day": days.get(c.date_id, ""), "leg": c.leg, "fare": fare})
        e["total"] += fare
    for e in agg.values():
        e["rides"].sort(key=lambda r: (r["day"], LEGS.index(r["leg"])))
    return list(agg.values())


# ---- 駕駛：預設自己開車、集合資訊 ----
MEET_LEGS = ("origin_to_lodging", "to_venue", "lodging_to_venue")  # 可以設定集合時間地點的出發路段
ORIGIN_LEGS = ("origin_to_lodging", "to_venue")  # 從學校（出發地）出發的路段：可以標示集合在校內或校外（17.7.2）


def set_drive(db: Session, member_id: int, date_id: int, leg: str, car_id: int) -> str | None:
    """把駕駛這一段設成「自己開車」，回傳原本的選擇種類（沒有則 None）。"""
    current = db.scalar(select(TransportChoice).where(
        TransportChoice.member_id == member_id, TransportChoice.date_id == date_id, TransportChoice.leg == leg))
    before = current.kind if current else None
    if current:
        current.kind, current.car_id = "drive", car_id
    else:
        db.add(TransportChoice(member_id=member_id, date_id=date_id, leg=leg, kind="drive", car_id=car_id))
    return before


def ensure_driver_defaults(db: Session, member_id: int, force_legs: set | None = None):
    """駕駛需要的路段，只要自己的車有開放，就預設「自己開車」。
    force_legs：剛新增的路段，即使原本選了別的也改成自己開車；其他路段只補沒選的。"""
    car = db.scalar(select(Car).where(Car.driver_id == member_id))
    if car is None:
        return
    need = required_legs(db).get(member_id, {})
    open_legs = {(d, l) for (c, d, l) in availability(db)[1] if c == car.id}
    for did, legs in need.items():
        for leg in legs:
            if (did, leg) not in open_legs:
                continue
            current = db.scalar(select(TransportChoice).where(
                TransportChoice.member_id == member_id, TransportChoice.date_id == did, TransportChoice.leg == leg))
            if current is None or (force_legs and (did, leg) in force_legs and current.kind != "drive"):
                set_drive(db, member_id, did, leg, car.id)
    db.flush()


def meets_of(db: Session, car_id: int | None = None) -> dict[tuple, dict]:
    """{(car_id, date_id, leg): {"time", "place"}}"""
    q = select(CarMeet)
    if car_id is not None:
        q = q.where(CarMeet.car_id == car_id)
    return {(m.car_id, m.date_id, m.leg): {"time": m.time, "place": m.place, "map_url": m.map_url, "campus": m.campus}
            for m in db.scalars(q)}
