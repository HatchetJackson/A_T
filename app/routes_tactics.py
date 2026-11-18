"""戰術板 API（18.3）。
- 管理員、社長、副社長、教練可以編輯；領隊與所有球員可以看（app/security.py 的 tactics_access）。
- 每個比賽日一張；我方只能放「當天出賽的球員」（身分是球員、有去比賽），最多 11 人，門將最多 1 人；對方最多 11 人。
- 座標一律存 0～1 的比例，不同大小的螢幕（手機、平板、電腦）看到的位置都一樣。
"""
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import history as hs
from . import services as sv
from .db import Attendance, CompetitionDate, MatchInfo, Member, TacticsBoard, get_db
from .security import check_csrf, current_member_or_admin, tactics_access
from .transport import ATTEND_MODES

router = APIRouter(prefix="/api/tactics")

POSITIONS = ("GK", "CB", "LB", "RB", "DM", "AM", "LW", "RW", "CF")
Position = Literal["GK", "CB", "LB", "RB", "DM", "AM", "LW", "RW", "CF"]


class OurPiece(BaseModel):
    member_id: int
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)
    pos: Position | None = None  # 18.3.1：位置由編輯者按圓圈旁的 ▾ 指定，還沒指定時是 None


class OppPiece(BaseModel):
    n: int = Field(ge=1, le=11)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class BoardIn(BaseModel):
    version: int = Field(ge=0)
    ours: list[OurPiece] = Field(default_factory=list, max_length=11)
    opp: list[OppPiece] = Field(default_factory=list, max_length=11)

    @model_validator(mode="after")
    def check(self):
        ids = [p.member_id for p in self.ours]
        if len(ids) != len(set(ids)):
            raise ValueError("同一位球員不能放兩次")
        if sum(p.pos == "GK" for p in self.ours) > 1:
            raise ValueError("守門員（GK）只能有一位")
        nums = [p.n for p in self.opp]
        if len(nums) != len(set(nums)):
            raise ValueError("對方球員編號重複")
        return self


def _access(who: dict) -> str:
    return "edit" if who["admin"] else tactics_access(who["member"])


def _short_names(players: list[Member]) -> dict[int, str]:
    """圓圈裡的名字：姓名最後兩個字；當天有兩個人最後兩字相同時改用最後三個字（還是一樣就用全名）。"""
    out = {}
    for size in (2, 3, None):
        pending = [m for m in players if m.id not in out]
        if not pending:
            break
        keys = {}
        for m in pending:
            keys.setdefault(m.name[-size:] if size else m.name, []).append(m)
        for key, ms in keys.items():
            if len(ms) == 1 or size is None:
                for m in ms:
                    out[m.id] = key
    return out


def _players(db: Session, date_id: int) -> list[Member]:
    """當天出賽的球員：身分是球員、有去比賽（不含教練、領隊、只住宿的人）。"""
    q = (select(Member).join(Attendance, Attendance.member_id == Member.id)
         .where(Attendance.date_id == date_id, Attendance.mode.in_(ATTEND_MODES), Attendance.plays.is_(True),
                Member.role == "player").order_by(Member.name))
    return list(db.scalars(q))


def default_opp() -> list[dict]:
    """對方預設 4-3-3（18.3.1）：一開始就擺在上半場，之後可以拖動。"""
    rows = ((0.05, (0.5,)), (0.17, (0.15, 0.38, 0.62, 0.85)), (0.3, (0.3, 0.5, 0.7)), (0.42, (0.2, 0.5, 0.8)))
    out = []
    for y, xs in rows:
        for x in xs:
            out.append({"n": len(out) + 1, "x": x, "y": y})
    return out


def _board(db: Session, date_id: int, player_ids: set[int]) -> dict:
    row = db.get(TacticsBoard, date_id)
    data = json.loads(row.data) if row and row.data else {}
    ours = [p for p in data.get("ours", []) if p.get("member_id") in player_ids]  # 之後改成沒去的人自動拿掉
    opp = data.get("opp") or default_opp()
    return {"ours": ours, "opp": opp, "version": row.version if row else 0,
            "updated_by": row.updated_by if row else "",
            "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
            "dropped": len(data.get("ours", [])) - len(ours)}


@router.get("")
def tactics(who: dict = Depends(current_member_or_admin), db: Session = Depends(get_db)):
    access = _access(who)
    if not access:
        raise HTTPException(status_code=403, detail="戰術板只開放球員、領隊、教練與幹部 / Players, leaders and coaches only")
    matches = {}
    for m in db.scalars(select(MatchInfo).order_by(MatchInfo.kickoff, MatchInfo.id)):
        matches.setdefault(m.date_id, []).append({"opponent": m.opponent, "kickoff": m.kickoff})
    days = []
    for d in sv.dates(db):
        players = _players(db, d.id)
        short = _short_names(players)
        days.append({"id": d.id, "day": d.day.isoformat(), "matches": matches.get(d.id, []),
                     "players": [{"id": m.id, "name": m.name, "short": short[m.id]} for m in players],
                     "board": _board(db, d.id, {m.id for m in players})})
    return {"can_edit": access == "edit", "positions": list(POSITIONS), "days": days}


@router.put("/{date_id}")
def save_board(date_id: int, body: BoardIn, request: Request,
               who: dict = Depends(current_member_or_admin), db: Session = Depends(get_db)):
    check_csrf(request)
    if _access(who) != "edit":
        raise HTTPException(status_code=403, detail="只有管理員、社長、副社長與教練可以編輯戰術板 / Not allowed")
    if db.get(CompetitionDate, date_id) is None:
        raise HTTPException(status_code=404, detail="找不到日期 / Date not found")
    allowed = {m.id for m in _players(db, date_id)}
    if any(p.member_id not in allowed for p in body.ours):
        raise HTTPException(status_code=422, detail="只能放當天出賽的球員，請重新整理 / Only players attending that day")
    row = db.get(TacticsBoard, date_id)
    if row is None:
        row = TacticsBoard(date_id=date_id, version=0)
        db.add(row)
    if body.version != row.version:
        raise HTTPException(status_code=409, detail=f"{row.updated_by or '別人'} 剛剛修改過戰術板，請重新整理後再改 / Updated by someone else")
    row.data = json.dumps({"ours": [p.model_dump() for p in body.ours], "opp": [p.model_dump() for p in body.opp]},
                          ensure_ascii=False)
    row.version += 1
    row.updated_by = hs.actor_of(request, db)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "version": row.version}
