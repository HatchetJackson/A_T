"""付款管理 API：管理員與檢視者可看所有人應付金額，並標記已付款。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from . import services as sv
from .db import Member, get_db
from .schemas import PaidUpdate
from .security import current_lodging_manager

router = APIRouter(prefix="/api/payments", dependencies=[Depends(current_lodging_manager)])


@router.get("")
def list_payments(db: Session = Depends(get_db)):
    rows = sv.payment_rows(db)
    return {"rows": rows, "grand_total": sum(r["total"] for r in rows),
            "paid_total": sum(r["paid_amount"] for r in rows if r["paid"])}


@router.post("/{member_id}")
def mark_paid(member_id: int, body: PaidUpdate, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    total = sv.member_costs(db).get(member_id, {"total": 0})["total"]
    m.paid = body.paid
    m.paid_amount = total if body.paid else 0  # 記下付款當時的金額
    db.commit()
    return {"ok": True}
