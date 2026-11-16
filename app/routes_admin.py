"""管理端 API：只有 ADMIN_EMAILS 中的 Google 帳號可以呼叫。"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import services as sv
from . import history as hs
from . import schedule
from . import transport as tp
from .db import (uses_lodging, ChangeLog, Message, PushSubscription, Assignment, Attendance, Car, CarLeg, CarMeet, CompetitionDate, MatchInfo, Member,
                 LodgingCharge, LodgingSponsor, MinibusDay, TransportExtra, TransportExtraShare, MinibusLeg, Room, RoomPlaceholder, RoomType, TransportChoice, DriverApplication, get_db)
from .schemas import (DateDeleteIn, DateRangeCreate, MemberBulkCreate, MemberCreate, RoomsCreate,
                      RoomTypeCreate, RoomTypePrice, SettingsUpdate, PositionsUpdate,
                      AssignMember, PlaceholderIn, PlaceholderUpdate, ReserveRoom, RoleUpdate,
                      MemberRename, RoomLabelUpdate, RoomLabelsBatch)
from . import notify as nt
from .security import current_admin, current_lodging_manager, generate_code, hash_code

router = APIRouter(prefix="/api/admin", dependencies=[Depends(current_admin)])
# 住宿相關設定（階段、旅館、房型、房間、分房）：住宿負責人與管理員都可以用，路徑相同
lodging = APIRouter(prefix="/api/admin", dependencies=[Depends(current_lodging_manager)])


@lodging.get("/overview")
def overview(db: Session = Depends(get_db)):
    s = sv.settings(db)
    members = list(db.scalars(select(Member).order_by(Member.name)))
    att, rest = {}, {}
    for a in db.scalars(select(Attendance)):
        att.setdefault(a.member_id, {})[a.date_id] = a.mode
        if not a.plays:
            rest.setdefault(a.member_id, []).append(a.date_id)
    ds = sv.dates(db)
    lodging = sv.lodging_ids(ds)
    type_ids = sorted(db.scalars(select(RoomType.id)))
    return {
        "settings": {"phase": s.phase, "hotel_name": s.hotel_name,
                     "hotel_address": s.hotel_address, "hotel_phone": s.hotel_phone,
                     "hotel_map_url": s.hotel_map_url, "lodging_payer_id": s.lodging_payer_id},
        "dates": [{"id": d.id, "day": d.day.isoformat(), "lodging": d.id in lodging,
                   "counts": sv.date_counts(db, d.id, sum(1 for m in members if uses_lodging(m))),
                   "rooms": sv.rooms_with_occupants(db, d.id)} for d in ds],
        "members": [{"id": m.id, "name": m.name, "submitted": m.submitted, "officer": m.officer,
                     "lodging_manager": m.lodging_manager, "transport_manager": m.transport_manager,
                     "role": m.role, "uses_lodging": uses_lodging(m), "not_playing": rest.get(m.id, []),
                     "attendance": att.get(m.id, {})} for m in members],
        "room_types": [{"id": t.id, "name": t.name, "capacity": t.capacity, "price": t.price,
                        "color": type_ids.index(t.id)}
                       for t in db.scalars(select(RoomType).order_by(RoomType.capacity))],
    }


@lodging.put("/settings")
def update_settings(body: SettingsUpdate, db: Session = Depends(get_db)):
    s = sv.settings(db)
    payer = db.get(Member, body.lodging_payer_id) if body.lodging_payer_id is not None else None
    if body.lodging_payer_id is not None and (payer is None or not uses_lodging(payer)):
        raise HTTPException(status_code=422, detail="代墊人必須是社團成員")
    s.phase, s.hotel_name, s.hotel_address, s.hotel_phone, s.hotel_map_url = (
        body.phase, body.hotel_name, body.hotel_address, body.hotel_phone, body.hotel_map_url)
    s.lodging_payer_id = body.lodging_payer_id
    db.commit()
    return {"ok": True}


# ---- 比賽日期 ----
@router.post("/dates")
def add_dates(body: DateRangeCreate, db: Session = Depends(get_db)):
    """一次新增一段連續日期（開始與結束相同就是單日），已存在的日期會略過。"""
    existing = set(db.scalars(select(CompetitionDate.day)))
    added = 0
    day = body.start
    while day <= body.end:
        if day not in existing:
            db.add(CompetitionDate(day=day))
            added += 1
        day += timedelta(days=1)
    if added == 0:
        raise HTTPException(status_code=409, detail="這些日期都已存在")
    # 新增日期後，所有人都必須重新填寫（不能 skip）
    db.execute(update(Member).values(submitted=False))
    db.flush()
    tp.prune(db)
    # 18.1：住宿鎖定 → 開放選房、交通安排完畢 → 取消；公告所有人並通知負責人
    reopened = schedule.after_add(db, body.start, body.end)
    db.commit()
    return {"added": added, **reopened}


@router.get("/dates/{date_id}/impact")
def date_impact(date_id: int, keep_lodging: bool = False, db: Session = Depends(get_db)):
    """刪除前的影響預覽（18.1）：在交易裡實際刪一次再復原，不會改到資料，也不會發通知。"""
    if db.get(CompetitionDate, date_id) is None:
        raise HTTPException(status_code=404, detail="找不到日期")
    return schedule.preview(db, date_id, keep_lodging)


@router.post("/dates/{date_id}/delete")
def delete_date_with_options(date_id: int, body: DateDeleteIn, request: Request, db: Session = Depends(get_db)):
    """刪除比賽日（18.1）：可選「保留住宿費」與「小巴取消費」，並自動處理交通、通知與變更紀錄。"""
    if db.get(CompetitionDate, date_id) is None:
        raise HTTPException(status_code=404, detail="找不到日期")
    try:
        result = schedule.perform_delete(db, date_id, body.keep_lodging, body.bus_fee, hs.actor_of(request, db))
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e))
    db.commit()
    return result


@router.delete("/dates/{date_id}")
def delete_date(date_id: int, request: Request, db: Session = Depends(get_db)):
    """舊的刪除方式（不保留住宿費、沒有取消費）；新畫面一律用 POST /dates/{id}/delete。"""
    return delete_date_with_options(date_id, DateDeleteIn(), request, db)


# ---- 成員 ----
def _new_member(db: Session, name: str) -> dict:
    code = generate_code()
    h, salt = hash_code(code)
    m = Member(name=name, code_hash=h, code_salt=salt)
    db.add(m)
    db.flush()
    return {"id": m.id, "name": name, "code": code}


@router.post("/members")
def add_member(body: MemberCreate, db: Session = Depends(get_db)):
    try:
        created = _new_member(db, body.name)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="這個名字已存在")
    return {"created": [created]}  # 個人碼明碼只在這次回傳，資料庫只存雜湊


@router.post("/members/bulk")
def add_members_bulk(body: MemberBulkCreate, db: Session = Depends(get_db)):
    names = []
    for raw in body.names:
        n = MemberCreate(name=raw).name  # 每個名字都走同一套驗證
        if n not in names:
            names.append(n)
    existing = set(db.scalars(select(Member.name).where(Member.name.in_(names))))
    created = [_new_member(db, n) for n in names if n not in existing]
    db.commit()
    return {"created": created, "skipped": sorted(existing)}


@router.post("/members/{member_id}/reset-code")
def reset_code(member_id: int, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    code = generate_code()
    m.code_hash, m.code_salt = hash_code(code)
    m.token_version += 1  # 舊碼登入的 session 立即失效
    db.commit()
    return {"created": [{"id": m.id, "name": m.name, "code": code}]}


@router.put("/members/{member_id}/name")
def rename_member(member_id: int, body: MemberRename, db: Session = Depends(get_db)):
    """修改名字（18.2.1）。其他資料（權限、出席、房間、交通、付款、個人碼）都以成員 id 關聯，改名後全部沿用。
    變更紀錄與訊息上的署名一起更新成新名字，方便查詢；訊息內文是當時寫好的文字，不改。"""
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    old = m.name
    if body.name == old:
        return {"ok": True, "name": old}
    if db.scalar(select(Member.id).where(Member.name == body.name, Member.id != member_id)) is not None:
        raise HTTPException(status_code=409, detail="這個名字已經有人使用")
    m.name = body.name
    db.execute(update(ChangeLog).where(ChangeLog.member_id == member_id).values(member_name=body.name))
    db.execute(update(Message).where(Message.sender_member_id == member_id, Message.sender == old).values(sender=body.name))
    nt.send(db, member_id, f"管理員已把你在系統中的名字從「{old}」改為「{body.name}」，登入時請選新的名字；個人碼不變。")
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="這個名字已經有人使用")
    return {"ok": True, "name": body.name}


@router.delete("/members/{member_id}")
def delete_member(member_id: int, db: Session = Depends(get_db)):
    db.execute(delete(Assignment).where(Assignment.member_id == member_id))
    db.execute(delete(Attendance).where(Attendance.member_id == member_id))
    db.execute(delete(TransportChoice).where(TransportChoice.member_id == member_id))
    car_ids = list(db.scalars(select(Car.id).where(Car.driver_id == member_id)))
    if car_ids:
        db.execute(delete(TransportChoice).where(TransportChoice.car_id.in_(car_ids)))
        db.execute(delete(CarLeg).where(CarLeg.car_id.in_(car_ids)))
        db.execute(delete(CarMeet).where(CarMeet.car_id.in_(car_ids)))
        db.execute(delete(Car).where(Car.id.in_(car_ids)))
    db.execute(delete(DriverApplication).where(DriverApplication.member_id == member_id))
    db.execute(delete(PushSubscription).where(PushSubscription.member_id == member_id))
    db.execute(update(RoomPlaceholder).where(RoomPlaceholder.payer_id == member_id).values(payer_id=None))
    db.execute(delete(LodgingSponsor).where(or_(LodgingSponsor.sponsor_id == member_id,
                                                LodgingSponsor.beneficiary_id == member_id)))
    db.execute(delete(LodgingCharge).where(LodgingCharge.member_id == member_id))
    db.execute(delete(TransportExtraShare).where(TransportExtraShare.member_id == member_id))
    db.execute(update(TransportExtra).where(TransportExtra.paid_by_id == member_id).values(paid_by_id=None))
    settings_row = sv.settings(db)
    if settings_row.bus_payer_id == member_id:
        settings_row.bus_payer_id = None
    if settings_row.lodging_payer_id == member_id:
        settings_row.lodging_payer_id = None
    db.execute(delete(Member).where(Member.id == member_id))
    db.commit()
    return {"ok": True}


# ---- 房型與房間 ----
@lodging.post("/room-types")
def add_room_type(body: RoomTypeCreate, db: Session = Depends(get_db)):
    db.add(RoomType(name=body.name, capacity=body.capacity, price=body.price))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="這個房型已存在")
    return {"ok": True}


@lodging.put("/room-types/{type_id}")
def update_room_price(type_id: int, body: RoomTypePrice, db: Session = Depends(get_db)):
    t = db.get(RoomType, type_id)
    if t is None:
        raise HTTPException(status_code=404, detail="找不到房型")
    t.price = body.price
    db.commit()
    return {"ok": True}


@router.post("/members/{member_id}/role")
def set_role(member_id: int, body: RoleUpdate, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    if body.role == "helper" and m.role != "helper":
        # 改成接送駕駛時，如果他已經填過出席或住進房間，先保留住宿功能，避免資料從名單和分攤中消失
        m.helper_lodging = db.scalar(select(Attendance.id).where(Attendance.member_id == m.id).limit(1)) is not None
    m.role = body.role
    db.commit()
    return {"ok": True}


@router.post("/members/{member_id}/positions")
def set_positions(member_id: int, body: PositionsUpdate, db: Session = Depends(get_db)):
    """管理員設定職位：社長、副社長，以及住宿／交通負責人。"""
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    m.officer, m.lodging_manager, m.transport_manager = body.officer, body.lodging_manager, body.transport_manager
    sv.clear_bus_payer_if_ineligible(db, m)
    db.commit()
    return {"ok": True}


@lodging.delete("/room-types/{type_id}")
def delete_room_type(type_id: int, db: Session = Depends(get_db)):
    used = db.scalar(select(func.count()).select_from(Room).where(Room.room_type_id == type_id))
    if used:
        raise HTTPException(status_code=409, detail="還有房間使用這個房型，請先刪除那些房間")
    db.execute(delete(RoomType).where(RoomType.id == type_id))
    db.commit()
    return {"ok": True}


@lodging.post("/rooms")
def add_rooms(body: RoomsCreate, db: Session = Depends(get_db)):
    t = db.get(RoomType, body.room_type_id)
    if db.get(CompetitionDate, body.date_id) is None or t is None:
        raise HTTPException(status_code=404, detail="找不到日期或房型")
    if body.date_id not in sv.lodging_ids(sv.dates(db)):
        raise HTTPException(status_code=422, detail="這天隔天沒有比賽，不需要安排住宿")
    n = db.scalar(select(func.count()).select_from(Room).where(
        Room.date_id == body.date_id, Room.room_type_id == t.id))
    used = set(db.scalars(select(Room.label).where(Room.date_id == body.date_id)))
    for _ in range(body.count):
        n += 1
        while f"{t.name} {n}" in used:  # 18.2.1：房間可以改名，跳過這晚已經有的名稱
            n += 1
        used.add(f"{t.name} {n}")
        db.add(Room(date_id=body.date_id, room_type_id=t.id, label=f"{t.name} {n}"))
    db.commit()
    return {"ok": True}


def _check_label_conflicts(db: Session):
    """同一晚不能有兩間同名的房間；有的話整批取消。"""
    dup = db.execute(select(Room.date_id, Room.label).group_by(Room.date_id, Room.label)
                     .having(func.count() > 1).limit(1)).first()
    if dup:
        d = db.get(CompetitionDate, dup[0])
        db.rollback()
        raise HTTPException(status_code=409, detail=(
            f"{d.day.month}/{d.day.day} 已經有名為「{dup[1]}」的房間，同一晚的房間名稱不能重複" if d else "房間名稱重複"))


@lodging.put("/rooms/{room_id}/label")
def rename_room(room_id: int, body: RoomLabelUpdate, db: Session = Depends(get_db)):
    """修改房間名稱（18.2.1）。apply_all：其他晚上同名的房間一起改（和「同時放入其他晚上」用同一個對應規則）。"""
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="找不到房間")
    targets = _same_label_rooms(db, room) if body.apply_all else [room]
    for r in targets:
        r.label = body.label
    db.flush()
    _check_label_conflicts(db)
    db.commit()
    return {"ok": True, "changed": len(targets)}


@lodging.put("/room-labels")
def rename_room_labels(body: RoomLabelsBatch, db: Session = Depends(get_db)):
    """一次修改多個房間名稱，每個名稱的所有晚上一起改（例如「雙人房 1」→「201」）。
    全部改完才檢查是否重複，所以「201」「202」互換也可以。"""
    olds = [r.old for r in body.renames]
    if len(set(olds)) != len(olds):
        raise HTTPException(status_code=422, detail="同一個房間名稱出現兩次")
    rooms = {}
    for r in body.renames:
        found = list(db.scalars(select(Room).where(Room.label == r.old)))
        if not found:
            raise HTTPException(status_code=404, detail=f"找不到名為「{r.old}」的房間，請重新整理")
        rooms[r.old] = found
    changed = 0
    for r in body.renames:
        if r.new == r.old:
            continue
        for room in rooms[r.old]:
            room.label = r.new
            changed += 1
    db.flush()
    _check_label_conflicts(db)
    db.commit()
    return {"ok": True, "changed": changed}


@lodging.delete("/rooms/{room_id}")
def delete_room(room_id: int, request: Request, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room:
        for a in db.scalars(select(Assignment).where(Assignment.room_id == room_id)):
            hs.log(db, db.get(Member, a.member_id), "room", a.date_id, room.label, "未選房", hs.actor_of(request, db) + "（刪除房間）")
    db.execute(delete(Assignment).where(Assignment.room_id == room_id))
    db.execute(delete(RoomPlaceholder).where(RoomPlaceholder.room_id == room_id))
    db.execute(delete(Room).where(Room.id == room_id))
    db.commit()
    return {"ok": True}


def _same_label_rooms(db: Session, room: Room) -> list[Room]:
    """這間房，加上其他晚上同名的房間（依日期排序）。"""
    return list(db.scalars(select(Room).join(CompetitionDate, CompetitionDate.id == Room.date_id)
                           .where(Room.label == room.label).order_by(CompetitionDate.day)))


@lodging.post("/rooms/{room_id}/assign")
def assign_member(room_id: int, body: AssignMember, request: Request, db: Session = Depends(get_db)):
    """管理員把指定成員放進房間；不受「開放選房」階段與保留限制。"""
    room = db.scalar(select(Room).where(Room.id == room_id).with_for_update())
    if room is None or db.get(Member, body.member_id) is None:
        raise HTTPException(status_code=404, detail="找不到房間或成員")
    targets = _same_label_rooms(db, room) if body.apply_all else [room]
    days = {d.id: d.day.isoformat() for d in sv.dates(db)}
    done, skipped = [], []
    for r in targets:
        day = days.get(r.date_id, "")
        if sv.mode_of(db, body.member_id, r.date_id) != "group":
            if r.id == room.id:
                raise HTTPException(status_code=422, detail="這個人當晚不是「和大家一起訂」，請先請他修改出席")
            continue  # 其他晚上沒有一起訂就略過，不算錯誤
        current = db.scalar(select(Assignment).where(Assignment.member_id == body.member_id,
                                                     Assignment.date_id == r.date_id))
        if current and current.room_id == r.id:
            done.append(day)
            continue
        capacity = db.get(RoomType, r.room_type_id).capacity
        if sv.room_used(db, r.id) >= capacity:
            if r.id == room.id:
                raise HTTPException(status_code=409, detail="這間房已滿，請先移出其他人")
            skipped.append(day)
            continue
        before_label = db.get(Room, current.room_id).label if current else "未選房"
        if current:
            db.delete(current)
            db.flush()
        db.add(Assignment(room_id=r.id, member_id=body.member_id, date_id=r.date_id))
        hs.log(db, db.get(Member, body.member_id), "room", r.date_id, before_label, r.label, hs.actor_of(request, db))
        db.flush()
        done.append(day)
    db.commit()
    return {"assigned": done, "skipped_full": skipped}


@lodging.put("/rooms/{room_id}/reserve")
def reserve_room(room_id: int, body: ReserveRoom, db: Session = Depends(get_db)):
    room = db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="找不到房間")
    targets = _same_label_rooms(db, room) if body.apply_all else [room]
    for r in targets:
        r.reserved = body.reserved
    db.commit()
    return {"updated": len(targets)}


@lodging.delete("/assignments/{assignment_id}")
def remove_assignment(assignment_id: int, request: Request, db: Session = Depends(get_db)):
    a = db.get(Assignment, assignment_id)
    if a:
        hs.log(db, db.get(Member, a.member_id), "room", a.date_id, db.get(Room, a.room_id).label, "未選房", hs.actor_of(request, db))
    db.execute(delete(Assignment).where(Assignment.id == assignment_id))
    db.commit()
    return {"ok": True}


# ---- 假人：有人臨時不去但已付錢時，占住他的床位，讓房內其他人分攤不變 ----
@lodging.post("/placeholders")
def add_placeholder(body: PlaceholderIn, request: Request, db: Session = Depends(get_db)):
    room = db.scalar(select(Room).where(Room.id == body.room_id).with_for_update())
    if room is None:
        raise HTTPException(status_code=404, detail="找不到房間")
    if body.payer_id is not None:
        payer = db.get(Member, body.payer_id)
        if payer is None or not uses_lodging(payer):
            raise HTTPException(status_code=404, detail="找不到要付這個床位的成員")
    if sv.room_used(db, room.id) >= db.get(RoomType, room.room_type_id).capacity:
        raise HTTPException(status_code=409, detail="這間房已滿，不能再加入假人")
    db.add(RoomPlaceholder(room_id=room.id, date_id=room.date_id, label=body.label, payer_id=body.payer_id,
                           amount=body.amount))
    if body.payer_id is not None:
        hs.log(db, db.get(Member, body.payer_id), "room", room.date_id, "",
               f"{room.label}（{body.label}）" + _amount_text(body.amount), hs.actor_of(request, db) + "（加入假人）")
    db.commit()
    return {"ok": True}


def _amount_text(amount: int | None) -> str:
    return f"，指定 {amount} 元" if amount is not None else ""


@lodging.put("/placeholders/{placeholder_id}")
def update_placeholder(placeholder_id: int, body: PlaceholderUpdate, request: Request, db: Session = Depends(get_db)):
    """修改假人：名稱、由誰付、指定金額（17.7.1）。每次修改都記在付款人的變更紀錄。"""
    p = db.get(RoomPlaceholder, placeholder_id)
    if p is None:
        raise HTTPException(status_code=404, detail="找不到假人")
    if body.payer_id is not None:
        payer = db.get(Member, body.payer_id)
        if payer is None or not uses_lodging(payer):
            raise HTTPException(status_code=404, detail="找不到要付這個床位的成員")
    room = db.get(Room, p.room_id)
    where = room.label if room else ""
    old_text = f"{where}（{p.label}）" + _amount_text(p.amount)
    new_text = f"{where}（{body.label}）" + _amount_text(body.amount)
    actor = hs.actor_of(request, db) + "（修改假人）"
    if p.payer_id is not None and p.payer_id != body.payer_id and db.get(Member, p.payer_id):
        hs.log(db, db.get(Member, p.payer_id), "room", p.date_id, old_text, "", actor)
    if body.payer_id is not None:
        hs.log(db, db.get(Member, body.payer_id), "room", p.date_id,
               old_text if p.payer_id == body.payer_id else "", new_text, actor)
    p.label, p.payer_id, p.amount = body.label, body.payer_id, body.amount
    db.commit()
    return {"ok": True}


@lodging.delete("/placeholders/{placeholder_id}")
def remove_placeholder(placeholder_id: int, request: Request, db: Session = Depends(get_db)):
    p = db.get(RoomPlaceholder, placeholder_id)
    if p is None:
        raise HTTPException(status_code=404, detail="找不到假人")
    if p.payer_id is not None and db.get(Member, p.payer_id):
        room = db.get(Room, p.room_id)
        hs.log(db, db.get(Member, p.payer_id), "room", p.date_id, f"{room.label if room else ''}（{p.label}）", "",
               hs.actor_of(request, db) + "（移除假人）")
    db.delete(p)
    db.commit()
    return {"ok": True}
