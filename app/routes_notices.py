"""注意事項 API：所有登入者可看；檢視者與管理員可編輯。"""
from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .db import NoticeSection, get_db
from .schemas import NoticesUpdate
from .security import current_member_or_admin, current_payment_manager

router = APIRouter(prefix="/api/notices")


@router.get("")
def list_notices(who: dict = Depends(current_member_or_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(NoticeSection).order_by(NoticeSection.position, NoticeSection.id))
    return {
        "can_edit": who["viewer"],
        "sections": [{"title": n.title, "audience": n.audience,
                      "items": [line for line in n.body.split("\n") if line]} for n in rows],
    }


@router.put("", dependencies=[Depends(current_payment_manager)])
def save_notices(body: NoticesUpdate, db: Session = Depends(get_db)):
    """整份替換：前端送出編輯後的所有區塊（含順序）。"""
    db.execute(delete(NoticeSection))
    for i, s in enumerate(body.sections):
        db.add(NoticeSection(position=i, title=s.title, audience=s.audience, body=s.body))
    db.commit()
    return {"ok": True}
