"""注意事項 API：所有登入者可看；檢視者與管理員可編輯。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import services as sv
from .db import CompetitionDate, MatchInfo, NoticeSection, get_db
from .schemas import MatchesUpdate, NoticesUpdate
from .security import current_member_or_admin, current_notice_editor

router = APIRouter(prefix="/api/notices")


@router.get("")
def list_notices(who: dict = Depends(current_member_or_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(NoticeSection).order_by(NoticeSection.position, NoticeSection.id))
    matches = {}
    for m in db.scalars(select(MatchInfo).order_by(MatchInfo.kickoff, MatchInfo.id)):
        matches.setdefault(m.date_id, []).append({"opponent": m.opponent, "jersey": m.jersey, "kickoff": m.kickoff,
                                                  "assemble": m.assemble, "note": m.note})
    return {
        "can_edit": "officer" in who["perms"],  # 管理員的 perms 含全部
        "days": [{"id": d.id, "day": d.day.isoformat(), "matches": matches.get(d.id, [])} for d in sv.dates(db)],
        "sections": [{"title": n.title, "audience": n.audience,
                      "items": [line for line in n.body.split("\n") if line]} for n in rows],
    }


@router.put("", dependencies=[Depends(current_notice_editor)])
def save_notices(body: NoticesUpdate, db: Session = Depends(get_db)):
    """整份替換：前端送出編輯後的所有區塊（含順序）。"""
    db.execute(delete(NoticeSection))
    for i, s in enumerate(body.sections):
        db.add(NoticeSection(position=i, title=s.title, audience=s.audience, body=s.body))
    db.commit()
    return {"ok": True}


@router.put("/matches/{date_id}", dependencies=[Depends(current_notice_editor)])
def save_matches(date_id: int, body: MatchesUpdate, db: Session = Depends(get_db)):
    """整天替換：這一天的所有比賽（對手、球衣顏色、比賽時間、球員到場集合時間）。"""
    if db.get(CompetitionDate, date_id) is None:
        raise HTTPException(status_code=404, detail="找不到日期 / Date not found")
    db.execute(delete(MatchInfo).where(MatchInfo.date_id == date_id))
    for m in body.matches:
        if any((m.opponent, m.jersey, m.kickoff, m.assemble, m.note)):
            db.add(MatchInfo(date_id=date_id, **m.model_dump()))
    db.commit()
    return {"ok": True}
