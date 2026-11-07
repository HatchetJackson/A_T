"""住宿付款 API：住宿負責人與管理員可標記付款；社長、副社長可以查看（唯讀）。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from . import services as sv
from .db import Member, get_db
from .schemas import PaidUpdate
from .security import current_lodging_fee_viewer, current_lodging_manager

router = APIRouter(prefix="/api/payments")


@router.get("")
def list_payments(who: dict = Depends(current_lodging_fee_viewer), db: Session = Depends(get_db)):
    rows = sv.payment_rows(db)
    others = [r for r in rows if not r["is_payer"]]
    return {"can_edit": "lodging" in who["perms"], "rows": rows,
            "grand_total": sum(r["total"] for r in others),
            "paid_total": sum(r["paid_amount"] for r in others if r["paid"]),
            "hotel_total": sv.hotel_total(db), "payer": sv.payer_summary(db, rows)}


@router.post("/{member_id}", dependencies=[Depends(current_lodging_manager)])
def mark_paid(member_id: int, body: PaidUpdate, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    if sv.settings(db).lodging_payer_id == member_id:
        raise HTTPException(status_code=422, detail="代墊人不用標記付款（他實付的是總額扣掉已收的錢）")
    total = sv.member_costs(db).get(member_id, {"total": 0})["total"]
    m.paid = body.paid
    m.paid_amount = total if body.paid else 0  # 記下付款當時的金額
    db.commit()
    return {"ok": True}
