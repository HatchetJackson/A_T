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


# Google 地圖連結：只接受 https 開頭、Google 地圖網域的網址（避免 javascript: 之類的連結）
MAP_HOSTS = ("maps.google.com", "www.google.com", "google.com", "maps.app.goo.gl", "goo.gl", "g.co",
             "www.google.com.tw", "google.com.tw", "maps.google.com.tw")


def map_url(v: str) -> str:
    from urllib.parse import urlsplit
    v = (v or "").strip()
    if not v:
        return ""
    if len(v) > 300 or any(c.isspace() or ord(c) < 32 for c in v):
        raise ValueError("地圖連結格式不正確")
    u = urlsplit(v)
    host = (u.hostname or "").lower()
    if u.scheme != "https" or host not in MAP_HOSTS or u.username or u.password or u.port:
        raise ValueError("請貼上 Google 地圖的分享連結（https://maps.app.goo.gl/… 或 https://www.google.com/maps/…）")
    if host in ("www.google.com", "google.com", "www.google.com.tw", "google.com.tw") and not u.path.startswith("/maps"):
        raise ValueError("請貼上 Google 地圖的連結")
    if host in ("goo.gl", "g.co") and not u.path.startswith(("/maps", "/kgs")):
        raise ValueError("請貼上 Google 地圖的連結")
    return v


class SettingsUpdate(BaseModel):
    phase: Phase
    hotel_name: str = Field(default="", max_length=100)
    hotel_address: str = Field(default="", max_length=200)
    hotel_phone: str = Field(default="", max_length=30)
    hotel_map_url: str = Field(default="", max_length=300)
    lodging_payer_id: int | None = None

    _m = field_validator("hotel_map_url")(classmethod(lambda cls, v: map_url(v)))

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


class SponsorIn(BaseModel):
    """代付住宿費（17.7）：amount 空白代表全額。"""
    sponsor_id: int
    beneficiary_id: int
    amount: int | None = Field(default=None, ge=1, le=200000)
    note: str = Field(default="", max_length=40)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        return _clean(v)


class AssignMember(BaseModel):
    member_id: int
    # 同時套用到此人其他「一起訂」的晚上中，同名（label 相同）的房間
    apply_all: bool = False


class ReserveRoom(BaseModel):
    reserved: bool
    apply_all: bool = False


class MemberRename(BaseModel):
    """管理員修改成員名字（18.2.1）：只改名字，權限、出席、住宿、交通都跟著 id 走，不受影響。"""
    name: str = Field(min_length=1, max_length=30)
    _c = field_validator("name")(_clean)

    @field_validator("name")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v:
            raise ValueError("名字不可空白")
        return v


def _room_label(v: str) -> str:
    v = _clean(v)
    if not v:
        raise ValueError("房間名稱不可空白")
    return v


class RoomLabelUpdate(BaseModel):
    """修改房間名稱；apply_all：同時改其他晚上同名的房間。"""
    label: str = Field(min_length=1, max_length=50)
    apply_all: bool = True
    _c = field_validator("label")(_room_label)


class RoomLabelRename(BaseModel):
    old: str = Field(min_length=1, max_length=50)
    new: str = Field(min_length=1, max_length=50)
    _c = field_validator("new")(_room_label)


class RoomLabelsBatch(BaseModel):
    """一次修改多個房間名稱（每個名稱的所有晚上一起改），例如「雙人房 1」→「201」。"""
    renames: list[RoomLabelRename] = Field(min_length=1, max_length=200)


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


class ArrangeMove(BaseModel):
    member_id: int
    leg: Leg
    kind: Literal["minibus", "car", "self"] | None = None  # None：移回「未選擇」；看板不能替人選「自己開車」
    car_id: int | None = None


class ArrangeIn(BaseModel):
    """交通安排看板一次儲存（18.2）：同一天多筆拖曳變更。"""
    date_id: int
    moves: list[ArrangeMove] = Field(min_length=1, max_length=200)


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
    recipient_id: int | None = None  # None = 依 audience 群發
    audience: Literal["all", "drivers"] = "all"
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
    map_url: str = Field(default="", max_length=300)
    campus: Literal["", "in", "out"] = ""  # 17.7.2：從學校出發時集合在校內 in／校外 out

    _m = field_validator("map_url")(classmethod(lambda cls, v: map_url(v)))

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


class DriverApply(BaseModel):
    seats: int = Field(ge=1, le=12)
    note: str = Field(default="", max_length=100)

    @field_validator("note")
    @classmethod
    def clean_note(cls, v: str) -> str:
        return _clean(v)


class PlaceholderIn(BaseModel):
    room_id: int
    label: str = Field(default="假人", max_length=30)
    payer_id: int | None = None
    amount: int | None = Field(default=None, ge=1, le=200000)  # 17.7.1：指定金額（要先指定誰付）

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        v = _clean(v)
        return v or "假人"

    @model_validator(mode="after")
    def amount_needs_payer(self):
        if self.amount is not None and self.payer_id is None:
            raise ValueError("指定金額時要選擇由誰付")
        return self


class PlaceholderUpdate(BaseModel):
    """修改假人（17.7.1）：名稱、由誰付、指定金額。"""
    label: str = Field(default="假人", max_length=30)
    payer_id: int | None = None
    amount: int | None = Field(default=None, ge=1, le=200000)

    @field_validator("label")
    @classmethod
    def clean_label(cls, v: str) -> str:
        v = _clean(v)
        return v or "假人"

    @model_validator(mode="after")
    def amount_needs_payer(self):
        if self.amount is not None and self.payer_id is None:
            raise ValueError("指定金額時要選擇由誰付")
        return self


def phone_number(v: str) -> str:
    """台灣手機 09xxxxxxxx，或國際格式 +國碼號碼（給國際學生）；空白、連字號會先去掉。"""
    import re
    v = re.sub(r"[\s\-()]", "", v or "")
    if not v:
        return ""
    if re.fullmatch(r"09\d{8}", v) or re.fullmatch(r"\+[1-9]\d{7,14}", v):
        return v
    raise ValueError("手機號碼格式：09 開頭共 10 碼，或 +國碼 開頭（例如 +81901234567）")


class PhoneIn(BaseModel):
    phone: str = Field(default="", max_length=24)

    _p = field_validator("phone")(classmethod(lambda cls, v: phone_number(v)))


class HelperLodgingUpdate(BaseModel):
    enabled: bool


class ReplyIn(BaseModel):
    body: str = Field(min_length=1, max_length=1000)

    @field_validator("body")
    @classmethod
    def clean_reply(cls, v: str) -> str:
        return MessageIn.clean_message(v)


class ReactionIn(BaseModel):
    kind: Literal["ok", "question"] | None = None  # None = 取消


_B64URL = r"^[A-Za-z0-9_-]+=*$"


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=20, max_length=200, pattern=_B64URL)
    auth: str = Field(min_length=8, max_length=100, pattern=_B64URL)


class PushSubIn(BaseModel):
    """瀏覽器 PushSubscription.toJSON() 的內容。endpoint 必須是 https。"""
    endpoint: str = Field(min_length=20, max_length=600)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def https_only(cls, v: str) -> str:
        from urllib.parse import urlsplit
        u = urlsplit(v)
        if u.scheme != "https" or not u.hostname or u.username or u.password or any(c.isspace() for c in v):
            raise ValueError("推播網址格式不正確")
        return v


class PushEndpointIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=600)


class PushPreviewIn(BaseModel):
    preview: bool


class DateDeleteIn(BaseModel):
    """刪除比賽日（18.1）：keep_lodging＝取消的那幾晚旅館不退費，照原分攤收；bus_fee＝小巴取消費。"""
    keep_lodging: bool = False
    bus_fee: int = Field(default=0, ge=0, le=200000)


class TransportExtraIn(BaseModel):
    """交通其他費用（18.1）：club＝社費負擔；否則由 member_ids 平均分攤，付給 paid_by_id（先墊錢的人）。"""
    title: str = Field(min_length=1, max_length=40)
    amount: int = Field(ge=1, le=200000)
    day: date | None = None
    paid_by_id: int | None = None
    club: bool = False
    member_ids: list[int] = Field(default_factory=list, max_length=200)

    @field_validator("title")
    @classmethod
    def clean_title(cls, v: str) -> str:
        v = _clean(v)
        if not v:
            raise ValueError("請填寫費用名稱")
        return v

    @model_validator(mode="after")
    def who_pays(self):
        if self.club and self.member_ids:
            raise ValueError("社費負擔時不需要選分攤的人")
        if not self.club and not self.member_ids:
            raise ValueError("請選擇分攤的人，或改成社費負擔")
        if self.club and self.paid_by_id is None:
            raise ValueError("社費負擔時請選擇先墊錢的人（社費要撥給他）")
        if len(set(self.member_ids)) != len(self.member_ids):
            raise ValueError("分攤的人重複")
        return self


class PaidFlag(BaseModel):
    paid: bool


class AmountIn(BaseModel):
    amount: int = Field(ge=0, le=200000)
