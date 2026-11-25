"""推播通知 API（只給成員；管理員不收推播）。"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import config
from . import push as pu
from .db import Member, PushSubscription, get_db
from .schemas import PushEndpointIn, PushPreviewIn, PushSubIn
from .security import admin_active, current_member

router = APIRouter(prefix="/api/push")
MAX_DEVICES = 10  # 每人最多幾台裝置


@router.get("/config")
def push_config(request: Request, db: Session = Depends(get_db)):
    """前端需要的公鑰（公鑰本來就是公開的）與這個人的設定。"""
    if admin_active(request):
        return {"enabled": False, "reason": "admin"}
    member = current_member(request, db)
    return {"enabled": config.PUSH_ENABLED, "public_key": config.VAPID_PUBLIC_KEY if config.PUSH_ENABLED else "",
            "preview": member.push_preview,
            "devices": len(list(db.scalars(select(PushSubscription.id).where(PushSubscription.member_id == member.id))))}


@router.post("/subscribe")
def subscribe(body: PushSubIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    if not config.PUSH_ENABLED:
        raise HTTPException(status_code=503, detail="推播尚未設定 / Push is not configured")
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is None:
        count = len(list(db.scalars(select(PushSubscription.id).where(PushSubscription.member_id == member.id))))
        if count >= MAX_DEVICES:
            raise HTTPException(status_code=409, detail=f"最多 {MAX_DEVICES} 台裝置，請先在其他裝置關閉推播")
        sub = PushSubscription(endpoint=body.endpoint, created_at=datetime.now(timezone.utc), member_id=member.id,
                               p256dh="", auth="")
        db.add(sub)
    # 同一台裝置換人登入：改綁定到目前的人
    sub.member_id, sub.p256dh, sub.auth = member.id, body.keys.p256dh, body.keys.auth
    db.commit()
    return {"ok": True}


@router.post("/unsubscribe")
def unsubscribe(body: PushEndpointIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    db.execute(delete(PushSubscription).where(PushSubscription.endpoint == body.endpoint,
                                              PushSubscription.member_id == member.id))
    db.commit()
    return {"ok": True}


@router.post("/claim")
def claim_device(body: PushEndpointIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    """登入後確認這台裝置：如果它還綁著別人的推播（例如上一個人沒登出），就解除，避免收到別人的通知。
    只有真的持有這台裝置的人才知道 endpoint。回傳這台裝置是否已為目前的人開啟推播。"""
    sub = db.scalar(select(PushSubscription).where(PushSubscription.endpoint == body.endpoint))
    if sub is not None and sub.member_id != member.id:
        db.delete(sub)
        db.commit()
        return {"mine": False}
    return {"mine": sub is not None}


@router.put("/preview")
def set_preview(body: PushPreviewIn, member: Member = Depends(current_member), db: Session = Depends(get_db)):
    member.push_preview = body.preview
    db.commit()
    return {"ok": True}


@router.post("/test")
def test_push(member: Member = Depends(current_member), db: Session = Depends(get_db)):
    """傳一則測試推播到自己所有已開啟的裝置。"""
    if not config.PUSH_ENABLED:
        raise HTTPException(status_code=503, detail="推播尚未設定 / Push is not configured")
    subs = list(db.scalars(select(PushSubscription).where(PushSubscription.member_id == member.id)))
    if not subs:
        raise HTTPException(status_code=409, detail="這個帳號還沒有裝置開啟推播")
    import json
    payload = json.dumps({"title": config.APP_TITLE, "body": "測試通知：推播設定成功 🎉 Push works!", "url": "messages.html",
                          "tag": "push-test"}, ensure_ascii=False)
    sent = 0
    for sub in subs:
        try:
            pu._sender({"endpoint": sub.endpoint, "keys": {"p256dh": sub.p256dh, "auth": sub.auth}}, payload)
            sent += 1
        except Exception as exc:
            if getattr(getattr(exc, "response", None), "status_code", None) in (404, 410):
                db.delete(sub)
    db.commit()
    return {"sent": sent, "devices": len(subs)}
