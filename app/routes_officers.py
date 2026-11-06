"""幹部指派：社長、副社長（與管理員）可以指派住宿負責人、交通負責人。
社長、副社長本身只能由管理員在管理頁指定。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import services as sv
from .db import Member, get_db
from .schemas import ManagersUpdate
from .security import current_officer

router = APIRouter(prefix="/api/officers", dependencies=[Depends(current_officer)])

ROLE_ZH = {"player": "球員", "coach": "教練", "leader": "領隊", "helper": "接送駕駛", "companion": "隨行人員"}
OFFICER_ZH = {"president": "社長", "vice_president": "副社長"}


@router.get("")
def list_positions(db: Session = Depends(get_db)):
    return {"members": [{"id": m.id, "name": m.name, "role": ROLE_ZH.get(m.role, m.role),
                         "officer": OFFICER_ZH.get(m.officer, ""),
                         "lodging_manager": m.lodging_manager, "transport_manager": m.transport_manager}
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
