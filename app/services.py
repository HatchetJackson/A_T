"""共用的資料查詢與商業規則，讓成員端與管理端用同一套邏輯。"""
from datetime import timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from .db import (lodging_member_filter, AppSettings, Assignment, Attendance, CompetitionDate, LodgingCharge,
                 LodgingKept, LodgingSponsor, Member, Room, RoomPlaceholder, RoomType)


def settings(db: Session) -> AppSettings:
    return db.get(AppSettings, 1)


def dates(db: Session) -> list[CompetitionDate]:
    return list(db.scalars(select(CompetitionDate).order_by(CompetitionDate.day)))


def lodging_ids(ds: list[CompetitionDate]) -> set[int]:
    """需要住宿的晚上：隔天也是比賽日，當晚才需要住宿。單日比賽與最後一天都不需要。"""
    days = {d.day for d in ds}
    return {d.id for d in ds if d.day + timedelta(days=1) in days}


def normalize_after_date_change(db: Session):
    """日期變動後，不再需要住宿的那幾天：刪掉房間與分房，「一起訂／自己訂」改為「會去」。"""
    ds = dates(db)
    non_lodging = [d.id for d in ds if d.id not in lodging_ids(ds)]
    if not non_lodging:
        return
    db.execute(delete(Assignment).where(Assignment.date_id.in_(non_lodging)))
    db.execute(delete(RoomPlaceholder).where(RoomPlaceholder.date_id.in_(non_lodging)))
    db.execute(delete(Room).where(Room.date_id.in_(non_lodging)))
    # 原本「只住宿、不去比賽」的人：那天既不住也不比，改為沒去
    db.execute(update(Attendance).where(Attendance.date_id.in_(non_lodging),
                                        Attendance.mode.in_(("group", "self")), Attendance.plays.is_(False))
               .values(mode="absent", plays=True))
    db.execute(update(Attendance).where(Attendance.date_id.in_(non_lodging),
                                        Attendance.mode.in_(("group", "self")))
               .values(mode="day_trip"))


def mode_of(db: Session, member_id: int, date_id: int) -> str:
    a = db.scalar(select(Attendance).where(Attendance.member_id == member_id,
                                           Attendance.date_id == date_id))
    return a.mode if a else "absent"


def rooms_with_occupants(db: Session, date_id: int) -> list[dict]:
    types = {t.id: t for t in db.scalars(select(RoomType))}
    # 顏色：房型依建立順序取色相；同房型的第幾間決定深淺（兩個頁面共用同一套規則）
    color_of = {tid: i for i, tid in enumerate(sorted(types))}
    shade_count: dict[int, int] = {}
    rooms = db.scalars(select(Room).where(Room.date_id == date_id).order_by(Room.room_type_id, Room.id))
    rows = db.execute(
        select(Assignment.id, Assignment.room_id, Member.id, Member.name)
        .join(Member, Member.id == Assignment.member_id)
        .where(Assignment.date_id == date_id)
        .order_by(Assignment.id)
    ).all()
    occ: dict[int, list] = {}
    for aid, rid, mid, name in rows:
        occ.setdefault(rid, []).append({"assignment_id": aid, "member_id": mid, "name": name})
    # 假人：占一個床位、一起分攤房價，但不是成員
    names = dict(db.execute(select(Member.id, Member.name)).all())
    for p in db.scalars(select(RoomPlaceholder).where(RoomPlaceholder.date_id == date_id).order_by(RoomPlaceholder.id)):
        occ.setdefault(p.room_id, []).append({"placeholder_id": p.id, "member_id": None, "name": p.label,
                                              "placeholder": True, "payer": names.get(p.payer_id),
                                              "payer_id": p.payer_id, "amount": p.amount})
    out = []
    for r in rooms:
        t = types[r.room_type_id]
        people = occ.get(r.id, [])
        shade = shade_count.get(t.id, 0)
        shade_count[t.id] = shade + 1
        out.append({"id": r.id, "label": r.label, "type": t.name, "capacity": t.capacity,
                    "type_id": t.id, "color": color_of[t.id], "shade": shade,
                    "reserved": r.reserved,
                    "price": t.price, "occupants": people,
                    "share_now": share_of(t.price, len(people)),
                    "share_full": share_of(t.price, t.capacity)})
    return out


def date_counts(db: Session, date_id: int, total_members: int) -> dict:
    rows = db.execute(select(Attendance.mode, func.count())
                      .where(Attendance.date_id == date_id)
                      .group_by(Attendance.mode)).all()
    c = {"group": 0, "self": 0, "day_trip": 0, "absent": 0}
    for mode, n in rows:
        c[mode] = n
    c["unfilled"] = total_members - sum(c.values())
    return c


def group_names(db: Session, date_id: int) -> list[str]:
    return list(db.scalars(
        select(Member.name).join(Attendance, Attendance.member_id == Member.id)
        .where(Attendance.date_id == date_id, Attendance.mode == "group")
        .order_by(Member.name)))


def remove_assignments_not_group(db: Session, member_id: int):
    """若某天不再是「一起訂」，自動把他從那天的房間移出。"""
    group_dates = select(Attendance.date_id).where(Attendance.member_id == member_id,
                                                   Attendance.mode == "group")
    db.execute(delete(Assignment).where(Assignment.member_id == member_id,
                                        Assignment.date_id.not_in(group_dates)))


def mode_lists(db: Session, date_id: int) -> dict:
    """每種出席方式的名單（含未填寫），讓大家互相確認。"""
    lists = {"group": [], "self": [], "day_trip": [], "absent": [], "unfilled": [], "not_playing": []}
    rows = {a.member_id: a for a in db.scalars(select(Attendance).where(Attendance.date_id == date_id))}
    for m in db.scalars(select(Member).where(lodging_member_filter()).order_by(Member.name)):
        a = rows.get(m.id)
        lists[a.mode if a else "unfilled"].append(m.name)
        if a and not a.plays:
            lists["not_playing"].append(m.name)  # 只住宿、不去比賽
    return lists


def share_of(price: int, people: int) -> int:
    """每人分攤金額：房價 ÷ 人數，四捨五入到整數元。"""
    if people <= 0:
        return 0
    return (price * 2 + people) // (people * 2)


def room_used(db: Session, room_id: int) -> int:
    """房間已用的床位：成員加假人。"""
    return (db.scalar(select(func.count()).select_from(Assignment).where(Assignment.room_id == room_id))
            + db.scalar(select(func.count()).select_from(RoomPlaceholder).where(RoomPlaceholder.room_id == room_id)))


def occupant_counts(db: Session) -> dict[int, int]:
    counts = dict(db.execute(select(Assignment.room_id, func.count()).group_by(Assignment.room_id)).all())
    for rid, n in db.execute(select(RoomPlaceholder.room_id, func.count()).group_by(RoomPlaceholder.room_id)).all():
        counts[rid] = counts.get(rid, 0) + n
    return counts


def member_costs(db: Session) -> dict[int, dict]:
    """每個人每晚的分攤金額與總額。分攤依「實際入住人數（含假人）」計算。
    假人如果有指定由誰付，那個床位的費用也算在那個人身上。"""
    days = {d.id: d.day.isoformat() for d in dates(db)}
    counts = occupant_counts(db)
    rows = db.execute(
        select(Assignment.member_id, Assignment.date_id, Room.id, Room.label, RoomType.price)
        .join(Room, Room.id == Assignment.room_id)
        .join(RoomType, RoomType.id == Room.room_type_id)
    ).all()
    out: dict[int, dict] = {}
    for mid, did, rid, label, price in rows:
        share = share_of(price, counts.get(rid, 1))
        entry = out.setdefault(mid, {"total": 0, "nights": []})
        entry["nights"].append({"day": days.get(did, ""), "room": label, "share": share})
        entry["total"] += share
    ph = db.execute(
        select(RoomPlaceholder.payer_id, RoomPlaceholder.date_id, RoomPlaceholder.label, RoomPlaceholder.amount,
               Room.id, Room.label, RoomType.price)
        .join(Room, Room.id == RoomPlaceholder.room_id)
        .join(RoomType, RoomType.id == Room.room_type_id)
        .where(RoomPlaceholder.payer_id.is_not(None))
    ).all()
    for pid, did, plabel, amount, rid, label, price in ph:
        # 17.7.1：假人有指定金額就用指定金額；和平均分攤的差額由代墊人吸收（代墊人實付 = 總額 − 已收）
        share = amount if amount is not None else share_of(price, counts.get(rid, 1))
        entry = out.setdefault(pid, {"total": 0, "nights": []})
        entry["nights"].append({"day": days.get(did, ""), "share": share, "fixed": amount is not None,
                                "room": f"{label}（{plabel}" + ("，指定金額" if amount is not None else "") + "）"})
        entry["total"] += share
    # 18.1：刪除比賽日時「保留住宿費」的那幾晚：房間已經不在了，照保留下來的金額收
    kept_days = dict(db.execute(select(LodgingKept.id, LodgingKept.day)).all())
    for c in db.scalars(select(LodgingCharge)):
        entry = out.setdefault(c.member_id, {"total": 0, "nights": []})
        entry["nights"].append({"day": kept_days.get(c.kept_id, ""), "share": c.amount, "kept": True,
                                "room": f"{c.room}（已取消・費用保留）" if c.room else "已取消・費用保留"})
        entry["total"] += c.amount
    for entry in out.values():
        entry["nights"].sort(key=lambda n: n["day"])
        entry["base"] = entry["total"]
        entry["covered"] = []  # 別人幫我付
        entry["covers"] = []   # 我幫別人付
    apply_sponsors(db, out)
    return out


def apply_sponsors(db: Session, out: dict[int, dict]):
    """代付（17.7）：被代付者應付減少、代付人應付增加。
    只抵被代付者「自己的房費」（base），依建立順序扣，扣到 0 為止；金額比房費大時只算房費（capped）。"""
    sponsors = db.scalars(select(LodgingSponsor).order_by(LodgingSponsor.id)).all()
    if not sponsors:
        return
    names = dict(db.execute(select(Member.id, Member.name)).all())
    remaining = {mid: e["base"] for mid, e in out.items()}
    for sp in sponsors:
        if sp.sponsor_id not in names or sp.beneficiary_id not in names:
            continue
        left = remaining.get(sp.beneficiary_id, 0)
        want = left if sp.amount is None else sp.amount
        eff = max(0, min(want, left))
        remaining[sp.beneficiary_id] = left - eff
        info = {"id": sp.id, "amount": eff, "set": sp.amount, "note": sp.note,
                "capped": sp.amount is not None and eff < sp.amount}
        ben = out.setdefault(sp.beneficiary_id, {"total": 0, "nights": [], "base": 0, "covered": [], "covers": []})
        ben["covered"].append({**info, "name": names[sp.sponsor_id]})
        ben["total"] -= eff
        spo = out.setdefault(sp.sponsor_id, {"total": 0, "nights": [], "base": 0, "covered": [], "covers": []})
        spo["covers"].append({**info, "name": names[sp.beneficiary_id]})
        spo["total"] += eff


def sponsor_list(db: Session, costs: dict[int, dict] | None = None) -> list[dict]:
    """代付設定清單（付款管理頁用）：設定的金額與目前實際抵掉的金額。"""
    costs = costs if costs is not None else member_costs(db)
    names = dict(db.execute(select(Member.id, Member.name)).all())
    out = []
    for sp in db.scalars(select(LodgingSponsor).order_by(LodgingSponsor.id)):
        eff = next((c for c in costs.get(sp.beneficiary_id, {}).get("covered", []) if c["id"] == sp.id), None)
        out.append({"id": sp.id, "sponsor_id": sp.sponsor_id, "sponsor": names.get(sp.sponsor_id, "?"),
                    "beneficiary_id": sp.beneficiary_id, "beneficiary": names.get(sp.beneficiary_id, "?"),
                    "amount": sp.amount, "note": sp.note, "effective": eff["amount"] if eff else 0,
                    "capped": bool(eff and eff["capped"])})
    return out


def hotel_total(db: Session) -> int:
    """住宿費總額：所有已訂房間的房價加總（空房也要付），加上「保留住宿費」那幾晚旅館仍要收的錢（18.1）。"""
    rooms = int(db.scalar(select(func.coalesce(func.sum(RoomType.price), 0))
                          .select_from(Room).join(RoomType, RoomType.id == Room.room_type_id)) or 0)
    kept = int(db.scalar(select(func.coalesce(func.sum(LodgingKept.hotel_amount), 0))) or 0)
    return rooms + kept


def night_charges(db: Session, date_ids: list[int]) -> dict[int, dict]:
    """某幾晚的費用快照（18.1，刪除比賽日「保留住宿費」用）：
    {date_id: {"hotel": 房間總價, "charges": [(member_id, 金額, 房間名)]}}，規則和 member_costs 相同。"""
    counts = occupant_counts(db)
    out: dict[int, dict] = {did: {"hotel": 0, "charges": []} for did in date_ids}
    for rid, did, label, price in db.execute(
            select(Room.id, Room.date_id, Room.label, RoomType.price)
            .join(RoomType, RoomType.id == Room.room_type_id).where(Room.date_id.in_(date_ids))).all():
        out[did]["hotel"] += price
        share = share_of(price, counts.get(rid, 1))
        for mid in db.scalars(select(Assignment.member_id).where(Assignment.room_id == rid)):
            out[did]["charges"].append((mid, share, label))
        for p in db.scalars(select(RoomPlaceholder).where(RoomPlaceholder.room_id == rid,
                                                          RoomPlaceholder.payer_id.is_not(None))):
            out[did]["charges"].append((p.payer_id, p.amount if p.amount is not None else share, f"{label}（{p.label}）"))
    return out


def payment_rows(db: Session) -> list[dict]:
    """每個人的應付住宿費。代墊人那一列不依房間計算，而是「住宿費總額 − 已從其他人收到的錢」。"""
    costs = member_costs(db)
    payer_id = settings(db).lodging_payer_id
    rows = []
    for m in db.scalars(select(Member).where(lodging_member_filter()).order_by(Member.name)):
        c = costs.get(m.id, {"total": 0, "nights": [], "base": 0, "covered": [], "covers": []})
        rows.append({"member_id": m.id, "name": m.name, "total": c["total"], "nights": c["nights"],
                     "base": c["base"], "covered": c["covered"], "covers": c["covers"],
                     "paid": m.paid, "paid_amount": m.paid_amount, "is_payer": m.id == payer_id,
                     "changed": m.paid and m.paid_amount != c["total"]})
    return rows


def payer_summary(db: Session, rows: list[dict] | None = None) -> dict | None:
    payer_id = settings(db).lodging_payer_id
    rows = rows if rows is not None else payment_rows(db)
    payer = next((r for r in rows if r["member_id"] == payer_id), None)
    if payer is None:
        return None
    others = [r for r in rows if r["member_id"] != payer_id]
    total = hotel_total(db)
    received = sum(r["paid_amount"] for r in others if r["paid"])
    return {"member_id": payer_id, "name": payer["name"], "hotel_total": total, "received": received,
            "outstanding": sum(r["total"] for r in others if not (r["paid"] and not r["changed"])),
            "own_share": payer["total"], "net": total - received}


def assigned_names(db: Session, date_id: int) -> list[str]:
    """當晚已經選好房間的人。"""
    return list(db.scalars(select(Member.name).join(Assignment, Assignment.member_id == Member.id)
                           .where(Assignment.date_id == date_id)))


def player_roster(db: Session, date_id: int) -> dict:
    """球員（不含教練、領隊）當天去不去比賽的名單。"""
    rows = {a.member_id: a for a in db.scalars(select(Attendance).where(Attendance.date_id == date_id))}
    out = {"going": [], "absent": [], "stay_only": [], "unfilled": []}
    for m in db.scalars(select(Member).where(Member.role == "player").order_by(Member.name)):
        a = rows.get(m.id)
        if a is None:
            out["unfilled"].append(m.name)
        elif a.mode == "absent":
            out["absent"].append(m.name)
        elif not a.plays:
            out["stay_only"].append(m.name)
        else:
            out["going"].append(m.name)
    return out


def clear_bus_payer_if_ineligible(db: Session, member: Member):
    """小巴代墊人必須有交通權限；職位被取消時自動清除。"""
    from .security import perms_of
    st = settings(db)
    if st.bus_payer_id == member.id and "transport" not in perms_of(member):
        st.bus_payer_id = None


def can_see_roster(member: Member) -> bool:
    """球員出席名單只給檢視者、教練、領隊（管理員另在管理頁看）。"""
    from .security import perms_of
    return bool(perms_of(member)) or member.role in ("coach", "leader")
