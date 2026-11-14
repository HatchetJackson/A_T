"""交通 API。

成員：查看自己需要的交通段、選擇交通方式、查看自己的交通費。
管理員與檢視者（/api/transport/manage/*）：設定出發地名稱、小巴、車輛與可搭乘時段、
代任何人修改交通方式、管理小巴費付款、查看所有汽車費。
所有權限都在後端檢查。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import history as hs
from . import notify as nt
from . import services as sv
from . import transport as tp
from .db import (LEGS, Car, CarLeg, CarMeet, CompetitionDate, DriverApplication, Member, MinibusDay,
                 TransportExtra, TransportExtraShare,
                 MatchInfo, MinibusLeg, TransportChoice, get_db)
from .schemas import (ArrangeIn, BusPaidUpdate, PaidFlag, TransportExtraIn, CarCreate, CarUpdate, DriverApply, ManagedChoice, MeetIn, MeetNotifyIn, MyCarUpdate,
                      MinibusUpdate, TransportChoiceIn, TransportSettings)
from .security import current_member, current_transport_fee_viewer, current_transport_manager, perms_of

router = APIRouter(prefix="/api/transport")
manage = APIRouter(prefix="/api/transport/manage", dependencies=[Depends(current_transport_manager)])
fees = APIRouter(prefix="/api/transport/fees")

KIND_ZH = {"minibus": "小巴", "car": "搭車", "self": "自行前往", "drive": "自己開車"}


def _names(db: Session) -> dict[int, str]:
    return dict(db.execute(select(Member.id, Member.name)).all())


def _matches_by_day(db: Session) -> dict:
    """注意事項的比賽資訊（17.3）：開車行程頁顯示當天幾點前到賽場、比賽時間。"""
    out: dict[str, list] = {}
    for m in db.scalars(select(MatchInfo).order_by(MatchInfo.kickoff, MatchInfo.id)):
        out.setdefault(str(m.date_id), []).append({"opponent": m.opponent, "kickoff": m.kickoff, "assemble": m.assemble})
    return out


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
    meets = tp.meets_of(db)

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
                # 17.7.2：選車時就看得到這台車的集合時間、地點、校內／校外，方便挑選
                options.append({"kind": "car", "car_id": car.id, "driver": names[car.driver_id],
                                "seats": car.seats, "used": used, "fare": tp.fare_for(s, leg),
                                "meet": meets.get((car.id, d.id, leg)) if leg in tp.MEET_LEGS else None})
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
            choice = None
            if c:
                choice = {"kind": c.kind, "car_id": c.car_id,
                          "driver": names[cars[c.car_id].driver_id] if c.car_id in cars else None,
                          # 搭車或自己開車：附上駕駛設定的集合時間與地點
                          "meet": meets.get((c.car_id, d.id, leg)) if c.car_id else None}
            day["legs"].append({
                "leg": leg, "needed": leg in legs_needed,
                "choice": choice,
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
            # 駕駛自己這段選了「自己開車」，或駕駛本人不需要這段（專程來接送）都算在開
            driving = leg not in mine_req.get(did, []) or any(
                c.kind == "drive" and c.member_id == member.id and c.date_id == did and c.leg == leg for c in choices)
            my_drives.append({"date_id": did, "day": dates_by_id[did], "leg": leg, "passengers": passengers,
                              "driving": driving, "meet": meets.get((cid, did, leg)),
                              "can_meet": leg in tp.MEET_LEGS})
    return {
        "member": {"id": member.id, "name": member.name, "role": member.role},
        "bus_enabled": s.bus_enabled,
        "my_drives": my_drives,
        "origin": s.origin_name,
        "locked": s.transport_locked,
        "labels": tp.leg_labels(s.origin_name),
        "my_car": {"id": my_car.id, "seats": my_car.seats} if my_car else None,
        "application": _application_of(db, member.id) if not my_car else None,
        "meet_legs": list(tp.MEET_LEGS),
        "origin_legs": list(tp.ORIGIN_LEGS),
        "leg_demand": leg_demand(req),
        "fares": {"long": s.fare_long, "short": s.fare_short},
        "matches": _matches_by_day(db),
        "dates": days,
        "costs": {
            "extras": my_extras(db, member.id, names),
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
            nt.send(db, d, f"【搭車變更】{member.name} 不再搭你的車：{where}（改為 {after_text}）。", as_role="駕駛")
    if after_kind == "car" and (before_kind != "car" or before_car != after_car):
        d = nt.driver_of(db, after_car)
        if d:
            nt.send(db, d, f"【搭車】{member.name} 選擇搭你的車：{where}。", as_role="駕駛")
    if before_kind == "drive" and after_kind != "drive":
        notify_driver_off(db, member, date_id, leg, before_car, after_text)
    if (before_kind == "minibus") != (after_kind == "minibus"):
        nt.to_managers(db, "transport", f"【小巴】{member.name} {'加入' if after_kind == 'minibus' else '退出'}小巴：{where}。")


def car_passengers(db: Session, car_id: int, date_id: int, leg: str) -> list[int]:
    return list(db.scalars(select(TransportChoice.member_id).where(
        TransportChoice.car_id == car_id, TransportChoice.date_id == date_id,
        TransportChoice.leg == leg, TransportChoice.kind == "car")))


def notify_driver_off(db: Session, driver: Member, date_id: int, leg: str, car_id: int | None, after_text: str):
    """駕駛自己改成不開車：通知交通負責人、社長、副社長（管理員在通知頁看得到全部）與這段的乘客。"""
    label = tp.leg_labels(sv.settings(db).origin_name)[leg]["zh"]
    where = f"{nt.day_text(db, date_id)} {label}"
    nt.to_managers(db, "transport", f"【駕駛變更】{driver.name} 在 {where} 不開車了（改為 {after_text}），請確認這台車的乘客安排。")
    for pid in car_passengers(db, car_id, date_id, leg) if car_id else []:
        nt.send(db, pid, f"【交通】你在 {where} 搭的 {driver.name} 的車，駕駛已改為不開車，請注意後續安排。 "
                         f"The driver for {where} is no longer driving. Please check your transport.", as_role="乘客")


def set_car_legs(db: Session, car: Car, wanted: set, actor: str):
    """更新車輛開放的路段：新開的路段，駕駛預設「自己開車」；安排完畢後有變動要通知相關的人。"""
    before = {(d, l) for (c, d, l) in tp.availability(db)[1] if c == car.id}
    added, removed = wanted - before, before - wanted
    db.execute(delete(CarLeg).where(CarLeg.car_id == car.id))
    for did, leg in removed:
        db.execute(delete(CarMeet).where(CarMeet.car_id == car.id, CarMeet.date_id == did, CarMeet.leg == leg))
    for did, leg in wanted:
        db.add(CarLeg(car_id=car.id, date_id=did, leg=leg))
    db.flush()
    tp.prune(db)  # 取消的路段：乘客與駕駛的選擇失效並通知乘客
    tp.ensure_driver_defaults(db, car.driver_id, force_legs=added)
    st = sv.settings(db)
    if st.transport_locked and (added or removed):
        labels = tp.leg_labels(st.origin_name)
        fmt = lambda xs: "、".join(f"{nt.day_text(db, d)} {labels[l]['zh']}" for d, l in sorted(xs))
        driver = db.get(Member, car.driver_id).name
        parts = ([f"新增：{fmt(added)}"] if added else []) + ([f"取消：{fmt(removed)}"] if removed else [])
        nt.to_managers(db, "transport", f"【車輛路段變更】{driver} 的車（{actor}修改）" + "；".join(parts))


def apply_choice(db: Session, member_id: int, date_id: int, leg: str, kind: str, car_id: int | None,
                 actor: str = "", *, check_seats: bool = True, commit: bool = True):
    """寫入一筆交通選擇；成員與管理者共用同一套檢查，並寫入變更紀錄。
    check_seats=False、commit=False：給看板一次儲存多筆用，全部寫完再一起檢查座位（互換位置時不會卡住）。"""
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
        if check_seats and bus and bus.capacity:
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
        if kind == "car" and check_seats:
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
    if not commit:
        return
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
    if view["locked"]:
        # 安排完畢：每個人只看到自己的選擇，其他選項不顯示也不能選
        for d in view["dates"]:
            for leg in d["legs"]:
                leg["options"] = []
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
    set_car_legs(db, car, wanted, actor="駕駛本人")
    db.commit()
    return {"ok": True}


def _application_of(db: Session, member_id: int):
    a = db.scalar(select(DriverApplication).where(DriverApplication.member_id == member_id))
    return {"status": a.status, "seats": a.seats, "note": a.note} if a else None


@router.post("/driver-apply")
def apply_driver(body: DriverApply, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    """成員申請當駕駛：通知交通負責人（與社長、副社長），核准後才會成為駕駛。"""
    if sv.settings(db).transport_locked:
        raise HTTPException(status_code=409, detail="交通已安排完畢，請直接聯絡交通負責人 / Transport is arranged")
    if db.scalar(select(Car).where(Car.driver_id == member.id)) is not None:
        raise HTTPException(status_code=409, detail="你已經是駕駛 / You are already a driver")
    a = db.scalar(select(DriverApplication).where(DriverApplication.member_id == member.id))
    if a is not None and a.status == "pending":
        raise HTTPException(status_code=409, detail="你的申請正在審核中 / Your application is pending")
    if a is None:
        a = DriverApplication(member_id=member.id, seats=body.seats)
        db.add(a)
    a.seats, a.note, a.status, a.at = body.seats, body.note, "pending", datetime.now(timezone.utc)
    note = f"，備註：{body.note}" if body.note else ""
    nt.to_managers(db, "transport", f"【開車申請】{member.name} 申請當駕駛（可載 {body.seats} 人{note}），"
                                    f"請到「交通管理 → 設定與車輛」核准。")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="你的申請正在審核中 / Your application is pending")
    return {"ok": True}


@router.delete("/driver-apply")
def withdraw_driver_application(member: Member = Depends(current_member), db: Session = Depends(get_db)):
    a = db.scalar(select(DriverApplication).where(DriverApplication.member_id == member.id))
    if a is None or a.status != "pending":
        raise HTTPException(status_code=404, detail="沒有審核中的申請 / No pending application")
    db.delete(a)
    nt.to_managers(db, "transport", f"【開車申請】{member.name} 撤回了開車申請。")
    db.commit()
    return {"ok": True}


@router.put("/my-car/meet")
def set_meet(body: MeetIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    """駕駛設定某天某一段的集合時間與地點。"""
    car = db.scalar(select(Car).where(Car.driver_id == member.id))
    if car is None:
        raise HTTPException(status_code=403, detail="你不是駕駛 / You are not a driver")
    if body.leg not in tp.MEET_LEGS:
        raise HTTPException(status_code=422, detail="這一段不需要設定集合資訊 / Not a departure leg")
    if db.scalar(select(CarLeg).where(CarLeg.car_id == car.id, CarLeg.date_id == body.date_id,
                                      CarLeg.leg == body.leg)) is None:
        raise HTTPException(status_code=422, detail="你的車沒有開放這一段 / Your car is not open for this leg")
    m = db.scalar(select(CarMeet).where(CarMeet.car_id == car.id, CarMeet.date_id == body.date_id,
                                        CarMeet.leg == body.leg))
    if m is None:
        m = CarMeet(car_id=car.id, date_id=body.date_id, leg=body.leg)
        db.add(m)
    # 校內／校外只對從學校出發的路段有意義；其他路段一律清空
    m.time, m.place, m.map_url = body.time, body.place, body.map_url
    m.campus = body.campus if body.leg in tp.ORIGIN_LEGS else ""
    db.commit()
    return {"ok": True}


@router.post("/my-car/meet/notify")
def notify_meet(body: MeetNotifyIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    """一鍵把集合時間地點發給這一段搭這台車的乘客。"""
    car = db.scalar(select(Car).where(Car.driver_id == member.id))
    if car is None:
        raise HTTPException(status_code=403, detail="你不是駕駛 / You are not a driver")
    m = db.scalar(select(CarMeet).where(CarMeet.car_id == car.id, CarMeet.date_id == body.date_id,
                                        CarMeet.leg == body.leg))
    if m is None or not (m.time or m.place or m.map_url):
        raise HTTPException(status_code=422, detail="請先設定集合時間或地點 / Set a time or place first")
    pax = car_passengers(db, car.id, body.date_id, body.leg)
    if not pax:
        raise HTTPException(status_code=409, detail="這一段還沒有乘客 / No passengers yet")
    label = tp.leg_labels(sv.settings(db).origin_name)[body.leg]["zh"]
    where = {"in": "校內 ", "out": "校外 "}.get(m.campus, "")
    text = "\n".join([f"【集合】{nt.day_text(db, body.date_id)} {label}",
                      f"駕駛：{member.name}",
                      f"集合時間：{m.time or '未定'}",
                      f"集合地點：{where}{m.place or '未定'}"]
                     + ([f"導航 Map：{m.map_url}"] if m.map_url else []))
    for pid in pax:
        nt.send(db, pid, text, sender=member.name, kind="direct", sender_member_id=member.id,
                sender_role="駕駛", as_role="乘客", category="meet")
    db.commit()
    return {"sent": len(pax)}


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
             "legs": [{"date_id": dl, "leg": lg} for (cid, dl, lg) in sorted(car_legs) if cid == c.id],
             # 駕駛自己需要的路段（給「依駕駛自己的行程勾選」用）
             "driver_needs": [{"date_id": did, "leg": lg} for did, legs in req.get(c.driver_id, {}).items() for lg in legs],
             # 已有乘客的路段（取消會讓乘客要重選，提醒用）
             "riders": _rider_counts(choices, c.id)}
            for c in db.scalars(select(Car).order_by(Car.id))]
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
        "applications": [{"id": a.id, "member_id": a.member_id, "name": names.get(a.member_id, "?"), "seats": a.seats,
                          "note": a.note, "at": a.at.isoformat() if a.at else ""}
                         for a in db.scalars(select(DriverApplication).where(DriverApplication.status == "pending")
                                             .order_by(DriverApplication.id))],
        "board": arrangement_board(db, choices, req, names),
        "leg_demand": leg_demand(req),
        "meet_legs": list(tp.MEET_LEGS),
        "origin_legs": list(tp.ORIGIN_LEGS),
        **fee_data(db, choices, names, members),
    }


def _rider_counts(choices, car_id: int) -> dict:
    out: dict[str, int] = {}
    for x in choices:
        if x.kind == "car" and x.car_id == car_id:
            out[f"{x.date_id}|{x.leg}"] = out.get(f"{x.date_id}|{x.leg}", 0) + 1
    return out


def leg_demand(req) -> dict:
    """{date_id: {leg: 需要這段的人數}}：讓駕駛與交通負責人知道哪些路段有人需要。"""
    out: dict[int, dict[str, int]] = {}
    for per in req.values():
        for did, legs in per.items():
            for leg in legs:
                out.setdefault(did, {}).setdefault(leg, 0)
                out[did][leg] += 1
    return out


def fee_data(db: Session, choices=None, names=None, members=None) -> dict:
    """交通費：小巴費（付給代墊人）與汽車費（付給駕駛）。"""
    s = sv.settings(db)
    choices = choices if choices is not None else tp.valid_choices(db)
    names = names or _names(db)
    members = members or list(db.scalars(select(Member).order_by(Member.name)))
    bus = tp.bus_fees(db, choices)
    bus_rows = [{"member_id": m.id, "name": m.name, **bus.get(m.id, {"total": 0, "days": []}),
                 "paid": m.bus_paid, "paid_amount": m.bus_paid_amount,
                 "changed": m.bus_paid and m.bus_paid_amount != bus.get(m.id, {"total": 0})["total"]}
                for m in members]
    drivers = {}
    for e in tp.car_debts(db, choices):
        dv = drivers.setdefault(e["driver_id"], {"driver": names[e["driver_id"]], "total": 0, "debtors": []})
        dv["debtors"].append({"debtor": names[e["debtor_id"]], "total": e["total"], "rides": e["rides"]})
        dv["total"] += e["total"]
    return {
        "fares": {"long": s.fare_long, "short": s.fare_short},
        "bus_enabled": s.bus_enabled,
        "bus_payments": {"rows": bus_rows, "payer": names.get(s.bus_payer_id) if s.bus_payer_id else None,
                         "grand_total": sum(r["total"] for r in bus_rows),
                         "paid_total": sum(r["paid_amount"] for r in bus_rows if r["paid"])},
        "car_debts": list(drivers.values()),
        "extras": extras_list(db, names),
    }


# ---- 交通其他費用（18.1）：停車費、過路費、小巴取消費等 ----
def extras_list(db: Session, names: dict[int, str]) -> list[dict]:
    shares: dict[int, list] = {}
    for sh in db.scalars(select(TransportExtraShare).order_by(TransportExtraShare.id)):
        shares.setdefault(sh.extra_id, []).append(
            {"member_id": sh.member_id, "name": names.get(sh.member_id, "?"), "amount": sh.amount, "paid": sh.paid})
    out = []
    for e in db.scalars(select(TransportExtra).order_by(TransportExtra.id)):
        rows = shares.get(e.id, [])
        out.append({"id": e.id, "title": e.title, "day": e.day, "amount": e.amount, "club": e.club,
                    "club_settled": e.club_settled, "paid_by": names.get(e.paid_by_id) if e.paid_by_id else None,
                    "created_by": e.created_by, "shares": rows,
                    "collected": sum(r["amount"] for r in rows if r["paid"])})
    return out


def my_extras(db: Session, member_id: int, names: dict[int, str]) -> dict:
    """成員自己的其他費用：要付的（分攤）與可以收的（自己先墊的）。"""
    owe = []
    for sh, e in db.execute(select(TransportExtraShare, TransportExtra)
                            .join(TransportExtra, TransportExtra.id == TransportExtraShare.extra_id)
                            .where(TransportExtraShare.member_id == member_id)).all():
        owe.append({"title": e.title, "day": e.day, "amount": sh.amount, "paid": sh.paid,
                    "pay_to": names.get(e.paid_by_id) if e.paid_by_id else None})
    receive = []
    for e in db.scalars(select(TransportExtra).where(TransportExtra.paid_by_id == member_id)):
        rows = list(db.scalars(select(TransportExtraShare).where(TransportExtraShare.extra_id == e.id)))
        receive.append({"title": e.title, "day": e.day, "amount": e.amount, "club": e.club, "club_settled": e.club_settled,
                        "collected": sum(r.amount for r in rows if r.paid), "due": sum(r.amount for r in rows)})
    return {"owe": owe, "receive": receive}


def arrangement_board(db: Session, choices, req, names) -> list:
    """交通安排看板：每天每一段有哪些車、駕駛、乘客；小巴、自行前往、未選擇、當天沒去的人。"""
    cars = {c.id: c for c in db.scalars(select(Car))}
    _, car_legs = tp.availability(db)
    meets = tp.meets_of(db)
    out = []
    for d in sv.dates(db):
        legs = []
        for leg in LEGS:
            riders = [m for m, per in req.items() if leg in per.get(d.id, [])]
            open_cars = [cid for (cid, did, lg) in car_legs if did == d.id and lg == leg]
            if not riders and not open_cars:
                continue
            here = [c for c in choices if c.date_id == d.id and c.leg == leg]
            chosen = {c.member_id for c in here}

            def people(ids):
                """名字與 id 依名字排序後分成兩個對應的串列（18.2：看板拖曳需要 id）。"""
                pairs = sorted((names[i], i) for i in ids)
                return [n for n, _ in pairs], [i for _, i in pairs]

            leg_cars = []
            for cid in sorted(open_cars):
                car = cars[cid]
                pax, pax_ids = people([c.member_id for c in here if c.kind == "car" and c.car_id == cid])
                leg_cars.append({
                    "car_id": cid, "driver": names[car.driver_id], "driver_id": car.driver_id, "seats": car.seats,
                    # 和駕駛自己的頁面同一規則：駕駛本人不需要這段（例如接送駕駛專程來載）也算在開（17.4 修正）
                    "driving": leg not in req.get(car.driver_id, {}).get(d.id, [])
                    or any(c.kind == "drive" and c.car_id == cid for c in here),
                    "passengers": pax, "passenger_ids": pax_ids,
                    "meet": meets.get((cid, d.id, leg)),
                })
            bus, bus_ids = people([c.member_id for c in here if c.kind == "minibus"])
            own, own_ids = people([c.member_id for c in here if c.kind == "self"])
            und, und_ids = people([m for m in riders if m not in chosen])
            legs.append({"leg": leg, "cars": leg_cars,
                         "minibus_open": db.scalar(select(MinibusLeg.id).where(
                             MinibusLeg.date_id == d.id, MinibusLeg.leg == leg)) is not None,
                         "minibus": bus, "minibus_ids": bus_ids, "self": own, "self_ids": own_ids,
                         "undecided": und, "undecided_ids": und_ids})
        out.append({"id": d.id, "day": d.day.isoformat(), "legs": legs, "not_going": tp.not_going_names(db, d.id),
                    **tp.players_count(db, d.id)})
    return out


@fees.get("")
def transport_fees(who: dict = Depends(current_transport_fee_viewer), db: Session = Depends(get_db)):
    """交通費（社長、副社長可以唯讀查看）。"""
    can_edit = "transport" in who["perms"]
    members = [{"id": i, "name": n} for i, n in sorted(_names(db).items(), key=lambda x: x[1])] if can_edit else []
    return {"can_edit": can_edit, "members": members, **fee_data(db)}


@manage.get("/member/{member_id}")
def member_view(member_id: int, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    return build_view(db, m)


def clear_choice(db: Session, member_id: int, date_id: int, leg: str, actor: str):
    """清除某人某一段的選擇（改回「未選擇」），並寫入變更紀錄。"""
    current = db.scalar(select(TransportChoice).where(TransportChoice.member_id == member_id,
                                                      TransportChoice.date_id == date_id,
                                                      TransportChoice.leg == leg))
    before = choice_text(db, current)
    bk, bc = (current.kind, current.car_id) if current else (None, None)
    db.execute(delete(TransportChoice).where(TransportChoice.member_id == member_id,
                                             TransportChoice.date_id == date_id,
                                             TransportChoice.leg == leg))
    db.flush()
    log_choice(db, member_id, date_id, leg, before, actor, bk, bc)


@manage.put("/choice")
def manage_choice(body: ManagedChoice, request: Request, db: Session = Depends(get_db)):
    if db.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    actor = hs.actor_of(request, db) + "（代改）"
    if body.kind is None:
        clear_choice(db, body.member_id, body.date_id, body.leg, actor)
        db.commit()
        return {"ok": True}
    apply_choice(db, body.member_id, body.date_id, body.leg, body.kind, body.car_id, actor=actor)
    return {"ok": True}


@manage.put("/arrange")
def manage_arrange(body: ArrangeIn, request: Request, db: Session = Depends(get_db)):
    """交通安排看板（18.2）：拖曳後按「儲存」，一次寫入同一天的多筆變更。
    全部寫完才檢查座位與小巴名額（兩個人互換車時不會因為中途暫時超過而失敗）；任何一筆不合法就全部取消。
    被調整的人會收到通知，駕駛照常收到上下車通知。"""
    actor = hs.actor_of(request, db) + "（看板調整）"
    moves = {(m.member_id, m.leg): m for m in body.moves}  # 同一人同一段以最後一筆為準
    label = tp.leg_labels(sv.settings(db).origin_name)
    changed = []
    try:
        for (mid, leg), mv in moves.items():
            if db.get(Member, mid) is None:
                raise HTTPException(status_code=404, detail="找不到成員 / Member not found")
            current = db.scalar(select(TransportChoice).where(
                TransportChoice.member_id == mid, TransportChoice.date_id == body.date_id, TransportChoice.leg == leg))
            if current and current.kind == "drive":
                raise HTTPException(status_code=422, detail="駕駛自己開車的路段不能在看板上移動 / Drivers can't be moved")
            car_id = mv.car_id if mv.kind == "car" else None
            if (current.kind if current else None) == mv.kind and (current.car_id if current else None) == car_id:
                continue  # 沒有變
            if mv.kind is None:
                clear_choice(db, mid, body.date_id, leg, actor)
            else:
                apply_choice(db, mid, body.date_id, leg, mv.kind, car_id, actor=actor, check_seats=False, commit=False)
            changed.append((mid, leg))
        # 全部寫完後檢查座位與小巴名額
        for leg in {lg for _, lg in changed}:
            for car_id, n in db.execute(select(TransportChoice.car_id, func.count()).where(
                    TransportChoice.date_id == body.date_id, TransportChoice.leg == leg,
                    TransportChoice.kind == "car").group_by(TransportChoice.car_id)).all():
                car = db.get(Car, car_id)
                if car and n > car.seats:
                    raise HTTPException(status_code=409, detail=(
                        f"{db.get(Member, car.driver_id).name} 的車在「{label[leg]['zh']}」超過座位數"
                        f"（{n}/{car.seats}） / Car is over capacity"))
            bus = db.scalar(select(MinibusDay).where(MinibusDay.date_id == body.date_id))
            if bus and bus.capacity:
                used = db.scalar(select(func.count()).select_from(TransportChoice).where(
                    TransportChoice.date_id == body.date_id, TransportChoice.leg == leg,
                    TransportChoice.kind == "minibus"))
                if used > bus.capacity:
                    raise HTTPException(status_code=409, detail=f"小巴在「{label[leg]['zh']}」超過名額 / Minibus is full")
        # 通知被調整的人
        for mid, leg in changed:
            after = db.scalar(select(TransportChoice).where(
                TransportChoice.member_id == mid, TransportChoice.date_id == body.date_id, TransportChoice.leg == leg))
            nt.send(db, mid, f"【交通安排】交通負責人把你 {nt.day_text(db, body.date_id)} {label[leg]['zh']} 的交通"
                             f"改為：{choice_text(db, after)}。", as_role="乘客" if after and after.kind == "car" else "")
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="安排衝突，請重新整理 / Conflict, please refresh")
    return {"ok": True, "changed": len(changed)}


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
    # 負責人直接新增的駕駛，原本的申請一併結案
    db.execute(delete(DriverApplication).where(DriverApplication.member_id == body.driver_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="這位成員已經設定為駕駛")
    return {"ok": True}


@manage.post("/applications/{app_id}/approve")
def approve_application(app_id: int, db: Session = Depends(get_db)):
    """核准開車申請：建立車輛（可載人數用申請時填的），申請人收到通知；路段之後由駕駛或負責人設定。"""
    a = db.get(DriverApplication, app_id)
    if a is None or a.status != "pending":
        raise HTTPException(status_code=404, detail="找不到待審核的申請")
    if db.scalar(select(Car).where(Car.driver_id == a.member_id)) is None:
        db.add(Car(driver_id=a.member_id, seats=a.seats))
    db.delete(a)
    nt.send(db, a.member_id, "【開車申請】你的開車申請已核准！請到側邊欄「我的開車行程」勾選可以載人的日期與路段。 "
                             "Your driver application was approved. Set your legs on the “My driving” page.",
            as_role="申請人", category="transport")
    db.commit()
    return {"ok": True}


@manage.post("/applications/{app_id}/reject")
def reject_application(app_id: int, db: Session = Depends(get_db)):
    a = db.get(DriverApplication, app_id)
    if a is None or a.status != "pending":
        raise HTTPException(status_code=404, detail="找不到待審核的申請")
    a.status = "rejected"
    nt.send(db, a.member_id, "【開車申請】你的開車申請沒有被核准，如有疑問請聯絡交通負責人。 "
                             "Your driver application was not approved.", as_role="申請人", category="transport")
    db.commit()
    return {"ok": True}


@manage.put("/cars/{car_id}")
def update_car(car_id: int, body: CarUpdate, request: Request, db: Session = Depends(get_db)):
    car = db.get(Car, car_id)
    if car is None:
        raise HTTPException(status_code=404, detail="找不到車輛")
    valid_dates = {d.id for d in sv.dates(db)}
    car.seats = body.seats
    set_car_legs(db, car, {(x.date_id, x.leg) for x in body.legs if x.date_id in valid_dates},
                 actor=hs.actor_of(request, db))
    # 座位數變少時，超出的乘客（最後加入的）會被移出
    for (did, leg) in {(x.date_id, x.leg) for x in body.legs}:
        rows = list(db.scalars(select(TransportChoice).where(
            TransportChoice.car_id == car_id, TransportChoice.date_id == did, TransportChoice.leg == leg,
            TransportChoice.kind == "car").order_by(TransportChoice.id)))
        for extra in rows[car.seats:]:
            label = tp.leg_labels(sv.settings(db).origin_name)[leg]["zh"]
            nt.send(db, extra.member_id, as_role="乘客", body= f"【交通】{nt.day_text(db, did)} {label} 的車位減少，你已被移出，請重新選擇。 "
                                         "A car's seats were reduced and you were removed. Please choose again.")
            db.delete(extra)
    db.commit()
    return {"ok": True}


@manage.delete("/cars/{car_id}")
def delete_car(car_id: int, db: Session = Depends(get_db)):
    db.execute(delete(TransportChoice).where(TransportChoice.car_id == car_id))
    db.execute(delete(CarLeg).where(CarLeg.car_id == car_id))
    db.execute(delete(CarMeet).where(CarMeet.car_id == car_id))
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


@fees.post("/extras")
def add_extra(body: TransportExtraIn, request: Request, who: dict = Depends(current_transport_manager),
              db: Session = Depends(get_db)):
    """新增其他費用：社費負擔，或由指定的人平均分攤（付給先墊錢的人）。"""
    ids = set(body.member_ids) | ({body.paid_by_id} if body.paid_by_id else set())
    found = set(db.scalars(select(Member.id).where(Member.id.in_(ids))))
    if found != ids:
        raise HTTPException(status_code=404, detail="找不到部分成員")
    actor = hs.actor_of(request, db)
    e = TransportExtra(title=body.title, amount=body.amount, day=body.day.isoformat() if body.day else "",
                       paid_by_id=body.paid_by_id, club=body.club, created_by=actor[:60],
                       created_at=datetime.now(timezone.utc))
    db.add(e)
    db.flush()
    names = _names(db)
    when = f"{body.day.month}/{body.day.day} " if body.day else ""
    if body.club:
        if body.paid_by_id:
            nt.send(db, body.paid_by_id, f"【交通費】{when}{body.title} {body.amount} 元由社費負擔，社費會撥還給你。",
                    category="transport")
    else:
        share = sv.share_of(body.amount, len(body.member_ids))
        pay_to = names.get(body.paid_by_id, "交通負責人") if body.paid_by_id else "交通負責人"
        for mid in body.member_ids:
            db.add(TransportExtraShare(extra_id=e.id, member_id=mid, amount=share))
            if mid != body.paid_by_id:
                nt.send(db, mid, f"【交通費】新增費用：{when}{body.title} 共 {body.amount} 元，{len(body.member_ids)} 人分攤，"
                                 f"你要付 {share} 元給 {pay_to}。", category="transport")
    db.commit()
    return {"ok": True, "id": e.id}


@fees.delete("/extras/{extra_id}")
def delete_extra(extra_id: int, who: dict = Depends(current_transport_manager), db: Session = Depends(get_db)):
    e = db.get(TransportExtra, extra_id)
    if e is None:
        raise HTTPException(status_code=404, detail="找不到這筆費用")
    for sh in db.scalars(select(TransportExtraShare).where(TransportExtraShare.extra_id == e.id)):
        if not e.club:
            nt.send(db, sh.member_id, f"【交通費】「{e.title}」這筆費用已取消，不用再付。", category="transport")
        db.delete(sh)
    db.delete(e)
    db.commit()
    return {"ok": True}


@fees.post("/extras/{extra_id}/shares/{member_id}")
def mark_extra_paid(extra_id: int, member_id: int, body: PaidFlag, who: dict = Depends(current_transport_manager),
                    db: Session = Depends(get_db)):
    sh = db.scalar(select(TransportExtraShare).where(TransportExtraShare.extra_id == extra_id,
                                                     TransportExtraShare.member_id == member_id))
    if sh is None:
        raise HTTPException(status_code=404, detail="找不到這筆分攤")
    sh.paid = body.paid
    db.commit()
    return {"ok": True}


@fees.post("/extras/{extra_id}/club-settled")
def mark_club_settled(extra_id: int, body: PaidFlag, who: dict = Depends(current_transport_manager),
                      db: Session = Depends(get_db)):
    """社費負擔的費用：標記社費已撥給先墊錢的人。"""
    e = db.get(TransportExtra, extra_id)
    if e is None or not e.club:
        raise HTTPException(status_code=404, detail="找不到這筆社費負擔的費用")
    e.club_settled = body.paid
    db.commit()
    return {"ok": True}
