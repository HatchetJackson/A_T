"""成員端 API：登入、填寫出席、看住宿看板、選房。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import services as sv
from .db import Assignment, Attendance, Member, Room, RoomType, get_db
from .schemas import AttendanceUpdate, LeaveRoom, MemberLogin
from .security import (check_csrf, client_ip, current_member, ensure_csrf,
                       login_limiter, verify_code)

router = APIRouter(prefix="/api")


@router.get("/session")
def session_info(request: Request, db: Session = Depends(get_db)):
    """回傳目前身分與 CSRF token。未登入也可呼叫。"""
    csrf = ensure_csrf(request)
    member = None
    mid = request.session.get("member_id")
    if mid is not None:
        m = db.get(Member, mid)
        if m and m.token_version == request.session.get("member_ver"):
            member = {"id": m.id, "name": m.name, "submitted": m.submitted}
    return {"csrf": csrf, "member": member, "is_admin": bool(request.session.get("admin_email"))}


@router.get("/members")
def member_names(db: Session = Depends(get_db)):
    # 只回傳下拉選單需要的 id 與名字，不回傳任何其他欄位
    return [{"id": m.id, "name": m.name} for m in db.scalars(select(Member).order_by(Member.name))]


@router.post("/login")
def member_login(body: MemberLogin, request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    keys = (f"ip:{client_ip(request)}", f"m:{body.member_id}")
    if login_limiter.blocked(*keys):
        raise HTTPException(status_code=429, detail="嘗試次數過多，請 10 分鐘後再試")
    member = db.get(Member, body.member_id)
    if member is None or not verify_code(body.code, member):
        login_limiter.fail(*keys)
        # 不區分「名字不存在」與「碼錯誤」，避免洩漏資訊
        raise HTTPException(status_code=401, detail="名字或個人碼錯誤")
    login_limiter.reset(f"m:{body.member_id}")
    request.session["member_id"] = member.id
    request.session["member_ver"] = member.token_version
    return {"id": member.id, "name": member.name, "submitted": member.submitted}


@router.post("/logout")
def member_logout(request: Request):
    check_csrf(request)
    request.session.pop("member_id", None)
    request.session.pop("member_ver", None)
    return {"ok": True}


@router.get("/attendance")
def my_attendance(member: Member = Depends(current_member), db: Session = Depends(get_db)):
    mine = {a.date_id: a.mode for a in db.scalars(select(Attendance).where(Attendance.member_id == member.id))}
    ds = sv.dates(db)
    lodging = sv.lodging_ids(ds)
    return {
        "submitted": member.submitted,
        "phase": sv.settings(db).phase,
        "dates": [{"id": d.id, "day": d.day.isoformat(), "mode": mine.get(d.id),
                   "lodging": d.id in lodging} for d in ds],
    }


@router.put("/attendance")
def update_attendance(body: AttendanceUpdate, member: Member = Depends(current_member),
                      db: Session = Depends(get_db)):
    if sv.settings(db).phase == "locked":
        raise HTTPException(status_code=409, detail="名單已鎖定，如需修改請聯絡負責人")
    ds = sv.dates(db)
    all_ids = {d.id for d in ds}
    lodging = sv.lodging_ids(ds)
    sent = {e.date_id: e.mode for e in body.entries}
    # 必須每一天都填，且不能有不存在的日期
    if set(sent) != all_ids:
        raise HTTPException(status_code=422, detail="請完成每一個比賽日期的選擇")
    # 不需住宿的日期只能選「會去」或「沒去」
    if any(mode in ("group", "self") and did not in lodging for did, mode in sent.items()):
        raise HTTPException(status_code=422, detail="不需住宿的日期只能選「會去」或「沒去」")
    db.execute(delete(Attendance).where(Attendance.member_id == member.id))
    for date_id, mode in sent.items():
        db.add(Attendance(member_id=member.id, date_id=date_id, mode=mode))
    db.flush()
    sv.remove_assignments_not_group(db, member.id)
    member.submitted = True
    db.commit()
    return {"ok": True}


@router.get("/board")
def board(member: Member = Depends(current_member), db: Session = Depends(get_db)):
    s = sv.settings(db)
    total = db.scalar(select(func.count()).select_from(Member))
    out = []
    ds = sv.dates(db)
    lodging = sv.lodging_ids(ds)
    for d in ds:
        my_mode = sv.mode_of(db, member.id, d.id)
        item = {"id": d.id, "day": d.day.isoformat(), "my_mode": my_mode,
                "lodging": d.id in lodging, "counts": sv.date_counts(db, d.id, total)}
        # 只有當天「一起訂」的人才拿得到名單與分房資料（後端過濾，不是前端隱藏）
        if my_mode == "group":
            item["group_names"] = sv.group_names(db, d.id)
            if s.phase != "planning":
                item["rooms"] = sv.rooms_with_occupants(db, d.id)
                mine = db.scalar(select(Assignment.room_id).where(
                    Assignment.member_id == member.id, Assignment.date_id == d.id))
                item["my_room_id"] = mine
        out.append(item)
    hotel = None
    if s.hotel_name:
        hotel = {"name": s.hotel_name, "address": s.hotel_address, "phone": s.hotel_phone}
    return {"phase": s.phase, "hotel": hotel, "dates": out}


@router.post("/rooms/{room_id}/join")
def join_room(room_id: int, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    if sv.settings(db).phase != "open":
        raise HTTPException(status_code=409, detail="目前不是開放選房階段")
    # 鎖住這間房（Postgres: SELECT ... FOR UPDATE），避免兩人同時搶最後一個床位
    room = db.scalar(select(Room).where(Room.id == room_id).with_for_update())
    if room is None:
        raise HTTPException(status_code=404, detail="找不到這間房")
    if sv.mode_of(db, member.id, room.date_id) != "group":
        raise HTTPException(status_code=403, detail="你這天不是「和大家一起訂」，無法選房")
    capacity = db.get(RoomType, room.room_type_id).capacity
    current = db.scalar(select(Assignment).where(Assignment.member_id == member.id,
                                                 Assignment.date_id == room.date_id))
    if current and current.room_id == room.id:
        return {"ok": True}
    used = db.scalar(select(func.count()).select_from(Assignment).where(Assignment.room_id == room.id))
    if used >= capacity:
        raise HTTPException(status_code=409, detail="這間房已滿")
    if current:  # 換房：先離開原本的房間
        db.delete(current)
        db.flush()
    db.add(Assignment(room_id=room.id, member_id=member.id, date_id=room.date_id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="選房衝突，請重新整理後再試")
    return {"ok": True}


@router.post("/rooms/leave")
def leave_room(body: LeaveRoom, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    if sv.settings(db).phase != "open":
        raise HTTPException(status_code=409, detail="目前不是開放選房階段")
    db.execute(delete(Assignment).where(Assignment.member_id == member.id,
                                        Assignment.date_id == body.date_id))
    db.commit()
    return {"ok": True}
