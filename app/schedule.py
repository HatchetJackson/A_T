"""賽程變動（18.1）：新增或刪除比賽日時，住宿、交通、費用、通知與變更紀錄的處理。

新增比賽日（方案 A）：
- 所有人都要重新確認出席；住宿若是「鎖定名單」自動改回「開放選房」，交通若是「安排完畢」自動取消；
  已分好的房間與已排好的車都保留，只是重新開放修改。發一則公告給所有人。

刪除比賽日：
- 先用 preview() 看影響（在資料庫交易裡真的刪一次，算完差異再整個復原，所以預覽和實際結果一致）。
- 選項：keep_lodging（旅館不退費：取消的那幾晚照原本分攤收，金額仍算進住宿費總額）；
  bus_fee（小巴取消費：由原本登記那天搭小巴的人平均分攤，付給小巴費代墊人）。
- 交通自動處理：清掉因此不再需要的車輛路段與小巴路段（通知駕駛）；
  多出新路段要選的人（例如提早回家）通知他重新選，交通若是「安排完畢」就自動取消；通知交通負責人。
- 所有受影響的出席、房間、交通都寫入變更紀錄。
"""
from datetime import date, datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from . import history as hs
from . import notify as nt
from . import services as sv
from . import transport as tp
from .db import (Assignment, Attendance, Car, CarLeg, CarMeet, CompetitionDate, LodgingCharge, LodgingKept, MatchInfo,
                 Member, MinibusDay, MinibusLeg, Room, RoomPlaceholder, TacticsBoard, TransportChoice, TransportExtra,
                 TransportExtraShare)

KIND_ZH = {"minibus": "小巴", "car": "搭車", "self": "自行前往", "drive": "自己開車"}


def _md(day: str | date) -> str:
    d = day if isinstance(day, date) else date.fromisoformat(day)
    return f"{d.month}/{d.day}"


def _names(db: Session) -> dict[int, str]:
    return dict(db.execute(select(Member.id, Member.name)).all())


def _broadcast(db: Session, body: str):
    nt.send(db, None, body, kind="broadcast", category="announce", audience="all")


# ---------------------------------------------------------------- 新增比賽日
def after_add(db: Session, start: date, end: date) -> dict:
    """新增日期之後呼叫（日期已加入、尚未 commit）。"""
    s = sv.settings(db)
    reopened_lodging = s.phase == "locked"
    reopened_transport = bool(s.transport_locked)
    if reopened_lodging:
        s.phase = "open"
    if reopened_transport:
        s.transport_locked = False
    span = _md(start) if start == end else f"{_md(start)}～{_md(end)}"
    extra = []
    if reopened_lodging:
        extra.append("住宿已重新開放選房")
    if reopened_transport:
        extra.append("交通已重新開放選擇")
    tail = "（" + "、".join(extra) + "）" if extra else ""
    _broadcast(db, f"【賽程變更】新增比賽日 {span}。請登入重新確認每一天的出席，並檢查住宿與交通{tail}。")
    for kind in ("lodging", "transport"):
        nt.to_managers(db, kind, f"【賽程變更】新增比賽日 {span}{tail}；已分好的房間與已排好的車都保留，請確認新日期的安排。")
    return {"reopened_lodging": reopened_lodging, "reopened_transport": reopened_transport}


# ---------------------------------------------------------------- 刪除比賽日
def removed_nights(db: Session, date_id: int) -> list[CompetitionDate]:
    """刪掉這天之後，不再需要住宿的晚上（這天本身、以及前一天晚上）。"""
    ds = sv.dates(db)
    before = sv.lodging_ids(ds)
    after = sv.lodging_ids([d for d in ds if d.id != date_id])
    return [d for d in ds if d.id in before and d.id not in after]


def _snapshot(db: Session) -> dict:
    rows = sv.payment_rows(db)
    req = tp.required_legs(db)
    choices = tp.valid_choices(db)
    chosen = {(c.member_id, c.date_id, c.leg) for c in choices}
    need = {(m, d, leg) for m, per in req.items() for d, legs in per.items() for leg in legs}
    return {
        "dues": {r["member_id"]: r for r in rows},
        "hotel": sv.hotel_total(db),
        "undecided": need - chosen,
        "needed_legs": {(d, leg) for (_, d, leg) in need},
        "car_legs": {(c.car_id, c.date_id, c.leg) for c in db.scalars(select(CarLeg))},
        "bus_legs": {(b.date_id, b.leg) for b in db.scalars(select(MinibusLeg))},
        "choices": {(c.member_id, c.date_id, c.leg, c.kind, c.car_id) for c in choices},
    }


def _bus_riders(db: Session, date_id: int) -> list[int]:
    return sorted({c.member_id for c in tp.valid_choices(db) if c.kind == "minibus" and c.date_id == date_id})


def perform_delete(db: Session, date_id: int, keep_lodging: bool, bus_fee: int, actor: str,
                   notify: bool = True) -> dict:
    """真的刪除（呼叫端負責 commit 或 rollback）。回傳刪除前後的快照，供預覽與結果訊息使用。"""
    d = db.get(CompetitionDate, date_id)
    names = _names(db)
    s = sv.settings(db)
    labels = tp.leg_labels(s.origin_name)
    who = f"{actor}（刪除比賽日 {_md(d.day)}）"
    before = _snapshot(db)
    nights = removed_nights(db, date_id)
    night_ids = [n.id for n in nights]
    members = {m.id: m for m in db.scalars(select(Member))}

    # ---- 變更紀錄（刪除前先記，日期還在才查得到） ----
    room_before = {}
    for mid, did, label in db.execute(select(Assignment.member_id, Assignment.date_id, Room.label)
                                      .join(Room, Room.id == Assignment.room_id)
                                      .where(Assignment.date_id.in_(night_ids))).all():
        room_before[(mid, did)] = label
    att_before = {(a.member_id, a.date_id): (a.mode, a.plays) for a in db.scalars(select(Attendance))}
    lodging_before = sv.lodging_ids(sv.dates(db))
    for (mid, did), (mode, plays) in att_before.items():
        if did == date_id and mid in members:
            hs.log(db, members[mid], "attendance", did, hs.attendance_text(mode, plays, did in lodging_before),
                   "（比賽日已刪除）", who)
    for c in db.scalars(select(TransportChoice).where(TransportChoice.date_id == date_id)):
        if c.member_id in members:
            text = KIND_ZH.get(c.kind, c.kind) + (f"（{names.get(nt.driver_of(db, c.car_id), '?')} 的車）" if c.kind == "car" else "")
            hs.log(db, members[c.member_id], "transport", date_id, text, "（比賽日已刪除）", who,
                   item=labels.get(c.leg, {}).get("zh", c.leg))

    # ---- 保留住宿費 ----
    kept_total = 0
    if keep_lodging and night_ids:
        snap = sv.night_charges(db, night_ids)
        now = datetime.now(timezone.utc)
        for n in nights:
            info = snap[n.id]
            if not info["hotel"]:
                continue
            k = LodgingKept(day=n.day.isoformat(), hotel_amount=info["hotel"], created_at=now,
                            label=f"{_md(n.day)} 晚（因刪除比賽日 {_md(d.day)} 取消，旅館不退費）")
            db.add(k)
            db.flush()
            for mid, amount, room in info["charges"]:
                db.add(LodgingCharge(kept_id=k.id, member_id=mid, amount=amount, room=room[:60]))
            kept_total += info["hotel"]
    for (mid, did), label in room_before.items():
        if mid in members:
            hs.log(db, members[mid], "room", did, label,
                   "已取消（費用保留）" if keep_lodging else "已取消（不收費）", who)

    # ---- 小巴取消費 ----
    bus_info = None
    bus_day = db.get(MinibusDay, date_id)
    if bus_day is not None:
        riders = _bus_riders(db, date_id)
        bus_info = {"price": bus_day.price, "riders": [names.get(m, "?") for m in riders], "fee": 0}
        if bus_fee > 0:
            if not riders:
                raise ValueError("這天沒有人登記搭小巴，無法分攤取消費；請改用交通費頁的「其他費用」記錄")
            ex = TransportExtra(title=f"{_md(d.day)} 小巴取消費", day=d.day.isoformat(), amount=bus_fee,
                                paid_by_id=s.bus_payer_id, club=False, created_by=who[:60],
                                created_at=datetime.now(timezone.utc))
            db.add(ex)
            db.flush()
            share = sv.share_of(bus_fee, len(riders))
            for mid in riders:
                db.add(TransportExtraShare(extra_id=ex.id, member_id=mid, amount=share))
                if notify:
                    pay_to = names.get(s.bus_payer_id, "小巴費代墊人") if s.bus_payer_id else "交通負責人"
                    nt.send(db, mid, f"【交通費】{_md(d.day)} 的比賽取消，小巴取消費 {bus_fee} 元由原本登記搭乘的 "
                                     f"{len(riders)} 人分攤，你要付 {share} 元給 {pay_to}。", as_role="小巴乘客", category="transport")
            bus_info["fee"] = bus_fee

    # ---- 原本的刪除 ----
    db.execute(delete(Assignment).where(Assignment.date_id == date_id))
    db.execute(delete(RoomPlaceholder).where(RoomPlaceholder.date_id == date_id))
    db.execute(delete(Room).where(Room.date_id == date_id))
    db.execute(delete(TransportChoice).where(TransportChoice.date_id == date_id))
    db.execute(delete(CarLeg).where(CarLeg.date_id == date_id))
    db.execute(delete(CarMeet).where(CarMeet.date_id == date_id))
    db.execute(delete(MatchInfo).where(MatchInfo.date_id == date_id))
    db.execute(delete(TacticsBoard).where(TacticsBoard.date_id == date_id))
    db.execute(delete(MinibusLeg).where(MinibusLeg.date_id == date_id))
    db.execute(delete(MinibusDay).where(MinibusDay.date_id == date_id))
    db.execute(delete(Attendance).where(Attendance.date_id == date_id))
    db.execute(delete(CompetitionDate).where(CompetitionDate.id == date_id))
    db.flush()
    sv.normalize_after_date_change(db)
    db.flush()
    # 不再需要住宿的那一天：出席改變（一起訂 → 當日返回）也記下來
    lodging_after = sv.lodging_ids(sv.dates(db))
    for a in db.scalars(select(Attendance).where(Attendance.date_id.in_(night_ids))):
        old = att_before.get((a.member_id, a.date_id))
        if old and (old[0], old[1]) != (a.mode, a.plays) and a.member_id in members:
            hs.log(db, members[a.member_id], "attendance", a.date_id,
                   hs.attendance_text(old[0], old[1], True), hs.attendance_text(a.mode, a.plays, a.date_id in lodging_after), who)

    # ---- 交通自動處理 ----
    if notify:
        tp.prune(db)  # 失效的選擇：通知受影響的駕駛與乘客
    else:
        _prune_silently(db)
    db.flush()
    mid_snap = _snapshot(db)
    obsolete = before["needed_legs"] - mid_snap["needed_legs"]  # 因為刪除而不再有人需要的路段
    removed_car_legs = []
    for (cid, did, leg) in sorted(mid_snap["car_legs"]):
        if (did, leg) in obsolete:
            db.execute(delete(CarLeg).where(CarLeg.car_id == cid, CarLeg.date_id == did, CarLeg.leg == leg))
            db.execute(delete(CarMeet).where(CarMeet.car_id == cid, CarMeet.date_id == did, CarMeet.leg == leg))
            car = db.get(Car, cid)
            removed_car_legs.append((car.driver_id if car else None, did, leg))
    for (did, leg) in mid_snap["bus_legs"]:
        if (did, leg) in obsolete:
            db.execute(delete(MinibusLeg).where(MinibusLeg.date_id == did, MinibusLeg.leg == leg))
    db.flush()
    days = {x.id: x.day for x in sv.dates(db)}
    if notify:
        for driver, did, leg in removed_car_legs:
            if driver:
                nt.send(db, driver, f"【車輛路段變更】因為刪除比賽日 {_md(d.day)}，{_md(days[did])} "
                                    f"{labels[leg]['zh']} 已經沒有人需要，已從你的車移除。", as_role="駕駛", category="transport")
    after = _snapshot(db)
    new_undecided = sorted(after["undecided"] - before["undecided"], key=lambda x: (days.get(x[1]), x[2]))
    unlocked = False
    if new_undecided and s.transport_locked:
        s.transport_locked = False
        unlocked = True
    if notify:
        for mid in sorted({m for (m, _, _) in new_undecided}):
            legs = "、".join(f"{_md(days[did])} {labels[leg]['zh']}" for (m, did, leg) in new_undecided if m == mid)
            nt.send(db, mid, f"【交通】比賽日變更：你需要 {legs} 的交通，請到交通頁選擇交通方式。", category="transport")

    result = {
        "day": d.day.isoformat(),
        "nights": [n.day.isoformat() for n in nights],
        "hotel_before": before["hotel"], "hotel_after": after["hotel"], "kept_total": kept_total,
        "dues": [
            {"name": r["name"], "before": r["total"], "after": after["dues"].get(mid, {"total": 0})["total"],
             "paid": r["paid"], "paid_amount": r["paid_amount"]}
            for mid, r in before["dues"].items()
            if r["total"] != after["dues"].get(mid, {"total": 0})["total"] and not r["is_payer"]
        ],
        "transport_removed": len(before["choices"] - after["choices"]),
        "car_legs_removed": [{"driver": names.get(dv, "?"), "day": days[did].isoformat(), "leg": labels[leg]["zh"]}
                             for dv, did, leg in removed_car_legs],
        "new_undecided": [{"name": names.get(m, "?"), "day": days[did].isoformat(), "leg": labels[leg]["zh"]}
                          for (m, did, leg) in new_undecided],
        "transport_unlocked": unlocked,
        "bus": bus_info,
    }
    if notify:
        lodging_note = ""
        if night_ids:
            lodging_note = (f"住宿：{'、'.join(_md(n.day) for n in nights)} 晚取消"
                            + (f"，旅館不退費，保留 {kept_total} 元照原分攤收取" if kept_total else "，費用不再計算") + "。")
        _broadcast(db, f"【賽程變更】{_md(d.day)} 的比賽已取消。{lodging_note}請登入確認你的住宿與交通。")
        nt.to_managers(db, "lodging", f"【賽程變更】管理員刪除了比賽日 {_md(d.day)}。{lodging_note or '住宿不受影響。'}"
                                      f"已付款、金額有變動的有 {sum(1 for x in result['dues'] if x['paid'])} 人。")
        nt.to_managers(db, "transport", f"【賽程變更】管理員刪除了比賽日 {_md(d.day)}。交通：移除 {len(removed_car_legs)} 段車輛路段，"
                                        f"{len({m for (m, _, _) in new_undecided})} 人需要重新選擇交通"
                                        + ("，交通已自動取消「安排完畢」" if unlocked else "") + "。")
    return result


def _prune_silently(db: Session):
    """預覽用：刪掉失效的選擇但不發通知（預覽最後會整個復原）。"""
    keep = {c.id for c in tp.valid_choices(db)}
    stale = [c.id for c in db.scalars(select(TransportChoice)) if c.id not in keep]
    if stale:
        db.execute(delete(TransportChoice).where(TransportChoice.id.in_(stale)))


def preview(db: Session, date_id: int, keep_lodging: bool) -> dict:
    """在交易裡實際刪一次、算出差異，然後整個復原。不會發通知，也不會改到任何資料。"""
    nested = db.begin_nested()
    try:
        result = perform_delete(db, date_id, keep_lodging, 0, "預覽", notify=False)
    finally:
        nested.rollback()
    d = db.get(CompetitionDate, date_id)
    nights = removed_nights(db, date_id)
    rooms = list(db.scalars(select(Room).where(Room.date_id.in_([n.id for n in nights]))))
    result.update({
        "rooms": len(rooms),
        "assignments": db.query(Assignment).filter(Assignment.date_id.in_([n.id for n in nights])).count(),
        "placeholders": db.query(RoomPlaceholder).filter(RoomPlaceholder.date_id.in_([n.id for n in nights])).count(),
        "attending": db.query(Attendance).filter(Attendance.date_id == date_id, Attendance.mode != "absent").count(),
        "has_match_info": db.query(MatchInfo).filter(MatchInfo.date_id == date_id).count() > 0,
        "transport_locked": bool(sv.settings(db).transport_locked),
        "bus": ({"price": db.get(MinibusDay, date_id).price,
                 "riders": [_names(db).get(m, "?") for m in _bus_riders(db, date_id)]}
                if db.get(MinibusDay, date_id) else None),
        "day": d.day.isoformat(),
    })
    return result
