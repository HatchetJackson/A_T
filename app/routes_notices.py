"""注意事項 API：所有登入者可看；檢視者與管理員可編輯。"""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import images
from . import services as sv
from .db import CompetitionDate, JerseyImage, MatchInfo, NoticeSection, get_db
from .schemas import MatchesUpdate, NoticesUpdate
from .security import current_admin, current_member_or_admin, current_notice_editor

JerseyKind = Literal["dark", "light"]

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
        "can_upload_jersey": who["admin"],       # 球衣圖片只有管理員能上傳
        "jerseys": {j.kind: j.version for j in db.scalars(select(JerseyImage))},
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


# ---- 球衣樣式圖片（17.3）：深色、淺色各一張；登入者可看，只有管理員能上傳或刪除 ----
@router.get("/jersey/{kind}")
def jersey_image(kind: JerseyKind, who: dict = Depends(current_member_or_admin), db: Session = Depends(get_db)):
    j = db.get(JerseyImage, kind)
    if j is None:
        raise HTTPException(status_code=404, detail="尚未上傳 / Not uploaded")
    return Response(content=j.data, media_type="image/webp",
                    headers={"Content-Disposition": "inline", "Cross-Origin-Resource-Policy": "same-origin"})


@router.put("/jersey/{kind}")
async def upload_jersey(kind: JerseyKind, request: Request, admin: str = Depends(current_admin),
                        db: Session = Depends(get_db)):
    """圖片直接放在請求內容（不是表單）；先看長度再邊讀邊算，超過上限立刻拒絕。"""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > images.MAX_UPLOAD:
        raise HTTPException(status_code=413, detail="圖片太大，請小於 5 MB / Image must be under 5 MB")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > images.MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="圖片太大，請小於 5 MB / Image must be under 5 MB")
    try:
        data = await run_in_threadpool(images.to_webp, bytes(raw))
    except images.BadImage as e:
        raise HTTPException(status_code=422, detail=str(e))
    j = db.get(JerseyImage, kind)
    now = datetime.now(timezone.utc)
    if j is None:
        db.add(JerseyImage(kind=kind, data=data, version=1, updated_at=now))
    else:
        j.data, j.version, j.updated_at = data, j.version + 1, now
    db.commit()
    return {"ok": True, "size": len(data)}


@router.delete("/jersey/{kind}")
def delete_jersey(kind: JerseyKind, admin: str = Depends(current_admin), db: Session = Depends(get_db)):
    db.execute(delete(JerseyImage).where(JerseyImage.kind == kind))
    db.commit()
    return {"ok": True}
