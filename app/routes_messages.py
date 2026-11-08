"""訊息通知 API。

- 收件匣：成員看得到「給所有人」、「給所有駕駛」（自己是駕駛時）與「給自己」的訊息，以及自己發出的訊息；
  管理員（管理員模式）看得到全部。
- 每則訊息附上：發送人身分（系統、管理員、社長、駕駛…）、收件人是以什麼身分收到（球員、交通負責人、乘客…）、分類。
- 發送權限（後端檢查）：
  - 給所有人：管理員、社長、副社長
  - 給所有駕駛：管理員、社長、副社長、交通負責人
  - 給某一個人：管理員、社長、副社長、負責人、教練
- 系統通知（例如有人取消搭車）由 notify.py 自動產生。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import notify as nt
from .db import Car, Member, Message, MessageRead, get_db
from .schemas import MessageIn
from .security import admin_active, check_csrf, perms_of, position_label

router = APIRouter(prefix="/api/messages")

ROLE_LABEL = {"player": "球員", "coach": "教練", "leader": "領隊", "helper": "接送駕駛", "companion": "隨行人員"}
CATEGORY_LABEL = {"announce": "公告", "drivers": "駕駛群組", "direct": "私訊", "meet": "集合通知",
                  "lodging": "住宿通知", "transport": "交通通知"}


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


def _is_driver(db: Session, member: Member) -> bool:
    return db.scalar(select(Car.id).where(Car.driver_id == member.id)) is not None


def _send_rights(is_admin: bool, member: Member | None) -> dict:
    if is_admin:
        return {"all": True, "drivers": True, "one": True}
    perms = perms_of(member)
    return {"all": "officer" in perms,
            "drivers": "officer" in perms or "transport" in perms,
            "one": bool(perms) or member.role == "coach"}


def _visible(db: Session, member: Member | None, is_admin: bool):
    q = select(Message)
    if member is not None and not is_admin:
        group = Message.recipient_id.is_(None) & (Message.audience != "drivers")
        if _is_driver(db, member):
            group = Message.recipient_id.is_(None)
        q = q.where(or_(group, Message.recipient_id == member.id, Message.sender_member_id == member.id))
    return q


def _category(m: Message) -> str:
    if m.category:
        return m.category
    # 版本 15 以前的訊息沒有分類：依種類與內容推斷
    if m.kind == "broadcast":
        return "announce"
    if m.kind == "direct":
        return "meet" if m.body.startswith("【集合】") else "direct"
    if m.body.startswith(("【出席變更】", "【新填寫】", "【房間")):
        return "lodging"
    return "transport"


def _sender_role(m: Message) -> str:
    if m.sender_role:
        return m.sender_role
    if m.kind == "system":
        return "系統"
    return m.sender.split(" ")[0] if " " in m.sender else m.sender


def _sender_name(m: Message) -> str:
    if m.sender_role or m.kind == "system":
        return "" if m.kind == "system" else m.sender
    return m.sender.split(" ", 1)[1] if " " in m.sender else ""


def _as_role(m: Message, member: Member | None) -> str:
    if member is None:
        return ""
    if m.sender_member_id == member.id and m.recipient_id != member.id:
        return "發送者"
    if m.as_role:
        return m.as_role
    if m.recipient_id is None:
        return "駕駛" if m.audience == "drivers" else ROLE_LABEL.get(member.role, "成員")
    return "個人" if m.kind == "direct" else ""


@router.get("")
def inbox(request: Request, db: Session = Depends(get_db)):
    is_admin, member = _who(request, db)
    rows = list(db.scalars(_visible(db, member, is_admin).order_by(Message.at.desc(), Message.id.desc()).limit(300)))
    read = set()
    if member:
        read = set(db.scalars(select(MessageRead.message_id).where(MessageRead.member_id == member.id)))
    names = dict(db.execute(select(Member.id, Member.name)).all())
    out = []
    for m in rows:
        mine = member is not None and m.sender_member_id == member.id
        if m.recipient_id is not None:
            to = names.get(m.recipient_id, "（已刪除的成員）")
        else:
            to = "所有駕駛" if m.audience == "drivers" else "所有人"
        out.append({
            "id": m.id,
            "at": (m.at if m.at.tzinfo else m.at.replace(tzinfo=timezone.utc)).isoformat(),
            "kind": m.kind, "body": m.body,
            "sender": m.sender, "sender_name": _sender_name(m), "sender_role": _sender_role(m),
            "as_role": _as_role(m, member),
            "category": _category(m),
            "to": to,
            "sent_by_me": mine,
            "unread": bool(member) and not mine and m.id not in read,
        })
    rights = _send_rights(is_admin, member)
    can_send = any(rights.values())
    return {
        "can_send": can_send,
        "rights": rights,
        "categories": CATEGORY_LABEL,
        "messages": out,
        "members": [{"id": i, "name": n} for i, n in sorted(names.items(), key=lambda x: x[1])] if rights["one"] else [],
    }


@router.get("/unread")
def unread_count(request: Request, db: Session = Depends(get_db)):
    is_admin, member = _who(request, db)
    nt.daily_cleanup(db)  # 每天最多一次：刪除超過 180 天且大家都已讀的通知
    if member is None:
        return {"count": 0}
    # 直接讓資料庫計算：看得到、不是自己發的、而且沒有已讀紀錄
    unread = (_visible(db, member, False)
              .outerjoin(MessageRead, (MessageRead.message_id == Message.id) & (MessageRead.member_id == member.id))
              .where(MessageRead.id.is_(None),
                     or_(Message.sender_member_id.is_(None), Message.sender_member_id != member.id)))
    return {"count": db.scalar(select(func.count()).select_from(unread.subquery()))}


@router.post("/read")
def mark_read(request: Request, db: Session = Depends(get_db)):
    check_csrf(request)
    is_admin, member = _who(request, db)
    if member is None:
        return {"ok": True}
    unread = (_visible(db, member, False)
              .outerjoin(MessageRead, (MessageRead.message_id == Message.id) & (MessageRead.member_id == member.id))
              .where(MessageRead.id.is_(None)))
    for m in db.scalars(unread):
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
    visible = db.scalar(_visible(db, member, False).where(Message.id == message_id))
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
    rights = _send_rights(is_admin, member)
    target = "one" if body.recipient_id is not None else body.audience
    if not rights[target]:
        detail = {"all": "只有社長、副社長與管理員可以發給所有人 / Only officers can message everyone",
                  "drivers": "只有社長、副社長、交通負責人與管理員可以發給所有駕駛 / Not allowed",
                  "one": "你沒有發訊息的權限 / Not allowed to send messages"}[target]
        raise HTTPException(status_code=403, detail=detail)
    if body.recipient_id is not None and db.get(Member, body.recipient_id) is None:
        raise HTTPException(status_code=404, detail="找不到收件人 / Recipient not found")
    if is_admin:
        sender, role = "管理員", "管理員"
    else:
        sender, role = member.name, position_label(member) or ROLE_LABEL.get(member.role, "成員")
    if target == "drivers" and not is_admin and "transport" in perms_of(member) and "officer" not in perms_of(member):
        role = "交通負責人"
    nt.send(db, body.recipient_id, body.body, sender=sender, sender_role=role,
            kind="broadcast" if body.recipient_id is None else "direct",
            sender_member_id=member.id if member and not is_admin else None,
            category={"all": "announce", "drivers": "drivers", "one": "direct"}[target],
            audience=body.audience if body.recipient_id is None else "all")
    db.commit()
    return {"ok": True, "at": datetime.now(timezone.utc).isoformat()}
