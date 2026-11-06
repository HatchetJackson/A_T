"""交通 API。

成員：查看自己需要的交通段、選擇交通方式、查看自己的交通費。
管理員與檢視者（/api/transport/manage/*）：設定出發地名稱、小巴、車輛與可搭乘時段、
代任何人修改交通方式、管理小巴費付款、查看所有汽車費。
所有權限都在後端檢查。
"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import history as hs
from . import notify as nt
from . import services as sv
from . import transport as tp
from .db import (LEGS, Car, CarLeg, CompetitionDate, Member, MinibusDay,
                 MinibusLeg, TransportChoice, get_db)
from .schemas import (BusPaidUpdate, CarCreate, CarUpdate, ManagedChoice, MyCarUpdate,
                      MinibusUpdate, TransportChoiceIn, TransportSettings)
from .security import current_member, current_transport_manager, perms_of

router = APIRouter(prefix="/api/transport")
manage = APIRouter(prefix="/api/transport/manage", dependencies=[Depends(current_transport_manager)])

KIND_ZH = {"minibus": "小巴", "car": "搭車", "self": "自行前往", "drive": "自己開車"}


def _names(db: Session) -> dict[int, str]:
    return dict(db.execute(select(Member.id, Member.name)).all())


def build_view(db: Session, member: Member) -> dict:
    """某位成員的交通頁資料：每天需要的段、可選方式、各段名單、自己的費用。"""
    s = sv.settings(db)
    names = _names(db)
    req = tp.required_legs(db)
    mine_req = req.get(member.id, {})
    choices = tp.valid_choices(db)
    bus_days = {b.date_id: b for b in db.scalars(select(MinibusDay))}
    bus_legs, car_legs = tp.availability(db)
    cars = {c.id: c for c in db.scalars(select(Car))}
    my_car = next((c for c in cars.values() if c.driver_id == member.id), None)
    dates_by_id = {d.id: d.day.isoformat() for d in sv.dates(db)}

    # 每段的使用狀況
    used_bus: dict[tuple, list] = {}
    used_car: dict[tuple, list] = {}
    by_leg: dict[tuple, dict] = {}
    my_choice: dict[tuple, TransportChoice] = {}
    for c in choices:
        key = (c.date_id, c.leg)
        bucket = by_leg.setdefault(key, {"minibus": [], "self": [], "cars": {}})
        if c.kind == "minibus":
            used_bus.setdefault(key, []).append(c.member_id)
            bucket["minibus"].append(names[c.member_id])
        elif c.kind == "self":
            bucket["self"].append(names[c.member_id])
        elif c.kind == "car":
            used_car.setdefault((c.car_id,) + key, []).append(c.member_id)
            bucket["cars"].setdefault(c.car_id, []).append(names[c.member_id])
        if c.member_id == member.id:
            my_choice[key] = c

    bus_riders_day: dict[int, set] = {}
    for c in choices:
        if c.kind == "minibus":
            bus_riders_day.setdefault(c.date_id, set()).add(c.member_id)

    days = []
    for d in sv.dates(db):
        legs_needed = mine_req.get(d.id, [])
        # 當天沒有去的人名單（含未填寫），方便大家互相確認
        not_going = tp.not_going_names(db, d.id)
        day = {"id": d.id, "day": d.day.isoformat(), "attending": tp.plays_on(db, member.id, d.id),
               "needs_transport": bool(legs_needed),
               "not_going": not_going, "legs": [], **tp.players_count(db, d.id)}
        for leg in LEGS:
            key = (d.id, leg)
            riders_all = [m for m, per in req.items() if leg in per.get(d.id, [])]
            if leg not in legs_needed and not riders_all:
                continue
            options = []
            if s.bus_enabled and key in bus_legs:
                b = bus_days.get(d.id)
                used = len(used_bus.get(key, []))
                riders = bus_riders_day.get(d.id, set())
                est = len(riders) if member.id in riders else len(riders) + 1
                options.append({"kind": "minibus", "price_day": b.price if b else 0,
                                "capacity": b.capacity if b else 0, "used": used,
                                "share_est": sv.share_of(b.price if b else 0, est)})
            for car in cars.values():
                if (car.id, d.id, leg) not in car_legs:
                    continue
                if car.driver_id == member.id:
                    options.append({"kind": "drive", "car_id": car.id, "seats": car.seats})
                    continue
                used = len(used_car.get((car.id,) + key, []))
                options.append({"kind": "car", "car_id": car.id, "driver": names[car.driver_id],
                                "seats": car.seats, "used": used, "fare": tp.fare_for(s, leg)})
            options.append({"kind": "self"})
            bucket = by_leg.get(key, {"minibus": [], "self": [], "cars": {}})
            chosen = {m for m in riders_all if (m, d.id, leg) in
                      {(c.member_id, c.date_id, c.leg) for c in choices}}
            drivers = [names[c.member_id] for c in choices if c.kind == "drive" and (c.date_id, c.leg) == key]
            summary = {
                "minibus": sorted(bucket["minibus"]),
                "self": sorted(bucket["self"]),
                "drive": sorted(drivers),
                "cars": [{"car_id": cid, "driver": names[cars[cid].driver_id],
                          "seats": cars[cid].seats, "passengers": sorted(p)}
                         for cid, p in bucket["cars"].items()],
                "undecided": sorted(names[m] for m in riders_all if m not in chosen),
            }
            c = my_choice.get(key)
            day["legs"].append({
                "leg": leg, "needed": leg in legs_needed,
                "choice": {"kind": c.kind, "car_id": c.car_id} if c else None,
                "options": options if leg in legs_needed else [],
                "summary": summary,
            })
        days.append(day)

    bus = tp.bus_fees(db, choices).get(member.id, {"total": 0, "days": []})
    debts = tp.car_debts(db, choices)
    owe = [{"driver": names[e["driver_id"]], "total": e["total"], "rides": e["rides"]}
           for e in debts if e["debtor_id"] == member.id]
    receive = [{"debtor": names[e["debtor_id"]], "total": e["total"], "rides": e["rides"]}
               for e in debts if e["driver_id"] == member.id]
    # 駕駛的開車行程：管理員開放的每一段（不論駕駛本人當天有沒有去比賽）
    my_drives = []
    if my_car:
        for (cid, did, leg) in sorted(car_legs, key=lambda x: (dates_by_id[x[1]], LEGS.index(x[2]))):
            if cid != my_car.id:
                continue
            passengers = sorted(names[c.member_id] for c in choices
                                if c.kind == "car" and c.car_id == cid and c.date_id == did and c.leg == leg)
            my_drives.append({"date_id": did, "day": dates_by_id[did], "leg": leg, "passengers": passengers})
    return {
        "member": {"id": member.id, "name": member.name, "role": member.role},
        "bus_enabled": s.bus_enabled,
        "my_drives": my_drives,
        "origin": s.origin_name,
        "locked": s.transport_locked,
        "labels": tp.leg_labels(s.origin_name),
        "my_car": {"id": my_car.id, "seats": my_car.seats} if my_car else None,
        "fares": {"long": s.fare_long, "short": s.fare_short},
        "dates": days,
        "costs": {
            "bus": {**bus, "payer": names.get(s.bus_payer_id) if s.bus_payer_id else None,
                    "paid": member.bus_paid, "paid_amount": member.bus_paid_amount,
                    "changed": member.bus_paid and member.bus_paid_amount != bus["total"]},
            "car_owe": owe,
            "car_receive": receive,
            "receive_total": sum(e["total"] for e in receive),
        },
    }


def choice_text(db: Session, c: TransportChoice | None) -> str:
    if c is None:
        return "未選擇"
    if c.kind == "car":
        car = db.get(Car, c.car_id) if c.car_id else None
        driver = db.get(Member, car.driver_id).name if car else "?"
        return f"搭 {driver} 的車"
    return hs.KIND_ZH.get(c.kind, c.kind)


def log_choice(db: Session, member_id: int, date_id: int, leg: str, before: str, actor: str,
               before_kind: str | None = None, before_car: int | None = None):
    """寫入變更紀錄，並通知相關的人：原本／新的駕駛、檢視者（小巴變動）。"""
    after = db.scalar(select(TransportChoice).where(
        TransportChoice.member_id == member_id, TransportChoice.date_id == date_id, TransportChoice.leg == leg))
    label = tp.leg_labels(sv.settings(db).origin_name)[leg]["zh"]
    member = db.get(Member, member_id)
    after_text = choice_text(db, after)
    hs.log(db, member, "transport", date_id, before, after_text, actor, item=label)
    after_kind = after.kind if after else None
    after_car = after.car_id if after else None
    where = f"{nt.day_text(db, date_id)} {label}"
    if before_kind == "car" and (after_kind != "car" or after_car != before_car):
        d = nt.driver_of(db, before_car)
        if d:
            nt.send(db, d, f"【搭車變更】{member.name} 不再搭你的車：{where}（改為 {after_text}）。")
    if after_kind == "car" and (before_kind != "car" or before_car != after_car):
        d = nt.driver_of(db, after_car)
        if d:
            nt.send(db, d, f"【搭車】{member.name} 選擇搭你的車：{where}。")
    if (before_kind == "minibus") != (after_kind == "minibus"):
        nt.to_managers(db, "transport", f"【小巴】{member.name} {'加入' if after_kind == 'minibus' else '退出'}小巴：{where}。")


def apply_choice(db: Session, member_id: int, date_id: int, leg: str, kind: str, car_id: int | None,
                 actor: str = ""):
    """寫入一筆交通選擇；成員與管理者共用同一套檢查，並寫入變更紀錄。"""
    if leg not in tp.required_legs(db).get(member_id, {}).get(date_id, []):
        raise HTTPException(status_code=422, detail="這一段不需要交通（請先確認出席資料） / This leg is not needed")
    current = db.scalar(select(TransportChoice).where(
        TransportChoice.member_id == member_id, TransportChoice.date_id == date_id, TransportChoice.leg == leg))
    before = choice_text(db, current)
    before_kind = current.kind if current else None
    before_car = current.car_id if current else None
    if kind == "minibus":
        if not sv.settings(db).bus_enabled:
            raise HTTPException(status_code=422, detail="這次沒有小巴 / No minibus this time")
        if db.scalar(select(MinibusLeg).where(MinibusLeg.date_id == date_id, MinibusLeg.leg == leg)) is None:
            raise HTTPException(status_code=422, detail="這一段沒有小巴 / No minibus for this leg")
        # 鎖住當天的小巴設定，避免同時搶最後名額
        bus = db.scalar(select(MinibusDay).where(MinibusDay.date_id == date_id).with_for_update())
        if bus and bus.capacity:
            used = db.scalar(select(func.count()).select_from(TransportChoice).where(
                TransportChoice.date_id == date_id, TransportChoice.leg == leg,
                TransportChoice.kind == "minibus", TransportChoice.member_id != member_id))
            if used >= bus.capacity:
                raise HTTPException(status_code=409, detail="小巴這一段已滿 / Minibus is full")
        car_id = None
    elif kind in ("car", "drive"):
        car = db.scalar(select(Car).where(Car.id == car_id).with_for_update()) if car_id else None
        if car is None or db.scalar(select(CarLeg).where(
                CarLeg.car_id == car.id, CarLeg.date_id == date_id, CarLeg.leg == leg)) is None:
            raise HTTPException(status_code=422, detail="這台車這一段不開放搭乘 / This car is not available")
        if kind == "drive" and car.driver_id != member_id:
            raise HTTPException(status_code=403, detail="只有駕駛本人可以選自己開車 / Only the driver can drive")
        if kind == "car":
            if car.driver_id == member_id:
                raise HTTPException(status_code=422, detail="請選「自己開車」 / Choose Drive myself")
            used = db.scalar(select(func.count()).select_from(TransportChoice).where(
                TransportChoice.car_id == car.id, TransportChoice.date_id == date_id,
                TransportChoice.leg == leg, TransportChoice.kind == "car",
                TransportChoice.member_id != member_id))
            if used >= car.seats:
                raise HTTPException(status_code=409, detail="這台車已滿 / This car is full")
    else:
        car_id = None
    if current:
        current.kind, current.car_id = kind, car_id
    else:
        db.add(TransportChoice(member_id=member_id, date_id=date_id, leg=leg, kind=kind, car_id=car_id))
    db.flush()
    log_choice(db, member_id, date_id, leg, before, actor, before_kind, before_car)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="選擇衝突，請重新整理 / Conflict, please refresh")


# ---------- 成員 ----------
@router.get("")
def my_transport(member: Member = Depends(current_member), db: Session = Depends(get_db)):
    view = build_view(db, member)
    view["perms"] = sorted(perms_of(member))
    return view


@router.put("/choice")
def choose(body: TransportChoiceIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    if sv.settings(db).transport_locked:
        raise HTTPException(status_code=409, detail="交通已鎖定，請聯絡負責人 / Transport is locked")
    apply_choice(db, member.id, body.date_id, body.leg, body.kind, body.car_id, actor=member.name)
    return {"ok": True}


@router.put("/my-car")
def update_my_car(body: MyCarUpdate, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    """駕駛自己設定可載人數與可搭乘的路段。車資只能由檢視者或管理員設定。"""
    if sv.settings(db).transport_locked:
        raise HTTPException(status_code=409, detail="交通已鎖定，請聯絡負責人 / Transport is locked")
    car = db.scalar(select(Car).where(Car.driver_id == member.id).with_for_update())
    if car is None:
        raise HTTPException(status_code=403, detail="你不是駕駛，請先請負責人設定 / You are not set up as a driver")
    valid_dates = {d.id for d in sv.dates(db)}
    wanted = {(x.date_id, x.leg) for x in body.legs if x.date_id in valid_dates}
    names = _names(db)
    labels = tp.leg_labels(sv.settings(db).origin_name)
    days = {d.id: d.day for d in sv.dates(db)}
    # 已經有乘客的路段不能自己取消，人數也不能少於目前乘客數（請先和乘客協調或請負責人處理）
    riders: dict[tuple, int] = {}
    for c in tp.valid_choices(db):
        if c.kind == "car" and c.car_id == car.id:
            riders[(c.date_id, c.leg)] = riders.get((c.date_id, c.leg), 0) + 1
    for key, n in riders.items():
        where = f"{days[key[0]].month}/{days[key[0]].day} {labels[key[1]]['zh']}"
        if key not in wanted:
            raise HTTPException(status_code=409, detail=f"{where} 已有 {n} 位乘客，不能取消這一段 / This leg already has passengers")
        if n > body.seats:
            raise HTTPException(status_code=409, detail=f"{where} 已有 {n} 位乘客，人數不能少於 {n} / Seats cannot be fewer than passengers")
    car.seats = body.seats
    db.execute(delete(CarLeg).where(CarLeg.car_id == car.id))
    for did, leg in wanted:
        db.add(CarLeg(car_id=car.id, date_id=did, leg=leg))
    db.flush()
    tp.prune(db)  # 駕駛本人取消的路段，他自己的「自己開車」選擇也一併清除
    db.commit()
    return {"ok": True}


@router.delete("/choice")
def clear_choice(date_id: int, leg: str, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    if sv.settings(db).transport_locked:
        raise HTTPException(status_code=409, detail="交通已鎖定，請聯絡負責人 / Transport is locked")
    if leg not in LEGS:
        raise HTTPException(status_code=422, detail="路段不正確 / Invalid leg")
    current = db.scalar(select(TransportChoice).where(TransportChoice.member_id == member.id,
                                                      TransportChoice.date_id == date_id, TransportChoice.leg == leg))
    before = choice_text(db, current)
    bk, bc = (current.kind, current.car_id) if current else (None, None)
    db.execute(delete(TransportChoice).where(TransportChoice.member_id == member.id,
                                             TransportChoice.date_id == date_id, TransportChoice.leg == leg))
    db.flush()
    log_choice(db, member.id, date_id, leg, before, member.name, bk, bc)
    db.commit()
    return {"ok": True}


# ---------- 管理員與檢視者 ----------
@manage.get("/overview")
def overview(db: Session = Depends(get_db)):
    s = sv.settings(db)
    names = _names(db)
    choices = tp.valid_choices(db)
    req = tp.required_legs(db)
    chosen = {(c.member_id, c.date_id, c.leg) for c in choices}
    bus_days = {b.date_id: b for b in db.scalars(select(MinibusDay))}
    bus_legs, car_legs = tp.availability(db)
    members = list(db.scalars(select(Member).order_by(Member.name)))
    dates = []
    for d in sv.dates(db):
        b = bus_days.get(d.id)
        undecided = sorted(names[m] for m, per in req.items()
                           for leg in per.get(d.id, []) if (m, d.id, leg) not in chosen)
        dates.append({"id": d.id, "day": d.day.isoformat(), **tp.players_count(db, d.id),
                      "minibus": {"price": b.price if b else 0, "capacity": b.capacity if b else 0,
                                  "legs": [leg for leg in LEGS if (d.id, leg) in bus_legs]},
                      "undecided": sorted(set(undecided))})
    cars = [{"id": c.id, "driver_id": c.driver_id, "driver": names[c.driver_id], "seats": c.seats,
             "legs": [{"date_id": dl, "leg": lg} for (cid, dl, lg) in sorted(car_legs) if cid == c.id]}
            for c in db.scalars(select(Car).order_by(Car.id))]
    bus = tp.bus_fees(db, choices)
    bus_rows = [{"member_id": m.id, "name": m.name, **bus.get(m.id, {"total": 0, "days": []}),
                 "paid": m.bus_paid, "paid_amount": m.bus_paid_amount,
                 "changed": m.bus_paid and m.bus_paid_amount != bus.get(m.id, {"total": 0})["total"]}
                for m in members]
    debts = tp.car_debts(db, choices)
    drivers = {}
    for e in debts:
        dv = drivers.setdefault(e["driver_id"], {"driver": names[e["driver_id"]], "total": 0, "debtors": []})
        dv["debtors"].append({"debtor": names[e["debtor_id"]], "total": e["total"], "rides": e["rides"]})
        dv["total"] += e["total"]
    return {
        "settings": {"origin_name": s.origin_name, "transport_locked": s.transport_locked,
                     "bus_payer_id": s.bus_payer_id, "bus_enabled": s.bus_enabled,
                     "fare_long": s.fare_long, "fare_short": s.fare_short},
        "labels": tp.leg_labels(s.origin_name),
        "legs": list(LEGS),
        "members": [{"id": m.id, "name": m.name, "role": m.role,
                     "can_pay_bus": "transport" in perms_of(m)} for m in members],
        "dates": dates,
        "cars": cars,
        "bus_payments": {"rows": bus_rows, "payer": names.get(s.bus_payer_id) if s.bus_payer_id else None,
                         "grand_total": sum(r["total"] for r in bus_rows),
                         "paid_total": sum(r["paid_amount"] for r in bus_rows if r["paid"])},
        "car_debts": list(drivers.values()),
    }


@manage.get("/member/{member_id}")
def member_view(member_id: int, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    return build_view(db, m)


@manage.put("/choice")
def manage_choice(body: ManagedChoice, request: Request, db: Session = Depends(get_db)):
    if db.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    actor = hs.actor_of(request, db) + "（代改）"
    if body.kind is None:
        current = db.scalar(select(TransportChoice).where(TransportChoice.member_id == body.member_id,
                                                          TransportChoice.date_id == body.date_id,
                                                          TransportChoice.leg == body.leg))
        before = choice_text(db, current)
        bk, bc = (current.kind, current.car_id) if current else (None, None)
        db.execute(delete(TransportChoice).where(TransportChoice.member_id == body.member_id,
                                                 TransportChoice.date_id == body.date_id,
                                                 TransportChoice.leg == body.leg))
        db.flush()
        log_choice(db, body.member_id, body.date_id, body.leg, before, actor, bk, bc)
        db.commit()
        return {"ok": True}
    apply_choice(db, body.member_id, body.date_id, body.leg, body.kind, body.car_id, actor=actor)
    return {"ok": True}


@manage.put("/settings")
def update_settings(body: TransportSettings, db: Session = Depends(get_db)):
    s = sv.settings(db)
    if body.bus_payer_id is not None:
        payer = db.get(Member, body.bus_payer_id)
        if payer is None or "transport" not in perms_of(payer):
            raise HTTPException(status_code=422, detail="代墊人必須是交通負責人或社長、副社長")
    s.origin_name, s.transport_locked, s.bus_payer_id = body.origin_name, body.transport_locked, body.bus_payer_id
    s.bus_enabled = body.bus_enabled
    if body.fare_long is not None:
        s.fare_long = body.fare_long
    if body.fare_short is not None:
        s.fare_short = body.fare_short
    db.flush()
    tp.prune(db)  # 關閉小巴後，原本選小巴的人變回未選擇
    db.commit()
    return {"ok": True}


@manage.put("/minibus/{date_id}")
def update_minibus(date_id: int, body: MinibusUpdate, db: Session = Depends(get_db)):
    if db.get(CompetitionDate, date_id) is None:
        raise HTTPException(status_code=404, detail="找不到日期")
    b = db.get(MinibusDay, date_id) or MinibusDay(date_id=date_id)
    b.price, b.capacity = body.price, body.capacity
    db.add(b)
    db.execute(delete(MinibusLeg).where(MinibusLeg.date_id == date_id))
    for leg in set(body.legs):
        db.add(MinibusLeg(date_id=date_id, leg=leg))
    db.flush()
    tp.prune(db)  # 取消的段，原本選小巴的人自動變回「未選擇」
    db.commit()
    return {"ok": True}


@manage.post("/cars")
def add_car(body: CarCreate, db: Session = Depends(get_db)):
    if db.get(Member, body.driver_id) is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    db.add(Car(driver_id=body.driver_id, seats=body.seats))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="這位成員已經設定為駕駛")
    return {"ok": True}


@manage.put("/cars/{car_id}")
def update_car(car_id: int, body: CarUpdate, db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if car is None:
        raise HTTPException(status_code=404, detail="找不到車輛")
    valid_dates = {d.id for d in sv.dates(db)}
    car.seats = body.seats
    db.execute(delete(CarLeg).where(CarLeg.car_id == car_id))
    for item in {(x.date_id, x.leg) for x in body.legs}:
        if item[0] in valid_dates:
            db.add(CarLeg(car_id=car_id, date_id=item[0], leg=item[1]))
    db.flush()
    tp.prune(db)
    # 座位數變少時，超出的乘客（最後加入的）會被移出
    for (did, leg) in {(x.date_id, x.leg) for x in body.legs}:
        rows = list(db.scalars(select(TransportChoice).where(
            TransportChoice.car_id == car_id, TransportChoice.date_id == did, TransportChoice.leg == leg,
            TransportChoice.kind == "car").order_by(TransportChoice.id)))
        for extra in rows[car.seats:]:
            label = tp.leg_labels(sv.settings(db).origin_name)[leg]["zh"]
            nt.send(db, extra.member_id, f"【交通】{nt.day_text(db, did)} {label} 的車位減少，你已被移出，請重新選擇。 "
                                         "A car's seats were reduced and you were removed. Please choose again.")
            db.delete(extra)
    db.commit()
    return {"ok": True}


@manage.delete("/cars/{car_id}")
def delete_car(car_id: int, db: Session = Depends(get_db)):
    db.execute(delete(TransportChoice).where(TransportChoice.car_id == car_id))
    db.execute(delete(CarLeg).where(CarLeg.car_id == car_id))
    db.execute(delete(Car).where(Car.id == car_id))
    db.commit()
    return {"ok": True}


@manage.post("/bus-payments/{member_id}")
def mark_bus_paid(member_id: int, body: BusPaidUpdate, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    total = tp.bus_fees(db, tp.valid_choices(db)).get(member_id, {"total": 0})["total"]
    m.bus_paid = body.paid
    m.bus_paid_amount = total if body.paid else 0
    db.commit()
    return {"ok": True}
