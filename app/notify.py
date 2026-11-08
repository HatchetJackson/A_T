"""系統自動通知：住宿或交通有變動時，通知相關的人（檢視者、駕駛）。
只依賴資料表，避免和其他模組互相 import。"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from .db import ADMIN_READER, Car, CompetitionDate, Member, Message, MessageReaction, MessageRead


def day_text(db: Session, date_id: int | None) -> str:
    d = db.get(CompetitionDate, date_id) if date_id else None
    return f"{d.day.month}/{d.day.day}" if d else ""


# 訊息分類
CATEGORIES = ("announce", "drivers", "direct", "meet", "lodging", "transport")
OFFICER_LABEL = {"president": "社長", "vice_president": "副社長"}


def send(db: Session, recipient_id: int | None, body: str, sender: str = "系統通知",
         kind: str = "system", sender_member_id: int | None = None, *, sender_role: str = "系統",
         as_role: str = "", category: str = "", audience: str = "all", parent_id: int | None = None) -> Message:
    """sender_role：發送人身分；as_role：收件人以什麼身分收到；category：分類。"""
    if not category:
        category = {"broadcast": "announce", "direct": "direct"}.get(kind, "transport")
    msg = Message(at=datetime.now(timezone.utc), kind=kind, sender=sender[:60],
                  sender_member_id=sender_member_id, recipient_id=recipient_id, body=body[:1000],
                  sender_role=sender_role[:20], as_role=as_role[:30], category=category, audience=audience,
                  parent_id=parent_id)
    db.add(msg)
    return msg


def to_managers(db: Session, kind: str, body: str):
    """通知負責的人：kind 為 lodging（住宿負責人）或 transport（交通負責人）；社長、副社長與管理員都會收到。
    每位收件人記下他是以什麼身分收到（負責人優先，其次是社長／副社長）。"""
    flag = Member.lodging_manager if kind == "lodging" else Member.transport_manager
    q = select(Member).where(or_(flag.is_(True), Member.officer.in_(("president", "vice_president"))))
    manager = "住宿負責人" if kind == "lodging" else "交通負責人"
    for m in db.scalars(q):
        is_manager = m.lodging_manager if kind == "lodging" else m.transport_manager
        send(db, m.id, body, as_role=manager if is_manager else OFFICER_LABEL.get(m.officer, ""), category=kind)
    # 管理員也收一份（管理員看得到給負責人的系統通知，但看不到成員的私訊與給個人的通知）
    send(db, None, body, as_role="管理員", category=kind, audience="admin")


def driver_of(db: Session, car_id: int | None) -> int | None:
    car = db.get(Car, car_id) if car_id else None
    return car.driver_id if car else None


# ---- 舊通知自動清理 ----
RETENTION_DAYS = 180
TAIPEI = timezone(timedelta(hours=8))  # 台灣沒有日光節約時間，用固定 +8 即可


def today_taipei():
    return datetime.now(TAIPEI).date()


def cleanup_old_messages(db: Session, now: datetime | None = None) -> int:
    """刪除超過 RETENTION_DAYS 天、而且所有該收到的人都已讀的通知（連同已讀紀錄）。
    還有人沒讀的就保留，不論多舊。回傳刪除的則數。"""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    old = list(db.scalars(select(Message).where(Message.at < cutoff)))
    if not old:
        return 0
    members = set(db.scalars(select(Member.id)))
    drivers = set(db.scalars(select(Car.driver_id)))
    lodging_mgrs = set(db.scalars(select(Member.id).where(Member.lodging_manager.is_(True))))
    transport_mgrs = set(db.scalars(select(Member.id).where(Member.transport_manager.is_(True))))
    old_ids = [m.id for m in old]
    reads: dict[int, set[int]] = {}
    for mid, member_id in db.execute(select(MessageRead.message_id, MessageRead.member_id)
                                     .where(MessageRead.message_id.in_(old_ids))):
        reads.setdefault(mid, set()).add(member_id)
    gone = []
    for m in old:
        if m.recipient_id is not None:
            should = {m.recipient_id} & members  # 收件人已刪除就沒有人需要讀
        elif m.audience == "admin":
            should = {ADMIN_READER}
        elif m.audience in ("lodging", "transport"):
            should = (lodging_mgrs if m.audience == "lodging" else transport_mgrs) | {ADMIN_READER}
        else:
            should = (drivers if m.audience == "drivers" else members) - {m.sender_member_id}
        if should <= reads.get(m.id, set()):
            gone.append(m.id)
    if gone:
        db.execute(delete(MessageRead).where(MessageRead.message_id.in_(gone)))
        db.execute(delete(MessageReaction).where(MessageReaction.message_id.in_(gone)))
        db.execute(delete(Message).where(Message.id.in_(gone)))
    return len(gone)


def daily_cleanup(db: Session):
    """一天最多清理一次（網站啟動或有人開頁面時檢查）。"""
    from . import services as sv
    s = sv.settings(db)
    today = today_taipei()
    if s.messages_cleaned_on == today:
        return
    cleanup_old_messages(db)
    s.messages_cleaned_on = today
    db.commit()
