"""成員的身分標籤（顯示在通知與電話簿的名字後面）：社長、副社長、住宿負責人、交通負責人、
教練、領隊、隨行人員、接送駕駛、駕駛。球員不另外標示。"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Car, Member

OFFICER = {"president": "社長", "vice_president": "副社長"}
ROLE = {"coach": "教練", "leader": "領隊", "companion": "隨行人員", "helper": "接送駕駛"}


def tags_of(m: Member, is_driver: bool) -> list[str]:
    out = []
    if m.officer in OFFICER:
        out.append(OFFICER[m.officer])
    if m.lodging_manager:
        out.append("住宿負責人")
    if m.transport_manager:
        out.append("交通負責人")
    if m.role in ROLE:
        out.append(ROLE[m.role])
    if is_driver and m.role != "helper":
        out.append("駕駛")
    return out


def all_tags(db: Session) -> dict[int, list[str]]:
    drivers = set(db.scalars(select(Car.driver_id)))
    return {m.id: tags_of(m, m.id in drivers) for m in db.scalars(select(Member))}
