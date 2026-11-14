"""訊息通知 API。

- 收件匣：成員看得到給所有人、給所有駕駛（自己是駕駛時）、給住宿／交通負責人的回覆（自己是負責人時）、
  給自己的訊息，以及自己發出的訊息。
- 管理員（管理員模式）為了保護隱私，看不到成員之間的私訊、回覆與只給個別成員的系統通知；
  看得到管理員自己發的、給所有人的公告、發給負責人的系統通知（管理員另收一份），
  以及回覆給管理員（或負責人與管理員）的訊息。
- 每則訊息附上：發送人身分、收件人是以什麼身分收到、分類、名字後的身分標籤。
- 發送權限（後端檢查）：
  - 給所有人：管理員、社長、副社長
  - 給所有駕駛：管理員、社長、副社長、交通負責人
  - 給某一個人：管理員、社長、副社長、負責人、教練
- 回覆：任何人都能回覆別人發給他的訊息，收件人由後端依原訊息決定：
  - 有人發的訊息 → 回給那個人；管理員發的 → 回給管理員
  - 系統通知 → 依分類轉給住宿負責人或交通負責人，以及管理員
- 快速回應：收到的訊息可以按「收到」或「有問題」，發送人看得到誰回應了、誰還沒回應。
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import notify as nt
from . import tags as tg
from .db import ADMIN_READER, Car, Member, Message, MessageReaction, MessageRead, get_db
from .schemas import MessageIn, ReactionIn, ReplyIn
from .security import admin_active, check_csrf, perms_of, position_label

router = APIRouter(prefix="/api/messages")

ROLE_LABEL = {"player": "球員", "coach": "教練", "leader": "領隊", "helper": "接送駕駛", "companion": "隨行人員"}
CATEGORY_LABEL = {"announce": "公告", "drivers": "駕駛群組", "direct": "私訊", "reply": "回覆", "meet": "集合通知",
                  "lodging": "住宿通知", "transport": "交通通知"}
GROUP_TO = {"all": "所有人", "drivers": "所有駕駛", "admin": "管理員",
            "lodging": "住宿負責人與管理員", "transport": "交通負責人與管理員"}
GROUP_AS = {"drivers": "駕駛", "admin": "管理員", "lodging": "住宿負責人", "transport": "交通負責人"}
REPLY_LIMIT_PER_HOUR = 30


def _who(request: Request, db: Session) -> tuple[bool, Member | None]:
    """回傳（是否為管理員, 成員）；兩者都不是就拒絕。管理員模式與成員模式不混用。"""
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


def _reader(is_admin: bool, member: Member | None) -> int:
    return ADMIN_READER if is_admin else member.id


def _is_driver(db: Session, member: Member) -> bool:
    return db.scalar(select(Car.id).where(Car.driver_id == member.id)) is not None


def _system_expr():
    """系統自動產生的通知（18.2 起和真人發的訊息分開顯示）。"""
    return or_(Message.kind == "system", Message.sender_role == "系統")


def is_system(m: Message) -> bool:
    return m.kind == "system" or m.sender_role == "系統"


def _admin_sent():
    return and_(Message.sender_member_id.is_(None), ~_system_expr())


def _send_rights(is_admin: bool, member: Member | None) -> dict:
    if is_admin:
        return {"all": True, "drivers": True, "one": True}
    perms = perms_of(member)
    return {"all": "officer" in perms,
            "drivers": "officer" in perms or "transport" in perms,
            "one": bool(perms) or member.role == "coach"}


def _visible(db: Session, member: Member | None, is_admin: bool):
    q = select(Message)
    if is_admin:
        return q.where(or_(_admin_sent(),
                           and_(Message.recipient_id.is_(None),
                                Message.audience.in_(("all", "admin", "lodging", "transport")))))
    groups = ["all"]
    if _is_driver(db, member):
        groups.append("drivers")
    if member.lodging_manager:
        groups.append("lodging")
    if member.transport_manager:
        groups.append("transport")
    return q.where(or_(and_(Message.recipient_id.is_(None), Message.audience.in_(groups)),
                       Message.recipient_id == member.id, Message.sender_member_id == member.id))


def _mine(m: Message, is_admin: bool, member: Member | None) -> bool:
    if is_admin:
        return m.sender_member_id is None and not is_system(m)
    return m.sender_member_id == member.id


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
        return "" if m.kind == "system" or m.sender_member_id is None else m.sender
    return m.sender.split(" ", 1)[1] if " " in m.sender else ""


def _as_role(m: Message, member: Member | None, mine: bool) -> str:
    if mine:
        return ""
    if m.recipient_id is None and m.audience in GROUP_AS:
        return GROUP_AS[m.audience]
    if m.as_role:
        return m.as_role
    if member is None:
        return ""
    if m.recipient_id is None:
        return ROLE_LABEL.get(member.role, "成員")
    return "個人" if m.kind == "direct" else ""


def _intended(m: Message, members: set[int], drivers: set[int]) -> set[int]:
    """應該收到這則訊息的成員（用來算誰還沒回應）。"""
    if m.recipient_id is not None:
        return {m.recipient_id} & members
    if m.audience == "all":
        return members - {m.sender_member_id}
    if m.audience == "drivers":
        return drivers - {m.sender_member_id}
    return set()


@router.get("")
def inbox(request: Request, db: Session = Depends(get_db)):
    is_admin, member = _who(request, db)
    reader = _reader(is_admin, member)
    rows = list(db.scalars(_visible(db, member, is_admin).order_by(Message.at.desc(), Message.id.desc()).limit(300)))
    ids = [m.id for m in rows]
    read = set(db.scalars(select(MessageRead.message_id).where(MessageRead.member_id == reader)))
    names = dict(db.execute(select(Member.id, Member.name)).all())
    tags = tg.all_tags(db)
    reactions: dict[int, dict[int, str]] = {}
    for mid, who, kind in db.execute(select(MessageReaction.message_id, MessageReaction.member_id, MessageReaction.kind)
                                     .where(MessageReaction.message_id.in_(ids))):
        reactions.setdefault(mid, {})[who] = kind
    parents = {p.id: p for p in db.scalars(select(Message).where(
        Message.id.in_([m.parent_id for m in rows if m.parent_id])))} if any(m.parent_id for m in rows) else {}
    members = set(names)
    drivers = set(db.scalars(select(Car.driver_id)))
    out = []
    for m in rows:
        mine = _mine(m, is_admin, member)
        system = is_system(m)
        item = {
            "id": m.id,
            "at": (m.at if m.at.tzinfo else m.at.replace(tzinfo=timezone.utc)).isoformat(),
            "kind": m.kind, "body": m.body,
            "box": "system" if system else "messages",
            "sender": m.sender, "sender_name": _sender_name(m), "sender_role": _sender_role(m),
            "sender_tags": tags.get(m.sender_member_id, []) if m.sender_member_id else [],
            "as_role": _as_role(m, member, mine),
            "category": _category(m),
            "to": names.get(m.recipient_id, "（已刪除的成員）") if m.recipient_id is not None else GROUP_TO.get(m.audience, "所有人"),
            "to_tags": tags.get(m.recipient_id, []) if m.recipient_id is not None else [],
            "sent_by_me": mine,
            "unread": not mine and m.id not in read,
            "can_reply": not mine,
            "can_react": not mine and not system and member is not None,
            "my_reaction": reactions.get(m.id, {}).get(member.id) if member else None,
        }
        p = parents.get(m.parent_id)
        if p is not None:
            item["reply_to"] = {"sender": _sender_name(p) or _sender_role(p), "snippet": p.body[:60]}
        if mine and not system:
            # 發送人看得到快速回應的統計
            r = reactions.get(m.id, {})
            target = _intended(m, members, drivers)
            item["reactions"] = {
                "ok": sorted(names.get(i, "?") for i, k in r.items() if k == "ok"),
                "question": sorted(names.get(i, "?") for i, k in r.items() if k == "question"),
                "none": sorted(names[i] for i in target - set(r) if i in names),
                "total": len(target),
            }
        out.append(item)
    rights = _send_rights(is_admin, member)
    return {
        "can_send": any(rights.values()),
        "rights": rights,
        "categories": CATEGORY_LABEL,
        "messages": out,
        "members": [{"id": i, "name": n, "tags": tags.get(i, [])} for i, n in sorted(names.items(), key=lambda x: x[1])]
        if rights["one"] else [],
    }


def _unread_query(db: Session, member: Member | None, is_admin: bool, box: str | None = None):
    reader = _reader(is_admin, member)
    q = _visible(db, member, is_admin)
    if box == "system":
        q = q.where(_system_expr())
    elif box == "messages":
        q = q.where(~_system_expr())
    q = (q
         .outerjoin(MessageRead, (MessageRead.message_id == Message.id) & (MessageRead.member_id == reader))
         .where(MessageRead.id.is_(None)))
    if is_admin:
        return q.where(~_admin_sent())
    return q.where(or_(Message.sender_member_id.is_(None), Message.sender_member_id != member.id))


@router.get("/unread")
def unread_count(request: Request, db: Session = Depends(get_db)):
    is_admin, member = _who(request, db)
    nt.daily_cleanup(db)  # 每天最多一次：刪除超過 180 天且大家都已讀的通知
    count = lambda box=None: db.scalar(select(func.count()).select_from(_unread_query(db, member, is_admin, box).subquery()))
    return {"count": count(), "messages": count("messages"), "system": count("system")}


@router.post("/read")
def mark_read(request: Request, box: str | None = None, db: Session = Depends(get_db)):
    """全部標為已讀；box=messages／system 時只標記該分頁。"""
    check_csrf(request)
    if box not in (None, "messages", "system"):
        raise HTTPException(status_code=422, detail="box 只能是 messages 或 system")
    is_admin, member = _who(request, db)
    reader = _reader(is_admin, member)
    for m in db.scalars(_unread_query(db, member, is_admin, box)):
        db.add(MessageRead(message_id=m.id, member_id=reader))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # 同時從兩個分頁標記已讀時可能重複，忽略即可
    return {"ok": True}


def _get_visible(db: Session, message_id: int, member: Member | None, is_admin: bool) -> Message:
    m = db.scalar(_visible(db, member, is_admin).where(Message.id == message_id))
    if m is None:
        raise HTTPException(status_code=404, detail="找不到訊息 / Message not found")
    return m


@router.post("/{message_id}/read")
def mark_one_read(message_id: int, request: Request, db: Session = Depends(get_db)):
    """手動把單一則訊息設成已讀。"""
    check_csrf(request)
    is_admin, member = _who(request, db)
    _get_visible(db, message_id, member, is_admin)
    reader = _reader(is_admin, member)
    if db.scalar(select(MessageRead).where(MessageRead.message_id == message_id,
                                           MessageRead.member_id == reader)) is None:
        db.add(MessageRead(message_id=message_id, member_id=reader))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return {"ok": True}


def _sender_of(is_admin: bool, member: Member | None) -> tuple[str, str, int | None]:
    if is_admin:
        return "管理員", "管理員", None
    return member.name, position_label(member) or ROLE_LABEL.get(member.role, "成員"), member.id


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
    sender, role, sender_id = _sender_of(is_admin, member)
    if target == "drivers" and not is_admin and "transport" in perms_of(member) and "officer" not in perms_of(member):
        role = "交通負責人"
    nt.send(db, body.recipient_id, body.body, sender=sender, sender_role=role,
            kind="broadcast" if body.recipient_id is None else "direct", sender_member_id=sender_id,
            category={"all": "announce", "drivers": "drivers", "one": "direct"}[target],
            audience=body.audience if body.recipient_id is None else "all")
    db.commit()
    return {"ok": True, "at": datetime.now(timezone.utc).isoformat()}


@router.post("/{message_id}/reply")
def reply(message_id: int, body: ReplyIn, request: Request, db: Session = Depends(get_db)):
    """回覆收到的訊息。收件人由後端依原訊息決定，不能指定其他人。"""
    check_csrf(request)
    is_admin, member = _who(request, db)
    parent = _get_visible(db, message_id, member, is_admin)
    if _mine(parent, is_admin, member):
        raise HTTPException(status_code=422, detail="不能回覆自己發的訊息 / You can't reply to your own message")
    if not is_admin:
        since = datetime.now(timezone.utc) - timedelta(hours=1)
        recent = db.scalar(select(func.count()).select_from(Message).where(
            Message.sender_member_id == member.id, Message.parent_id.is_not(None), Message.at >= since))
        if recent >= REPLY_LIMIT_PER_HOUR:
            raise HTTPException(status_code=429, detail="回覆太頻繁，請稍後再試 / Too many replies, try again later")

    recipient, audience, as_role = None, "all", ""
    if parent.sender_member_id is not None:
        if db.get(Member, parent.sender_member_id) is None:
            raise HTTPException(status_code=404, detail="原發送人已不在名單中 / The sender no longer exists")
        recipient, as_role = parent.sender_member_id, "原發送人"
    elif not is_system(parent) or _category(parent) == "announce":
        audience = "admin"  # 管理員發的訊息、系統公告（例如比賽日異動）：回給管理員
    else:
        # 系統通知：依分類轉給負責人（與管理員）
        audience = "lodging" if _category(parent) == "lodging" else "transport"
    sender, role, sender_id = _sender_of(is_admin, member)
    nt.send(db, recipient, body.body, sender=sender, sender_role=role, kind="direct", sender_member_id=sender_id,
            category="reply", audience=audience, as_role=as_role, parent_id=parent.id)
    # 回覆了就代表看過原訊息
    reader = _reader(is_admin, member)
    if db.scalar(select(MessageRead).where(MessageRead.message_id == parent.id, MessageRead.member_id == reader)) is None:
        db.add(MessageRead(message_id=parent.id, member_id=reader))
    db.commit()
    return {"ok": True, "to": GROUP_TO.get(audience) if recipient is None else db.get(Member, recipient).name}


@router.post("/{message_id}/react")
def react(message_id: int, body: ReactionIn, request: Request, db: Session = Depends(get_db)):
    """快速回應：收到／有問題（再按一次或傳 null 取消）。系統通知不能回應。"""
    check_csrf(request)
    is_admin, member = _who(request, db)
    if is_admin:
        raise HTTPException(status_code=403, detail="管理員不能使用快速回應")
    m = _get_visible(db, message_id, member, is_admin)
    if is_system(m) or _mine(m, is_admin, member):
        raise HTTPException(status_code=422, detail="這則訊息不能回應 / Can't react to this message")
    db.execute(delete(MessageReaction).where(MessageReaction.message_id == m.id, MessageReaction.member_id == member.id))
    if body.kind:
        db.add(MessageReaction(message_id=m.id, member_id=member.id, kind=body.kind))
    if db.scalar(select(MessageRead).where(MessageRead.message_id == m.id, MessageRead.member_id == member.id)) is None:
        db.add(MessageRead(message_id=m.id, member_id=member.id))
    db.commit()
    return {"ok": True}
