"""電話簿：誰可以看到誰的手機號碼。所有判斷都在後端，看不到的號碼不會傳到瀏覽器。

- 完整名單：社長、副社長、教練、領隊、住宿負責人、交通負責人（與管理員）。
- 社長、副社長的電話：所有人。
- 住宿負責人的電話：有訂房的人（至少一晚選「和大家一起訂」）。
- 交通負責人的電話：所有駕駛。
- 駕駛 ↔ 乘客：交通「安排完畢」後，兩人在某天同一台車，且今天是那天或前一天（台灣時間），
  比賽日結束後自動看不到。
"""
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import notify as nt
from . import services as sv
from . import tags as tg
from . import transport as tp
from .db import Attendance, Car, Member

FULL_ROLES = ("coach", "leader")
OFFICER = {"president": "社長", "vice_president": "副社長"}


def can_see_all(member: Member | None) -> bool:
    if member is None:
        return False
    return bool(member.officer in OFFICER or member.role in FULL_ROLES
                or member.lodging_manager or member.transport_manager)


def _titles(m: Member) -> list[str]:
    t = []
    if m.officer in OFFICER:
        t.append(OFFICER[m.officer])
    if m.lodging_manager:
        t.append("住宿負責人")
    if m.transport_manager:
        t.append("交通負責人")
    return t


def ride_links(db: Session, member_id: int) -> dict[int, list[str]]:
    """{對方 id: [原因]}：安排完畢、且在可顯示期間內同車的駕駛與乘客。"""
    if not sv.settings(db).transport_locked:
        return {}
    today = nt.today_taipei()
    days = {d.id: d.day for d in sv.dates(db) if d.day - timedelta(days=1) <= today <= d.day}
    if not days:
        return {}
    labels = tp.leg_labels(sv.settings(db).origin_name)
    cars = {c.id: c for c in db.scalars(select(Car))}
    my_car = next((c.id for c in cars.values() if c.driver_id == member_id), None)
    out: dict[int, list[str]] = {}
    for c in tp.valid_choices(db):
        if c.kind != "car" or c.date_id not in days or c.car_id not in cars:
            continue
        when = f"{days[c.date_id].month}/{days[c.date_id].day} {labels[c.leg]['zh']}"
        if c.member_id == member_id:
            out.setdefault(cars[c.car_id].driver_id, []).append(f"你的駕駛（{when}）")
        elif c.car_id == my_car:
            out.setdefault(c.member_id, []).append(f"你的乘客（{when}）")
    return out


def visible_for(db: Session, viewer: Member | None, is_admin: bool) -> list[dict]:
    members = list(db.scalars(select(Member).order_by(Member.name)))
    full = is_admin or can_see_all(viewer)
    drivers = set(db.scalars(select(Car.driver_id)))
    reasons: dict[int, list[str]] = {}
    if not full:
        books = viewer.id in set(db.scalars(select(Attendance.member_id).where(Attendance.mode == "group")))
        is_driver = db.scalar(select(Car.id).where(Car.driver_id == viewer.id)) is not None
        for m in members:
            r = []
            if m.officer in OFFICER:
                r.append(OFFICER[m.officer])
            if m.lodging_manager and books:
                r.append("住宿負責人")
            if m.transport_manager and is_driver:
                r.append("交通負責人")
            if r:
                reasons[m.id] = r
        for mid, r in ride_links(db, viewer.id).items():
            reasons.setdefault(mid, []).extend(r)
    out = []
    for m in members:
        if viewer is not None and m.id == viewer.id:
            continue
        if not full and m.id not in reasons:
            continue
        out.append({"id": m.id, "name": m.name, "phone": m.phone, "titles": tg.tags_of(m, m.id in drivers),
                    "role": m.role, "why": reasons.get(m.id, [])})
    return out
