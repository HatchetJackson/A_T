"""變更紀錄：出席、房間、交通的每一次修改都記下來，方便事後確認（例如訂房後有人改選項）。"""
from datetime import datetime, timezone

from fastapi import Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import services as sv
from .db import Assignment, ChangeLog, CompetitionDate, Member, Room

MODE_ZH = {"group": "和大家一起訂", "self": "自己訂", "day_trip": "當日返回", "absent": "沒有去"}
KIND_ZH = {"minibus": "小巴", "self": "自行前往", "drive": "自己開車"}


def attendance_text(mode: str | None, plays: bool, lodging: bool) -> str:
    if mode is None:
        return "未填寫"
    if not lodging:
        return "沒有去" if mode == "absent" else "會去"
    text = MODE_ZH.get(mode, mode)
    return text + "（只住宿）" if not plays else text


def actor_of(request: Request, db: Session) -> str:
    """用目前的登入身分描述「誰改的」。"""
    from .security import admin_active
    if admin_active(request):
        return "管理員"
    mid = request.session.get("member_id")
    m = db.get(Member, mid) if mid is not None else None
    if m is None:
        return "未知"
    from .security import position_label
    pos = position_label(m)
    return f"{pos} {m.name}" if pos else m.name


def log(db: Session, member: Member, kind: str, date_id: int | None, before: str, after: str,
        actor: str, item: str = ""):
    if before == after:
        return
    d = db.get(CompetitionDate, date_id) if date_id else None
    db.add(ChangeLog(at=datetime.now(timezone.utc), member_id=member.id, member_name=member.name, kind=kind,
                     day=d.day.isoformat() if d else "", item=item[:60], before=before[:80], after=after[:80],
                     actor=actor[:60], phase=sv.settings(db).phase))


def rooms_of(db: Session, member_id: int) -> dict[int, str]:
    """{date_id: 房間名稱}"""
    return dict(db.execute(select(Assignment.date_id, Room.label).join(Room, Room.id == Assignment.room_id)
                           .where(Assignment.member_id == member_id)).all())


def log_room_diff(db: Session, member: Member, before: dict[int, str], actor: str):
    after = rooms_of(db, member.id)
    for did in set(before) | set(after):
        log(db, member, "room", did, before.get(did, "未選房"), after.get(did, "未選房"), actor)


def list_logs(db: Session, member_id: int | None, kind: str | None, day: str | None, limit: int = 500):
    q = select(ChangeLog).order_by(ChangeLog.at.desc(), ChangeLog.id.desc()).limit(limit)
    if member_id:
        q = q.where(ChangeLog.member_id == member_id)
    if kind:
        q = q.where(ChangeLog.kind == kind)
    if day:
        q = q.where(ChangeLog.day == day)
    return [{"at": c.at.isoformat() if c.at.tzinfo else c.at.replace(tzinfo=timezone.utc).isoformat(),
             "member_id": c.member_id, "member": c.member_name, "kind": c.kind, "day": c.day, "item": c.item,
             "before": c.before, "after": c.after, "actor": c.actor, "phase": c.phase}
            for c in db.scalars(q)]
