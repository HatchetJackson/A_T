"""推播通知（Web Push）。

- 建立通知（notify.send）時，資料庫寫入後才在背景送推播，不會拖慢網頁回應；寫入失敗（rollback）就不送。
- 推播內容由伺服器加密，只有收件人的裝置解得開；鎖定畫面預設只顯示「你有一則新的○○通知」，
  成員可自己改成顯示發送人與內容開頭。
- 推播服務回傳 404/410（裝置已失效、App 被移除）時，自動刪除那筆訂閱。
- 管理員不收推播；發送人自己不會收到自己發的訊息。
"""
import json
import logging
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import event, select
from sqlalchemy.orm import Session

from . import config
from .db import Car, Member, Message, PushSubscription, SessionLocal

log = logging.getLogger("push")
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="push")
SYNC = False  # 測試時設成 True，直接在同一個執行緒送

CATEGORY = {"announce": "公告", "drivers": "駕駛群組訊息", "direct": "私訊", "reply": "回覆", "meet": "集合通知",
            "lodging": "住宿通知", "transport": "交通通知"}


def _sender(subscription: dict, payload: str):
    """實際送出（測試時會被替換）。"""
    from pywebpush import webpush
    return webpush(subscription, data=payload, vapid_private_key=config.VAPID_PRIVATE_KEY,
                   vapid_claims={"sub": config.VAPID_SUBJECT}, ttl=24 * 3600, timeout=10)


def recipients(db: Session, m: Message) -> set[int]:
    """這則訊息要推播給哪些成員（不含發送人；管理員不收）。"""
    if m.recipient_id is not None:
        out = {m.recipient_id}
    elif m.audience == "all":
        out = set(db.scalars(select(Member.id)))
    elif m.audience == "drivers":
        out = set(db.scalars(select(Car.driver_id)))
    elif m.audience == "lodging":
        out = set(db.scalars(select(Member.id).where(Member.lodging_manager.is_(True))))
    elif m.audience == "transport":
        out = set(db.scalars(select(Member.id).where(Member.transport_manager.is_(True))))
    else:  # admin：只給管理員，不推播
        out = set()
    out.discard(m.sender_member_id)
    return out


def unread_for(db: Session, member: Member) -> int:
    """這位成員目前的未讀數（和網站側邊欄的紅色數字同一個算法），給 App 圖示徽章用。"""
    from sqlalchemy import func

    from .routes_messages import _unread_query
    return int(db.scalar(select(func.count()).select_from(_unread_query(db, member, False).subquery())) or 0)


def payload_for(m: Message, member: Member, badge: int | None = None) -> str:
    label = CATEGORY.get(m.category, "通知")
    if member.push_preview:
        who = m.sender_role if m.kind == "system" or not m.sender_member_id else f"{m.sender_role} {m.sender}"
        body = f"{who}：{m.body[:120]}"
    else:
        body = f"你有一則新的{label}"
    system = m.kind == "system" or m.sender_role == "系統"
    data = {"title": config.APP_TITLE, "body": body, "url": "messages.html?box=" + ("system" if system else "messages"),
            "tag": f"msg-{m.id}"}
    if badge is not None:
        data["badge"] = badge  # App 圖示右上角的未讀數
    return json.dumps(data, ensure_ascii=False)


def deliver(message_ids: list[int]):
    if not config.PUSH_ENABLED or not message_ids:
        return
    with SessionLocal() as db:
        for mid in message_ids:
            m = db.get(Message, mid)
            if m is None:
                continue
            targets = recipients(db, m)
            if not targets:
                continue
            members = {x.id: x for x in db.scalars(select(Member).where(Member.id.in_(targets)))}
            badges: dict[int, int] = {}
            for sub in db.scalars(select(PushSubscription).where(PushSubscription.member_id.in_(targets))):
                info = {"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}
                if sub.member_id not in badges:
                    badges[sub.member_id] = unread_for(db, members[sub.member_id])
                try:
                    _sender(info, payload_for(m, members[sub.member_id], badges[sub.member_id]))
                except Exception as exc:  # 推播失敗不影響網站
                    status = getattr(getattr(exc, "response", None), "status_code", None)
                    if status in (404, 410):
                        db.delete(sub)  # 裝置已失效
                    else:
                        log.warning("push failed (%s)", status or type(exc).__name__)
        db.commit()


def _submit(ids: list[int]):
    if SYNC:
        deliver(ids)
    else:
        _pool.submit(deliver, ids)


@event.listens_for(Session, "after_flush")
def _collect(session, flush_context):
    ids = [o.id for o in session.new if isinstance(o, Message)]
    if ids:
        session.info.setdefault("push_ids", []).extend(ids)


@event.listens_for(Session, "after_commit")
def _send_after_commit(session):
    ids = session.info.pop("push_ids", None)
    if ids and config.PUSH_ENABLED:
        _submit(ids)


@event.listens_for(Session, "after_rollback")
def _drop_on_rollback(session):
    session.info.pop("push_ids", None)
