"""變更紀錄 API：只有管理員與檢視者可以查詢。"""
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from sqlalchemy import select

from . import history as hs
from . import services as sv
from .db import Member, get_db
from .security import current_payment_manager

router = APIRouter(prefix="/api/history", dependencies=[Depends(current_payment_manager)])


@router.get("")
def list_history(member_id: int | None = None,
                 kind: Literal["attendance", "room", "transport"] | None = None,
                 day: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                 db: Session = Depends(get_db)):
    # 篩選用的選單資料：成員與比賽日期
    members = [{"id": m.id, "name": m.name} for m in db.scalars(select(Member).order_by(Member.name))]
    days = [d.day.isoformat() for d in sv.dates(db)]
    return {"rows": hs.list_logs(db, member_id, kind, day), "members": members, "days": days}
