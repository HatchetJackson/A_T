"""成員端 API：登入、填寫出席、看住宿看板、選房。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import services as sv
from . import history as hs
from . import notify as nt
from . import transport as tp
from .db import lodging_member_filter, uses_lodging, Assignment, Attendance, Car, Member, Room, RoomType, get_db
from .schemas import AttendanceUpdate, LeaveRoom, MemberLogin, ModeSwitch
from . import config
from .security import (admin_active, admin_logged_in, check_csrf, client_ip, current_lodging_member, current_member,
                       current_mode, ensure_csrf, perms_of, tactics_access,
                       login_limiter, verify_code)

router = APIRouter(prefix="/api")


def member_info(db: Session, m: Member) -> dict:
    """前端需要的身分資訊：身分、職位、權限、是否為駕駛。"""
    return {"id": m.id, "name": m.name, "submitted": m.submitted, "role": m.role,
            "officer": m.officer, "lodging_manager": m.lodging_manager, "transport_manager": m.transport_manager,
            "uses_lodging": uses_lodging(m),
            "perms": sorted(perms_of(m)),
            "tactics": tactics_access(m),  # 18.3：戰術板 edit／view／""
            "is_driver": db.scalar(select(Car.id).where(Car.driver_id == m.id)) is not None}


@router.get("/session")
def session_info(request: Request, db: Session = Depends(get_db)):
    """回傳目前身分與 CSRF token。未登入也可呼叫。"""
    csrf = ensure_csrf(request)
    member = None
    mid = request.session.get("member_id")
    if mid is not None:
        m = db.get(Member, mid)
        if m and m.token_version == request.session.get("member_ver"):
            member = member_info(db, m)
    mode = current_mode(request)
    # is_admin：目前是否在管理員模式；can_admin：是否可以切換到管理員模式
    return {"csrf": csrf, "member": member, "mode": mode,
            "is_admin": admin_active(request), "can_admin": admin_logged_in(request),
            "demo": config.IS_DEMO,  # 17.4：示範環境（前端顯示橫幅）
            "demo_operator": config.IS_DEMO and bool(request.session.get("demo_operator"))}  # 可切換示範身分


@router.post("/mode")
def switch_mode(body: ModeSwitch, request: Request):
    """使用者自己切換管理員模式／成員模式（不會自動切換）。"""
    check_csrf(request)
    if body.mode == "admin" and not admin_logged_in(request):
        raise HTTPException(status_code=403, detail="請先用 Google 登入管理員 / Admin login required")
    request.session["mode"] = body.mode
    return {"mode": body.mode}


@router.get("/members")
def member_names(db: Session = Depends(get_db)):
    # 只回傳下拉選單需要的 id 與名字，不回傳任何其他欄位
    return [{"id": m.id, "name": m.name} for m in db.scalars(select(Member).order_by(Member.name))]


@router.post("/login")
def member_login(body: MemberLogin, request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    keys = (f"ip:{client_ip(request)}", f"m:{body.member_id}")
    if login_limiter.blocked(*keys):
        raise HTTPException(status_code=429, detail="嘗試次數過多，請 10 分鐘後再試 / Too many attempts, please try again in 10 minutes")
    member = db.get(Member, body.member_id)
    if member is None or not verify_code(body.code, member):
        login_limiter.fail(*keys)
        # 不區分「名字不存在」與「碼錯誤」，避免洩漏資訊
        raise HTTPException(status_code=401, detail="名字或個人碼錯誤 / Incorrect name or code")
    login_limiter.reset(f"m:{body.member_id}")
    request.session["member_id"] = member.id
    request.session["member_ver"] = member.token_version
    request.session["mode"] = "member"  # 成員登入後進入成員模式
    return member_info(db, member)


@router.post("/logout")
def member_logout(request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    # 18.0：版本號 +1，這個人之前發出去的所有 session（其他裝置、被複製的 cookie）一律失效；個人碼不變
    m = db.get(Member, request.session.get("member_id") or 0)
    if m is not None and m.token_version == request.session.get("member_ver"):
        m.token_version += 1
        db.commit()
    request.session.pop("member_id", None)
    request.session.pop("member_ver", None)
    if admin_logged_in(request):
        request.session["mode"] = "admin"
    return {"ok": True}


@router.get("/attendance")
def my_attendance(member: Member = Depends(current_lodging_member), db: Session = Depends(get_db)):
    mine = {a.date_id: a for a in db.scalars(select(Attendance).where(Attendance.member_id == member.id))}
    ds = sv.dates(db)
    lodging = sv.lodging_ids(ds)
    return {
        "submitted": member.submitted,
        "phase": sv.settings(db).phase,
        "dates": [{"id": d.id, "day": d.day.isoformat(),
                   "mode": mine[d.id].mode if d.id in mine else None,
                   "plays": mine[d.id].plays if d.id in mine else True,
                   "lodging": d.id in lodging} for d in ds],
    }


@router.put("/attendance")
def update_attendance(body: AttendanceUpdate, member: Member = Depends(current_lodging_member),
                      db: Session = Depends(get_db)):
    if sv.settings(db).phase == "locked":
        raise HTTPException(status_code=409, detail="名單已鎖定，如需修改請聯絡負責人 / The list is locked. Please contact the organizer.")
    ds = sv.dates(db)
    all_ids = {d.id for d in ds}
    lodging = sv.lodging_ids(ds)
    sent = {e.date_id: e.mode for e in body.entries}
    plays = {e.date_id: e.plays for e in body.entries}
    # 「只住宿、不去比賽」只能搭配一起訂或自己訂
    if any(not plays[did] and mode not in ("group", "self") for did, mode in sent.items()):
        raise HTTPException(status_code=422, detail="只有住宿的晚上可以選「只住宿，不去比賽」 / Stay-only requires lodging")
    # 必須每一天都填，且不能有不存在的日期
    if set(sent) != all_ids:
        raise HTTPException(status_code=422, detail="請完成每一個比賽日期的選擇 / Please answer for every date")
    # 不需住宿的日期只能選「會去」或「沒去」
    if any(mode in ("group", "self") and did not in lodging for did, mode in sent.items()):
        raise HTTPException(status_code=422, detail="不需住宿的日期只能選「會去」或「沒去」 / Days without lodging can only be Attending or Not attending")
    # 記錄每一天的變更（改之前 → 改之後）
    old = {a.date_id: (a.mode, a.plays) for a in db.scalars(select(Attendance).where(Attendance.member_id == member.id))}
    rooms_before = hs.rooms_of(db, member.id)
    notify_viewers = sv.settings(db).phase != "planning"
    first_time = not old  # 這個人第一次填寫出席
    first_lines = []
    for did, mode in sent.items():
        o = old.get(did)
        before = hs.attendance_text(o[0] if o else None, o[1] if o else True, did in lodging)
        after = hs.attendance_text(mode, plays[did], did in lodging)
        hs.log(db, member, "attendance", did, before, after, member.name)
        if not notify_viewers:
            continue
        if first_time:
            first_lines.append(f"{nt.day_text(db, did)} {after}")
        # 開放選房後，在「需要大家一起訂房」（一起訂，含只住宿不比賽）與「不需要」（自己訂、當日返回、沒有去）
        # 兩組之間移動時通知住宿負責人；同一組內的變動不影響訂房數，不通知
        elif (o is not None and o[0] == "group") != (mode == "group"):
            nt.to_managers(db, "lodging", f"【出席變更】{member.name}：{nt.day_text(db, did)} {before} → {after}")
    if first_lines:
        nt.to_managers(db, "lodging", f"【新填寫】{member.name} 第一次填寫出席：" + "；".join(first_lines))
    db.execute(delete(Attendance).where(Attendance.member_id == member.id))
    for date_id, mode in sent.items():
        db.add(Attendance(member_id=member.id, date_id=date_id, mode=mode, plays=plays[date_id]))
    db.flush()
    sv.remove_assignments_not_group(db, member.id)
    db.flush()
    hs.log_room_diff(db, member, rooms_before, "系統（因出席變更自動移出）")
    tp.prune(db)  # 出席變動後，不再需要的交通段自動清除
    tp.ensure_driver_defaults(db, member.id)  # 駕駛新需要的段，自己的車有開放就預設自己開車
    member.submitted = True
    db.commit()
    return {"ok": True}


@router.get("/board")
def board(member: Member = Depends(current_lodging_member), db: Session = Depends(get_db)):
    s = sv.settings(db)
    total = db.scalar(select(func.count()).select_from(Member).where(lodging_member_filter()))
    out = []
    ds = sv.dates(db)
    lodging = sv.lodging_ids(ds)
    can_roster = sv.can_see_roster(member)
    for d in ds:
        my_mode = sv.mode_of(db, member.id, d.id)
        item = {"id": d.id, "day": d.day.isoformat(), "my_mode": my_mode,
                "lodging": d.id in lodging, "counts": sv.date_counts(db, d.id, total),
                # 各出席方式的名單：所有登入的成員都看得到，方便互相確認
                "lists": sv.mode_lists(db, d.id),
                # 已選好房間的名單，用來在「一起訂」名單上區分顏色
                "assigned": sv.assigned_names(db, d.id)}
        if can_roster:
            item["roster"] = sv.player_roster(db, d.id)
        # 分房資料只給當天「一起訂」的人（後端過濾，不是前端隱藏）
        if my_mode == "group":
            item["group_names"] = item["lists"]["group"]
            if s.phase != "planning":
                item["rooms"] = sv.rooms_with_occupants(db, d.id)
                mine = db.scalar(select(Assignment.room_id).where(
                    Assignment.member_id == member.id, Assignment.date_id == d.id))
                item["my_room_id"] = mine
        out.append(item)
    hotel = None
    if s.hotel_name:
        hotel = {"name": s.hotel_name, "address": s.hotel_address, "phone": s.hotel_phone, "map_url": s.hotel_map_url}
    mine = sv.member_costs(db).get(member.id, {"total": 0, "nights": []})
    cost = {**mine, "paid": member.paid, "paid_amount": member.paid_amount,
            "changed": member.paid and member.paid_amount != mine["total"]}
    if s.lodging_payer_id == member.id:
        cost["payer"] = sv.payer_summary(db)  # 代墊人：實付 = 總額 − 已收
    # 非球員（教練、領隊、隨行人員）：前端用來標示並從球員人數扣除
    staff = dict(db.execute(select(Member.name, Member.role).where(Member.role != "player")).all())
    return {"phase": s.phase, "hotel": hotel, "dates": out, "my_cost": cost,
            "perms": sorted(perms_of(member)), "staff": staff}


@router.post("/rooms/{room_id}/join")
def join_room(room_id: int, member: Member = Depends(current_lodging_member), db: Session = Depends(get_db)):
    if sv.settings(db).phase != "open":
        raise HTTPException(status_code=409, detail="目前不是開放選房階段 / Room selection is not open")
    # 鎖住這間房（Postgres: SELECT ... FOR UPDATE），避免兩人同時搶最後一個床位
    room = db.scalar(select(Room).where(Room.id == room_id).with_for_update())
    if room is None:
        raise HTTPException(status_code=404, detail="找不到這間房 / Room not found")
    if sv.mode_of(db, member.id, room.date_id) != "group":
        raise HTTPException(status_code=403, detail="你這天不是「和大家一起訂」，無法選房 / Only team-booking members can choose rooms")
    capacity = db.get(RoomType, room.room_type_id).capacity
    current = db.scalar(select(Assignment).where(Assignment.member_id == member.id,
                                                 Assignment.date_id == room.date_id))
    if current and current.room_id == room.id:
        return {"ok": True}
    if room.reserved:
        raise HTTPException(status_code=403, detail="這間房已由負責人保留 / This room is reserved by the organizer")
    if current and db.get(Room, current.room_id).reserved:
        raise HTTPException(status_code=403, detail="你的房間由負責人安排，無法自行換房 / Your room was assigned by the organizer")
    used = sv.room_used(db, room.id)
    if used >= capacity:
        raise HTTPException(status_code=409, detail="這間房已滿 / This room is full")
    before_label = db.get(Room, current.room_id).label if current else "未選房"
    if current:  # 換房：先離開原本的房間
        db.delete(current)
        db.flush()
    db.add(Assignment(room_id=room.id, member_id=member.id, date_id=room.date_id))
    hs.log(db, member, "room", room.date_id, before_label, room.label, member.name)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="選房衝突，請重新整理後再試 / Conflict, please refresh and try again")
    return {"ok": True}


@router.post("/rooms/leave")
def leave_room(body: LeaveRoom, member: Member = Depends(current_lodging_member), db: Session = Depends(get_db)):
    if sv.settings(db).phase != "open":
        raise HTTPException(status_code=409, detail="目前不是開放選房階段 / Room selection is not open")
    current = db.scalar(select(Assignment).where(Assignment.member_id == member.id,
                                                 Assignment.date_id == body.date_id))
    if current and db.get(Room, current.room_id).reserved:
        raise HTTPException(status_code=403, detail="你的房間由負責人安排，無法自行離開 / Your room was assigned by the organizer")
    if current:
        hs.log(db, member, "room", body.date_id, db.get(Room, current.room_id).label, "未選房", member.name)
    db.execute(delete(Assignment).where(Assignment.member_id == member.id,
                                        Assignment.date_id == body.date_id))
    db.commit()
    return {"ok": True}


@router.get("/roster")
def roster(request: Request, db: Session = Depends(get_db)):
    """每個比賽日的球員出席名單：管理員、檢視者、教練、領隊可看。"""
    allowed = admin_active(request)
    if not allowed:
        m = current_member(request, db)
        allowed = sv.can_see_roster(m)
    if not allowed:
        raise HTTPException(status_code=403, detail="只有教練、領隊、負責人、社長、副社長可以查看 / Not allowed")
    return {"dates": [{"id": d.id, "day": d.day.isoformat(), **sv.player_roster(db, d.id)} for d in sv.dates(db)]}
