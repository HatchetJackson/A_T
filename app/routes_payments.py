"""住宿付款 API：住宿負責人與管理員可標記付款、設定代付；社長、副社長可以查看（唯讀）。"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import notify as nt
from . import services as sv
from .db import LodgingCharge, LodgingKept, LodgingSponsor, Member, get_db, uses_lodging
from .schemas import AmountIn, PaidUpdate, SponsorIn
from .security import current_lodging_fee_viewer, current_lodging_manager

router = APIRouter(prefix="/api/payments")


@router.get("")
def list_payments(who: dict = Depends(current_lodging_fee_viewer), db: Session = Depends(get_db)):
    rows = sv.payment_rows(db)
    others = [r for r in rows if not r["is_payer"]]
    can_edit = "lodging" in who["perms"]
    return {"can_edit": can_edit, "rows": rows,
            "sponsors": sv.sponsor_list(db),
            "kept": kept_list(db),
            # 設定代付時可選的人（會使用住宿功能的成員）
            "members": [{"id": r["member_id"], "name": r["name"]} for r in rows] if can_edit else [],
            "grand_total": sum(r["total"] for r in others),
            "paid_total": sum(r["paid_amount"] for r in others if r["paid"]),
            "hotel_total": sv.hotel_total(db), "payer": sv.payer_summary(db, rows)}


# ---- 代付住宿費（17.7）：例如社長幫接送駕駛付住宿費 ----
def _who_label(who: dict) -> tuple[str, str, int | None]:
    if who["admin"]:
        return "管理員", "管理員", None
    return who["member"].name, "住宿負責人", who["member"].id


def _notify_pair(db: Session, who: dict, sp: LodgingSponsor, sponsor: Member, ben: Member, removed: bool):
    sender, role, sid = _who_label(who)
    amount = "全額" if sp.amount is None else f"{sp.amount} 元"
    note = f"（{sp.note}）" if sp.note else ""
    if removed:
        to_ben = f"【住宿費】{sponsor.name} 幫你代付住宿費（{amount}）的設定已取消，你的應付金額已恢復。"
        to_spo = f"【住宿費】你幫 {ben.name} 代付住宿費（{amount}）的設定已取消。"
    else:
        to_ben = f"【住宿費】{sponsor.name} 幫你代付住宿費：{amount}{note}。到住宿頁可以看到更新後的應付金額。"
        to_spo = f"【住宿費】你幫 {ben.name} 代付住宿費：{amount}{note}，已加到你的應付金額。"
    nt.send(db, ben.id, to_ben, sender, "system", sid, sender_role=role, category="lodging")
    nt.send(db, sponsor.id, to_spo, sender, "system", sid, sender_role=role, category="lodging")


@router.post("/sponsors")
def add_sponsor(body: SponsorIn, who: dict = Depends(current_lodging_manager), db: Session = Depends(get_db)):
    if body.sponsor_id == body.beneficiary_id:
        raise HTTPException(status_code=422, detail="代付人和被代付的人不能是同一個人")
    sponsor, ben = db.get(Member, body.sponsor_id), db.get(Member, body.beneficiary_id)
    if sponsor is None or ben is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    if not uses_lodging(sponsor) or not uses_lodging(ben):
        raise HTTPException(status_code=422, detail="兩個人都必須是有使用住宿功能的成員")
    if db.scalar(select(LodgingSponsor).where(LodgingSponsor.sponsor_id == sponsor.id,
                                              LodgingSponsor.beneficiary_id == ben.id)):
        raise HTTPException(status_code=409, detail="已經有這組代付設定，要改金額請先刪除再新增")
    sp = LodgingSponsor(sponsor_id=sponsor.id, beneficiary_id=ben.id, amount=body.amount, note=body.note,
                        created_at=datetime.now(timezone.utc))
    db.add(sp)
    db.flush()
    _notify_pair(db, who, sp, sponsor, ben, removed=False)
    db.commit()
    return {"ok": True, "id": sp.id}


@router.delete("/sponsors/{sponsor_entry_id}")
def remove_sponsor(sponsor_entry_id: int, who: dict = Depends(current_lodging_manager), db: Session = Depends(get_db)):
    sp = db.get(LodgingSponsor, sponsor_entry_id)
    if sp is None:
        raise HTTPException(status_code=404, detail="找不到這筆代付設定")
    sponsor, ben = db.get(Member, sp.sponsor_id), db.get(Member, sp.beneficiary_id)
    if sponsor and ben:
        _notify_pair(db, who, sp, sponsor, ben, removed=True)
    db.delete(sp)
    db.commit()
    return {"ok": True}


# ---- 保留的住宿費（18.1）：刪除比賽日時旅館不退費的那幾晚 ----
def kept_list(db: Session) -> list[dict]:
    names = dict(db.execute(select(Member.id, Member.name)).all())
    out = []
    for k in db.scalars(select(LodgingKept).order_by(LodgingKept.day, LodgingKept.id)):
        charges = [{"id": c.id, "name": names.get(c.member_id, "?"), "room": c.room, "amount": c.amount}
                   for c in db.scalars(select(LodgingCharge).where(LodgingCharge.kept_id == k.id).order_by(LodgingCharge.id))]
        out.append({"id": k.id, "day": k.day, "label": k.label, "hotel_amount": k.hotel_amount, "charges": charges,
                    "charged_total": sum(c["amount"] for c in charges)})
    return out


@router.put("/kept/{kept_id}")
def update_kept_hotel(kept_id: int, body: AmountIn, who: dict = Depends(current_lodging_manager), db: Session = Depends(get_db)):
    """旅館實際收的金額（例如事後部分退費）：會影響住宿費總額與代墊人實付。"""
    k = db.get(LodgingKept, kept_id)
    if k is None:
        raise HTTPException(status_code=404, detail="找不到這筆保留的住宿費")
    k.hotel_amount = body.amount
    db.commit()
    return {"ok": True}


@router.put("/kept-charges/{charge_id}")
def update_kept_charge(charge_id: int, body: AmountIn, who: dict = Depends(current_lodging_manager), db: Session = Depends(get_db)):
    c = db.get(LodgingCharge, charge_id)
    if c is None:
        raise HTTPException(status_code=404, detail="找不到這筆金額")
    if c.amount != body.amount:
        k = db.get(LodgingKept, c.kept_id)
        sender, role, sid = _who_label(who)
        nt.send(db, c.member_id, f"【住宿費】{k.label if k else '保留的住宿費'}：你的金額由 {c.amount} 元改為 {body.amount} 元。",
                sender, "system", sid, sender_role=role, category="lodging")
        c.amount = body.amount
    db.commit()
    return {"ok": True}


@router.delete("/kept/{kept_id}")
def delete_kept(kept_id: int, who: dict = Depends(current_lodging_manager), db: Session = Depends(get_db)):
    """整筆取消（例如旅館最後全額退費）：大家不用再付這晚的錢，住宿費總額也扣掉。"""
    k = db.get(LodgingKept, kept_id)
    if k is None:
        raise HTTPException(status_code=404, detail="找不到這筆保留的住宿費")
    sender, role, sid = _who_label(who)
    for c in db.scalars(select(LodgingCharge).where(LodgingCharge.kept_id == k.id)):
        nt.send(db, c.member_id, f"【住宿費】{k.label}：這筆保留的住宿費已取消，不用再付。",
                sender, "system", sid, sender_role=role, category="lodging")
        db.delete(c)
    db.delete(k)
    db.commit()
    return {"ok": True}


# 放在最後：/{member_id} 不能搶先比對到 /sponsors
@router.post("/{member_id}", dependencies=[Depends(current_lodging_manager)])
def mark_paid(member_id: int, body: PaidUpdate, db: Session = Depends(get_db)):
    m = db.get(Member, member_id)
    if m is None:
        raise HTTPException(status_code=404, detail="找不到成員")
    if sv.settings(db).lodging_payer_id == member_id:
        raise HTTPException(status_code=422, detail="代墊人不用標記付款（他實付的是總額扣掉已收的錢）")
    total = sv.member_costs(db).get(member_id, {"total": 0})["total"]
    m.paid = body.paid
    m.paid_amount = total if body.paid else 0  # 記下付款當時的金額
    db.commit()
    return {"ok": True}
