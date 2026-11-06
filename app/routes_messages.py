"""訊息通知 API。

- 收件匣：成員看得到「給所有人」與「給自己」的訊息，以及自己發出的訊息；管理員看得到全部。
- 發送：管理員、檢視者、教練可以發給所有人或指定某個人。
- 系統通知（例如有人取消搭車）由 notify.py 自動產生。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import notify as nt
from .config import ADMIN_EMAILS
from .db import Member, Message, MessageRead, get_db
from .schemas import MessageIn
from .security import admin_active, check_csrf, perms_of, position_label

router = APIRouter(prefix="/api/messages")


def _who(request: Request, db: Session) -> tuple[bool, Member | None]:
    """回傳（是否為管理員, 成員）；兩者都不是就拒絕。"""
    # 管理員模式只用管理員身分、成員模式只用成員身分，兩者不混用
    is_admin = admin_active(request)
    member = None
    mid = request.session.get("member_id")
    if not is_admin and mid is not None:
        m = db.get(Member, mid)
        if m and m.token_version == request.session.get("member_ver"):
            member = m
    if not is_admin and member is None:
        raise HTTPException(status_code=401, detail="請先登入 / Please log in")
    return is_admin, member


def _can_send(is_admin: bool, member: Member | None) -> bool:
    return is_admin or bool(member and (perms_of(member) or member.role == "coach"))


def _visible(member: Member | None, is_admin: bool):
    q = select(Message)
    if member is not None and not is_admin:
        q = q.where(or_(Message.recipient_id.is_(None), Message.recipient_id == member.id,
                        Message.sender_member_id == member.id))
    return q


@router.get("")
def inbox(request: Request, db: Session = Depends(get_db)):
    is_admin, member = _who(request, db)
    rows = list(db.scalars(_visible(member, is_admin).order_by(Message.at.desc(), Message.id.desc()).limit(300)))
    read = set()
    if member:
        read = set(db.scalars(select(MessageRead.message_id).where(MessageRead.member_id == member.id)))
    names = dict(db.execute(select(Member.id, Member.name)).all())
    out = []
    for m in rows:
        mine = member is not None and m.sender_member_id == member.id
        out.append({
            "id": m.id,
            "at": (m.at if m.at.tzinfo else m.at.replace(tzinfo=timezone.utc)).isoformat(),
            "kind": m.kind, "sender": m.sender, "body": m.body,
            "to": "所有人" if m.recipient_id is None else names.get(m.recipient_id, "（已刪除的成員）"),
            "sent_by_me": mine,
            "unread": bool(member) and not mine and m.id not in read,
        })
    can_send = _can_send(is_admin, member)
    return {
        "can_send": can_send,
        "messages": out,
        "members": [{"id": i, "name": n} for i, n in sorted(names.items(), key=lambda x: x[1])] if can_send else [],
    }


@router.get("/unread")
def unread_count(request: Request, db: Session = Depends(get_db)):
    is_admin, member = _who(request, db)
    if member is None:
        return {"count": 0}
    read = set(db.scalars(select(MessageRead.message_id).where(MessageRead.member_id == member.id)))
    ids = db.scalars(_visible(member, False).where(or_(Message.sender_member_id.is_(None),
                                                        Message.sender_member_id != member.id)))
    return {"count": sum(1 for m in ids if m.id not in read)}


@router.post("/read")
def mark_read(request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    is_admin, member = _who(request, db)
    if member is None:
        return {"ok": True}
    read = set(db.scalars(select(MessageRead.message_id).where(MessageRead.member_id == member.id)))
    for m in db.scalars(_visible(member, False)):
        if m.id not in read:
            db.add(MessageRead(message_id=m.id, member_id=member.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # 同時從兩個分頁標記已讀時可能重複，忽略即可
    return {"ok": True}


@router.post("/{message_id}/read")
def mark_one_read(message_id: int, request: Request, db: Session = Depends(get_db)):
    """手動把單一則訊息設成已讀。"""
    check_csrf(request)
    is_admin, member = _who(request, db)
    if member is None:
        return {"ok": True}
    visible = db.scalar(_visible(member, False).where(Message.id == message_id))
    if visible is None:
        raise HTTPException(status_code=404, detail="找不到訊息 / Message not found")
    if db.scalar(select(MessageRead).where(MessageRead.message_id == message_id,
                                           MessageRead.member_id == member.id)) is None:
        db.add(MessageRead(message_id=message_id, member_id=member.id))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"ok": True}


@router.post("")
def send_message(body: MessageIn, request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    is_admin, member = _who(request, db)
    if not _can_send(is_admin, member):
        raise HTTPException(status_code=403, detail="只有管理員、檢視者、教練可以發訊息 / Not allowed to send messages")
    if body.recipient_id is not None and db.get(Member, body.recipient_id) is None:
        raise HTTPException(status_code=404, detail="找不到收件人 / Recipient not found")
    if member and not is_admin:
        role = position_label(member) or "教練"
        sender = f"{role} {member.name}"
    else:
        sender = "管理員"
    nt.send(db, body.recipient_id, body.body, sender=sender,
            kind="broadcast" if body.recipient_id is None else "direct",
            sender_member_id=member.id if member and not is_admin else None)
    db.commit()
    return {"ok": True, "at": datetime.now(timezone.utc).isoformat()}
