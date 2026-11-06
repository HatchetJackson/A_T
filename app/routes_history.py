"""變更紀錄 API：只有管理員與檢視者可以查詢。"""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from sqlalchemy import select

from . import history as hs
from . import services as sv
from .db import Member, get_db
from .security import current_any_manager

router = APIRouter(prefix="/api/history")

# 各權限看得到的紀錄類別：住宿負責人看出席與房間；交通負責人看出席與交通；社長、副社長全部
KINDS_BY_PERM = {"officer": {"attendance", "room", "transport"}, "lodging": {"attendance", "room"},
                 "transport": {"attendance", "transport"}}


@router.get("")
def list_history(member_id: int | None = None,
                 kind: Literal["attendance", "room", "transport"] | None = None,
                 day: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                 who: dict = Depends(current_any_manager),
                 db: Session = Depends(get_db)):
    allowed = set().union(*(KINDS_BY_PERM[p] for p in who["perms"]))
    if kind and kind not in allowed:
        raise HTTPException(status_code=403, detail="沒有查看這類紀錄的權限 / Not allowed")
    # 篩選用的選單資料：成員與比賽日期
    members = [{"id": m.id, "name": m.name} for m in db.scalars(select(Member).order_by(Member.name))]
    days = [d.day.isoformat() for d in sv.dates(db)]
    rows = [r for r in hs.list_logs(db, member_id, kind, day) if r["kind"] in allowed]
    return {"rows": rows, "members": members, "days": days, "kinds": sorted(allowed)}
