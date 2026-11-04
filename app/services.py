"""共用的資料查詢與商業規則，讓成員端與管理端用同一套邏輯。"""
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .db import (AppSettings, Assignment, Attendance, CompetitionDate, Member,
                 Room, RoomType)


def settings(db: Session) -> AppSettings:
    return db.get(AppSettings, 1)


def dates(db: Session) -> list[CompetitionDate]:
    return list(db.scalars(select(CompetitionDate).order_by(CompetitionDate.day)))


def mode_of(db: Session, member_id: int, date_id: int) -> str:
    a = db.scalar(select(Attendance).where(Attendance.member_id == member_id,
                                           Attendance.date_id == date_id))
    return a.mode if a else "absent"


def rooms_with_occupants(db: Session, date_id: int) -> list[dict]:
    types = {t.id: t for t in db.scalars(select(RoomType))}
    rooms = db.scalars(select(Room).where(Room.date_id == date_id).order_by(Room.room_type_id, Room.id))
    rows = db.execute(
        select(Assignment.id, Assignment.room_id, Member.id, Member.name)
        .join(Member, Member.id == Assignment.member_id)
        .where(Assignment.date_id == date_id)
        .order_by(Assignment.id)
    ).all()
    occ: dict[int, list] = {}
    for aid, rid, mid, name in rows:
        occ.setdefault(rid, []).append({"assignment_id": aid, "member_id": mid, "name": name})
    out = []
    for r in rooms:
        t = types[r.room_type_id]
        out.append({"id": r.id, "label": r.label, "type": t.name,
                    "capacity": t.capacity, "occupants": occ.get(r.id, [])})
    return out


def date_counts(db: Session, date_id: int, total_members: int) -> dict:
    rows = db.execute(select(Attendance.mode, func.count())
                      .where(Attendance.date_id == date_id)
                      .group_by(Attendance.mode)).all()
    c = {"group": 0, "self": 0, "day_trip": 0, "absent": 0}
    for mode, n in rows:
        c[mode] = n
    c["unfilled"] = total_members - sum(c.values())
    return c


def group_names(db: Session, date_id: int) -> list[str]:
    return list(db.scalars(
        select(Member.name).join(Attendance, Attendance.member_id == Member.id)
        .where(Attendance.date_id == date_id, Attendance.mode == "group")
        .order_by(Member.name)))


def remove_assignments_not_group(db: Session, member_id: int):
    """若某天不再是「一起訂」，自動把他從那天的房間移出。"""
    group_dates = select(Attendance.date_id).where(Attendance.member_id == member_id,
                                                   Attendance.mode == "group")
    db.execute(delete(Assignment).where(Assignment.member_id == member_id,
                                        Assignment.date_id.not_in(group_dates)))
