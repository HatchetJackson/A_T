"""Pydantic 輸入驗證：前端驗證只是使用者體驗，後端這裡才是真正的防線（W08）。"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Mode = Literal["group", "self", "day_trip", "absent"]
Phase = Literal["planning", "open", "locked"]


def _clean(v: str) -> str:
    v = v.strip()
    if any(ord(c) < 32 for c in v):
        raise ValueError("不可包含控制字元")
    return v


class MemberLogin(BaseModel):
    member_id: int
    code: str = Field(min_length=4, max_length=12)


class AttendanceEntry(BaseModel):
    date_id: int
    mode: Mode
    plays: bool = True  # False = 只住宿、不去比賽（僅限一起訂／自己訂）


class AttendanceUpdate(BaseModel):
    entries: list[AttendanceEntry] = Field(max_length=60)


class SettingsUpdate(BaseModel):
    phase: Phase
    hotel_name: str = Field(default="", max_length=100)
    hotel_address: str = Field(default="", max_length=200)
    hotel_phone: str = Field(default="", max_length=30)

    _c = field_validator("hotel_name", "hotel_address", "hotel_phone")(_clean)

    @field_validator("hotel_phone")
    @classmethod
    def phone_chars(cls, v: str) -> str:
        if v and not all(c.isdigit() or c in "+-() #" for c in v):
            raise ValueError("電話只能包含數字與 + - ( ) # 空白")
        return v


class DateRangeCreate(BaseModel):
    start: date
    end: date

    @model_validator(mode="after")
    def check_range(self):
        if self.end < self.start:
            raise ValueError("結束日期不可早於開始日期")
        if (self.end - self.start).days > 13:
            raise ValueError("一次最多新增 14 天")
        return self


class MemberCreate(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    _c = field_validator("name")(_clean)

    @field_validator("name")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v:
            raise ValueError("名字不可空白")
        return v


class MemberBulkCreate(BaseModel):
    names: list[str] = Field(min_length=1, max_length=100)


class RoomTypeCreate(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    capacity: int = Field(ge=1, le=12)
    price: int = Field(default=0, ge=0, le=100000)
    _c = field_validator("name")(_clean)


class RoomTypePrice(BaseModel):
    price: int = Field(ge=0, le=100000)


class ViewerUpdate(BaseModel):
    is_viewer: bool


class PositionsUpdate(BaseModel):
    """管理員設定：社長／副社長（officer）與兩種負責人。"""
    officer: Literal["", "president", "vice_president"] = ""
    lodging_manager: bool = False
    transport_manager: bool = False


class ManagersUpdate(BaseModel):
    """社長、副社長指派負責人。"""
    lodging_manager: bool = False
    transport_manager: bool = False


class PaidUpdate(BaseModel):
    paid: bool


class AssignMember(BaseModel):
    member_id: int
    # 同時套用到此人其他「一起訂」的晚上中，同名（label 相同）的房間
    apply_all: bool = False


class ReserveRoom(BaseModel):
    reserved: bool
    apply_all: bool = False


class RoomsCreate(BaseModel):
    date_id: int
    room_type_id: int
    count: int = Field(ge=1, le=30)


class LeaveRoom(BaseModel):
    date_id: int


# ---- 交通 ----
Leg = Literal["origin_to_lodging", "to_venue", "lodging_to_venue", "to_lodging", "to_home", "lodging_to_origin"]
Kind = Literal["minibus", "car", "self", "drive"]


class TransportChoiceIn(BaseModel):
    date_id: int
    leg: Leg
    kind: Kind
    car_id: int | None = None


class ManagedChoice(BaseModel):
    member_id: int
    date_id: int
    leg: Leg
    kind: Kind | None = None  # None 代表清除這一段的選擇
    car_id: int | None = None


class TransportSettings(BaseModel):
    origin_name: str = Field(min_length=1, max_length=30)
    transport_locked: bool = False
    bus_enabled: bool = False
    bus_payer_id: int | None = None
    # 車資（每人每趟）：遠程＝出發地 ↔ 場地／住宿處；近程＝住宿處 ↔ 場地。不傳就維持原值
    fare_long: int | None = Field(default=None, ge=0, le=10000)
    fare_short: int | None = Field(default=None, ge=0, le=10000)
    _c = field_validator("origin_name")(_clean)


class MinibusUpdate(BaseModel):
    price: int = Field(ge=0, le=200000)
    capacity: int = Field(default=0, ge=0, le=100)  # 0 = 不限人數
    legs: list[Leg] = Field(default_factory=list, max_length=6)


class CarCreate(BaseModel):
    driver_id: int
    seats: int = Field(ge=1, le=12)
    fare: int = Field(default=0, ge=0, le=10000)


class CarLegIn(BaseModel):
    date_id: int
    leg: Leg


class CarUpdate(BaseModel):
    seats: int = Field(ge=1, le=12)
    fare: int = Field(default=0, ge=0, le=10000)  # 已停用：車資改為統一的遠程／近程價格
    legs: list[CarLegIn] = Field(default_factory=list, max_length=400)


class MyCarUpdate(BaseModel):
    """駕駛自己可以改的：可載人數與路段（沒有車資欄位）。"""
    seats: int = Field(ge=1, le=12)
    legs: list[CarLegIn] = Field(default_factory=list, max_length=400)


class BusPaidUpdate(BaseModel):
    paid: bool


class NoticeSectionIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    audience: Literal["all", "staff"] = "all"
    body: str = Field(default="", max_length=3000)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        return _clean(v)

    @field_validator("body")
    @classmethod
    def clean_body(cls, v: str) -> str:
        # 內文允許換行（每行一個項目），其他控制字元不允許
        if any(ord(c) < 32 and c not in "\n\r\t" for c in v):
            raise ValueError("不可包含控制字元")
        lines = [line.strip() for line in v.replace("\r\n", "\n").split("\n")]
        return "\n".join(line for line in lines if line)


class NoticesUpdate(BaseModel):
    sections: list[NoticeSectionIn] = Field(max_length=20)


class RoleUpdate(BaseModel):
    role: Literal["player", "coach", "leader", "helper", "companion"]


class MessageIn(BaseModel):
    recipient_id: int | None = None  # None = 所有人
    body: str = Field(min_length=1, max_length=1000)

    @field_validator("body")
    @classmethod
    def clean_message(cls, v: str) -> str:
        # 允許換行，其他控制字元不允許
        if any(ord(c) < 32 and c not in "\n\r\t" for c in v):
            raise ValueError("不可包含控制字元")
        v = v.replace("\r\n", "\n").strip()
        if not v:
            raise ValueError("訊息不可空白")
        return v


class ModeSwitch(BaseModel):
    mode: Literal["admin", "member"]


HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"


class MeetIn(BaseModel):
    """駕駛設定的集合時間（HH:MM，可留空）與地點。"""
    date_id: int
    leg: Leg
    time: str = Field(default="", max_length=5)
    place: str = Field(default="", max_length=80)

    @field_validator("time")
    @classmethod
    def valid_time(cls, v: str) -> str:
        import re
        v = v.strip()
        if v and not re.match(HHMM, v):
            raise ValueError("時間格式為 HH:MM")
        return v

    @field_validator("place")
    @classmethod
    def clean_place(cls, v: str) -> str:
        return _clean(v)


class MeetNotifyIn(BaseModel):
    date_id: int
    leg: Leg


class MatchIn(BaseModel):
    """某天一場比賽的資訊。"""
    opponent: str = Field(default="", max_length=60)
    jersey: str = Field(default="", max_length=40)
    kickoff: str = Field(default="", max_length=5)
    assemble: str = Field(default="", max_length=5)
    note: str = Field(default="", max_length=120)

    @field_validator("opponent", "jersey", "note")
    @classmethod
    def clean_text(cls, v: str) -> str:
        return _clean(v)

    @field_validator("kickoff", "assemble")
    @classmethod
    def valid_hhmm(cls, v: str) -> str:
        import re
        v = v.strip()
        if v and not re.match(HHMM, v):
            raise ValueError("時間格式為 HH:MM")
        return v


class MatchesUpdate(BaseModel):
    matches: list[MatchIn] = Field(default_factory=list, max_length=6)
