"""幹部指派：社長、副社長（與管理員）可以指派住宿負責人、交通負責人。
社長、副社長本身只能由管理員在管理頁指定。"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session

from . import history as hs
from . import notify as nt
from . import services as sv
from . import transport as tp
from .db import Assignment, Attendance, LodgingSponsor, Member, RoomPlaceholder, get_db
from .schemas import HelperLodgingUpdate, ManagersUpdate
from .security import current_officer

router = APIRouter(prefix="/api/officers", dependencies=[Depends(current_officer)])

ROLE_ZH = {"player": "球員", "coach": "教練", "leader": "領隊", "helper": "接送駕駛", "companion": "隨行人員"}
OFFICER_ZH = {"president": "社長", "vice_president": "副社長"}


@router.get("")
def list_positions(db: Session = Depends(get_db)):
    return {"members": [{"id": m.id, "name": m.name, "role": ROLE_ZH.get(m.role, m.role),
                         "officer": OFFICER_ZH.get(m.officer, ""),
                         "lodging_manager": m.lodging_manager, "transport_manager": m.transport_manager,
                         "is_helper": m.role == "helper", "helper_lodging": m.helper_lodging}
                        for m in db.scalars(select(Member).order_by(Member.name))]}


@router.post("/{member_id}")
def assign_managers(member_id: int, body: ManagersUpdate, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    if m.role == "helper":
        raise HTTPException(status_code=422, detail="接送駕駛不是社員，不能擔任負責人")
    m.lodging_manager, m.transport_manager = body.lodging_manager, body.transport_manager
    sv.clear_bus_payer_if_ineligible(db, m)
    db.commit()
    return {"ok": True}


@router.post("/{member_id}/helper-lodging")
def set_helper_lodging(member_id: int, body: HelperLodgingUpdate, request: Request, db: Session = Depends(get_db)):
    """開放／關閉接送駕駛的住宿功能（管理員、社長、副社長）。
    關閉時，他已填的出席與房間會清除，避免留在住宿名單與分攤裡。"""
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    if m.role != "helper":
        raise HTTPException(status_code=422, detail="只有接送駕駛需要設定（其他身分本來就能使用住宿）")
    if m.helper_lodging == body.enabled:
        return {"ok": True}
    m.helper_lodging = body.enabled
    if not body.enabled:
        db.execute(delete(Assignment).where(Assignment.member_id == m.id))
        db.execute(delete(Attendance).where(Attendance.member_id == m.id))
        db.execute(update(RoomPlaceholder).where(RoomPlaceholder.payer_id == m.id).values(payer_id=None))
        # 不再使用住宿：和他有關的代付設定一併移除（17.7）
        db.execute(delete(LodgingSponsor).where(or_(LodgingSponsor.sponsor_id == m.id, LodgingSponsor.beneficiary_id == m.id)))
        s = sv.settings(db)
        if s.lodging_payer_id == m.id:
            s.lodging_payer_id = None
        m.submitted = False
        tp.prune(db)
    hs.log(db, m, "attendance", None, "住宿功能：" + ("關閉" if body.enabled else "開放"),
           "住宿功能：" + ("開放" if body.enabled else "關閉"), hs.actor_of(request, db))
    nt.send(db, m.id, "【住宿】" + ("你現在可以使用住宿功能了，請到住宿頁填寫出席。 Lodging is now available to you."
                                   if body.enabled else "你的住宿功能已關閉。 Lodging has been turned off for you."),
            as_role="接送駕駛", category="lodging")
    db.commit()
    return {"ok": True}
