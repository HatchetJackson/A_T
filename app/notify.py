"""系統自動通知：住宿或交通有變動時，通知相關的人（檢視者、駕駛）。
只依賴資料表，避免和其他模組互相 import。"""
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .db import Car, CompetitionDate, Member, Message


def day_text(db: Session, date_id: int | None) -> str:
    d = db.get(CompetitionDate, date_id) if date_id else None
    return f"{d.day.month}/{d.day.day}" if d else ""


def send(db: Session, recipient_id: int | None, body: str, sender: str = "系統通知",
         kind: str = "system", sender_member_id: int | None = None):
    db.add(Message(at=datetime.now(timezone.utc), kind=kind, sender=sender[:60],
                   sender_member_id=sender_member_id, recipient_id=recipient_id, body=body[:1000]))


def to_managers(db: Session, kind: str, body: str):
    """通知負責的人：kind 為 lodging（住宿負責人）或 transport（交通負責人）；社長、副社長都會收到。"""
    flag = Member.lodging_manager if kind == "lodging" else Member.transport_manager
    q = select(Member.id).where(or_(flag.is_(True), Member.officer.in_(("president", "vice_president"))))
    for mid in db.scalars(q):
        send(db, mid, body)


def driver_of(db: Session, car_id: int | None) -> int | None:
    car = db.get(Car, car_id) if car_id else None
    return car.driver_id if car else None
