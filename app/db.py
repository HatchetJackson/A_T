"""資料庫連線與資料表定義。本機用 SQLite，正式環境用 Neon Postgres。"""
from datetime import date, datetime

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text,
                        UniqueConstraint, create_engine, inspect, select, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import DATABASE_URL

_kwargs = {"pool_pre_ping": True}  # Neon 閒置會暫停 compute，連線前先確認
if DATABASE_URL.startswith("sqlite"):
    _kwargs["connect_args"] = {"check_same_thread": False}
engine = create_engine(DATABASE_URL, **_kwargs)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


# 階段：planning 規劃中（只統計人數）→ open 開放選房 → locked 鎖定
PHASES = ("planning", "open", "locked")
# 出席方式：group 和大家一起訂、self 自己訂、day_trip 當日返回、absent 沒去
MODES = ("group", "self", "day_trip", "absent")


class AppSettings(Base):
    __tablename__ = "app_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phase: Mapped[str] = mapped_column(String(16), default="planning")
    hotel_name: Mapped[str] = mapped_column(String(100), default="")
    hotel_address: Mapped[str] = mapped_column(String(200), default="")
    hotel_phone: Mapped[str] = mapped_column(String(30), default="")
    hotel_map_url: Mapped[str] = mapped_column(String(300), default="")  # Google 地圖連結（導航用）
    lodging_payer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 住宿費代墊人
    # 交通：出發地名稱（第一天出發、最後一天返回的地方）、是否鎖定、小巴代墊人
    origin_name: Mapped[str] = mapped_column(String(30), default="學校")
    transport_locked: Mapped[bool] = mapped_column(Boolean, default=False)
    bus_payer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    messages_cleaned_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # 最後一次清理舊通知的日期
    bus_enabled: Mapped[bool] = mapped_column(Boolean, default=False)  # 這次有沒有訂小巴
    notices_seeded: Mapped[bool] = mapped_column(Boolean, default=False)  # 只放一次預設注意事項
    viewers_migrated: Mapped[bool] = mapped_column(Boolean, default=False)  # 舊「檢視者」已轉成負責人
    fare_long: Mapped[int] = mapped_column(Integer, default=0)   # 遠程每人每趟車資
    fare_short: Mapped[int] = mapped_column(Integer, default=0)  # 近程每人每趟車資
    # 18.0：管理員登入的版本號。管理員登出時 +1，之前發出去的所有管理員 session（含被複製的）一律失效
    admin_session_ver: Mapped[int] = mapped_column(Integer, default=0)
    demo_data: Mapped[bool] = mapped_column(Boolean, default=False)  # 17.4：這個資料庫是 seed_demo 產生的虛構資料


class CompetitionDate(Base):
    __tablename__ = "competition_dates"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[date] = mapped_column(Date, unique=True)


class Member(Base):
    __tablename__ = "members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)
    code_hash: Mapped[str] = mapped_column(String(128))
    code_salt: Mapped[str] = mapped_column(String(64))
    # 重設個人碼時 +1，讓舊的登入 session 全部失效
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    submitted: Mapped[bool] = mapped_column(Boolean, default=False)
    # 檢視者：負責訂旅館的幹部，可看所有人應付金額並標記付款
    is_viewer: Mapped[bool] = mapped_column(Boolean, default=False)
    paid: Mapped[bool] = mapped_column(Boolean, default=False)
    # 標記已付款當下的金額；之後金額若變動，畫面會提醒
    paid_amount: Mapped[int] = mapped_column(Integer, default=0)
    # 身分：player 球員、coach 教練、leader 領隊（後兩者權限同成員，但不計入球員人數）
    role: Mapped[str] = mapped_column(String(16), default="player")
    # 職位：社長 president／副社長 vice_president（由管理員指定）；空字串代表沒有
    officer: Mapped[str] = mapped_column(String(16), default="")
    # 負責人：由社長、副社長或管理員指派（可同時擔任）
    lodging_manager: Mapped[bool] = mapped_column(Boolean, default=False)
    transport_manager: Mapped[bool] = mapped_column(Boolean, default=False)
    # 小巴費付款狀態（與住宿費分開管理）
    bus_paid: Mapped[bool] = mapped_column(Boolean, default=False)
    # 手機號碼（電話簿）：誰看得到由 phonebook.py 依身分與搭車關係決定
    phone: Mapped[str] = mapped_column(String(20), default="")
    # 接送駕駛也要住宿時，由管理員、社長、副社長開放（只對 role == "helper" 有意義）
    helper_lodging: Mapped[bool] = mapped_column(Boolean, default=False)
    # 推播在鎖定畫面顯示內容（預設只顯示「你有一則新的○○通知」）
    push_preview: Mapped[bool] = mapped_column(Boolean, default=False)
    bus_paid_amount: Mapped[int] = mapped_column(Integer, default=0)


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("member_id", "date_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))
    mode: Mapped[str] = mapped_column(String(16))
    # 是否參加當天比賽。只有「一起訂／自己訂」可以是 False（只住宿、不去比賽）
    plays: Mapped[bool] = mapped_column(Boolean, default=True)


class RoomType(Base):
    __tablename__ = "room_types"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(30), unique=True)
    capacity: Mapped[int] = mapped_column(Integer)
    price: Mapped[int] = mapped_column(Integer, default=0)  # 每間每晚房價（新台幣）


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))
    room_type_id: Mapped[int] = mapped_column(ForeignKey("room_types.id"))
    label: Mapped[str] = mapped_column(String(50))
    # 保留：由管理員安排入住，其他成員不能自行選入，房內的人也不能自行離開
    reserved: Mapped[bool] = mapped_column(Boolean, default=False)


class Assignment(Base):
    __tablename__ = "assignments"
    # 同一人同一天只能在一間房：由資料庫層面保證
    __table_args__ = (UniqueConstraint("member_id", "date_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"))
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))


# ---- 交通 ----
# 每天最多四段：出發地→場地、住宿處→場地、場地→住宿處、場地→出發地
# 另有兩段給「當天不去比賽」但需要往返住宿處的人：
#   出發地→住宿處（當晚只住宿）、住宿處→出發地（前一晚有住、當天沒去比賽）
LEGS = ("origin_to_lodging", "to_venue", "lodging_to_venue", "to_lodging", "to_home", "lodging_to_origin")
# helper：接送駕駛（非社員），只能使用交通與注意事項，不出現在住宿名單與人數中
# companion：隨行人員（例如家屬），可使用住宿與交通，但不算球員
ROLES = ("player", "coach", "leader", "helper", "companion")


def lodging_member_filter():
    """會使用住宿功能的成員：不是接送駕駛，或是已開放住宿的接送駕駛。"""
    from sqlalchemy import or_
    return or_(Member.role != "helper", Member.helper_lodging.is_(True))


def uses_lodging(m) -> bool:
    return m.role != "helper" or bool(m.helper_lodging)
OFFICERS = ("president", "vice_president")
# 交通車資分兩種：遠程（出發地 ↔ 場地／住宿處）、近程（住宿處 ↔ 場地）
SHORT_LEGS = ("lodging_to_venue", "to_lodging")


class MinibusDay(Base):
    """某一天的小巴：一天一個價格，由當天所有搭乘者平均分攤。capacity 0 表示不限。"""
    __tablename__ = "minibus_days"
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"), primary_key=True)
    price: Mapped[int] = mapped_column(Integer, default=0)
    capacity: Mapped[int] = mapped_column(Integer, default=0)


class MinibusLeg(Base):
    """小巴在某天的哪幾段有開。"""
    __tablename__ = "minibus_legs"
    __table_args__ = (UniqueConstraint("date_id", "leg"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))
    leg: Mapped[str] = mapped_column(String(20))


class Car(Base):
    """成員自己開的車：可載乘客數、每位乘客每趟固定車資（付給駕駛）。"""
    __tablename__ = "cars"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    driver_id: Mapped[int] = mapped_column(ForeignKey("members.id"), unique=True)
    seats: Mapped[int] = mapped_column(Integer)
    fare: Mapped[int] = mapped_column(Integer, default=0)


class DriverApplication(Base):
    """成員申請當駕駛：交通負責人核准後才建立車輛。status：pending 審核中、rejected 未核准。"""
    __tablename__ = "driver_applications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(Integer, unique=True)
    seats: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(100), default="")
    status: Mapped[str] = mapped_column(String(10), default="pending")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class RoomPlaceholder(Base):
    """假人：占住房間某個床位，讓其他人分攤的金額不變（例如有人臨時不去但仍付了錢）。
    payer_id：這個床位的費用算在誰身上（可以空白，空白時由代墊人吸收）。"""
    __tablename__ = "room_placeholders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    room_id: Mapped[int] = mapped_column(Integer)
    date_id: Mapped[int] = mapped_column(Integer)
    label: Mapped[str] = mapped_column(String(30), default="假人")
    payer_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # 17.7.1：指定金額。空白＝依房價平均分攤的那一份；有值＝付款人為這個假人付這個金額
    # （例如取消的人交來的實際金額、或爭議的那一晚），和分攤的差額由住宿代墊人吸收（實付會跟著減少或增加）
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)


class LodgingSponsor(Base):
    """代付住宿費（17.7）：sponsor 幫 beneficiary 付住宿費。
    amount 為 None 代表「全額」（被代付者自己的房費全部由代付人負擔）；有金額時最多抵到被代付者的房費為止。
    代付只是「誰付」的轉移：被代付者應付減少、代付人應付增加，全部人加起來的總額不變。"""
    __tablename__ = "lodging_sponsors"
    __table_args__ = (UniqueConstraint("sponsor_id", "beneficiary_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    sponsor_id: Mapped[int] = mapped_column(Integer, index=True)
    beneficiary_id: Mapped[int] = mapped_column(Integer, index=True)
    amount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LodgingKept(Base):
    """保留的住宿費（18.1）：刪除比賽日時，取消的那幾晚旅館不退費，選擇「保留住宿費」。
    每一晚一筆：hotel_amount 是那晚被取消的房間總價（仍算進住宿費總額，代墊人照付），
    每個人原本的分攤存在 LodgingCharge，照原本金額收。"""
    __tablename__ = "lodging_kept"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    day: Mapped[str] = mapped_column(String(10))          # 那一晚的日期（YYYY-MM-DD）
    label: Mapped[str] = mapped_column(String(80))
    hotel_amount: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LodgingCharge(Base):
    """保留的住宿費中，每個人要付的金額（可由住宿負責人調整）。"""
    __tablename__ = "lodging_charges"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kept_id: Mapped[int] = mapped_column(Integer, index=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True)
    room: Mapped[str] = mapped_column(String(60), default="")
    amount: Mapped[int] = mapped_column(Integer, default=0)


class TransportExtra(Base):
    """交通其他費用（18.1）：停車費、過路費、小巴取消費等。
    club=True 由社費負擔（不向成員收）；否則由 shares 的成員分攤，付給 paid_by（先墊錢的人）。"""
    __tablename__ = "transport_extras"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(40))
    day: Mapped[str] = mapped_column(String(10), default="")
    amount: Mapped[int] = mapped_column(Integer, default=0)
    paid_by_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    club: Mapped[bool] = mapped_column(Boolean, default=False)
    club_settled: Mapped[bool] = mapped_column(Boolean, default=False)  # 社費已撥款給先墊錢的人
    created_by: Mapped[str] = mapped_column(String(60), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TransportExtraShare(Base):
    __tablename__ = "transport_extra_shares"
    __table_args__ = (UniqueConstraint("extra_id", "member_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    extra_id: Mapped[int] = mapped_column(Integer, index=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True)
    amount: Mapped[int] = mapped_column(Integer, default=0)
    paid: Mapped[bool] = mapped_column(Boolean, default=False)


class CarLeg(Base):
    """這台車在哪天的哪一段可以搭。"""
    __tablename__ = "car_legs"
    __table_args__ = (UniqueConstraint("car_id", "date_id", "leg"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    car_id: Mapped[int] = mapped_column(ForeignKey("cars.id"))
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))
    leg: Mapped[str] = mapped_column(String(20))


class CarMeet(Base):
    """駕駛設定的集合時間與地點（某天某一段）。"""
    __tablename__ = "car_meets"
    __table_args__ = (UniqueConstraint("car_id", "date_id", "leg"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    car_id: Mapped[int] = mapped_column(Integer)
    date_id: Mapped[int] = mapped_column(Integer)
    leg: Mapped[str] = mapped_column(String(20))
    time: Mapped[str] = mapped_column(String(5), default="")     # HH:MM
    place: Mapped[str] = mapped_column(String(80), default="")
    map_url: Mapped[str] = mapped_column(String(300), default="")  # 集合地點的 Google 地圖連結
    campus: Mapped[str] = mapped_column(String(3), default="")  # 17.7.2：從學校出發的路段，集合在校內 in／校外 out（空白＝未指定）


class MatchInfo(Base):
    """注意事項的比賽資訊：某天的對手、球衣顏色、比賽時間、球員到場集合時間。一天可以有多場。"""
    __tablename__ = "match_infos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    date_id: Mapped[int] = mapped_column(Integer)
    opponent: Mapped[str] = mapped_column(String(60), default="")
    jersey: Mapped[str] = mapped_column(String(40), default="")
    kickoff: Mapped[str] = mapped_column(String(5), default="")   # HH:MM
    assemble: Mapped[str] = mapped_column(String(5), default="")  # HH:MM
    note: Mapped[str] = mapped_column(String(120), default="")


class JerseyImage(Base):
    """球衣樣式圖片（17.3）：深色 dark、淺色 light 各一張。
    Render 免費方案的硬碟重新部署就會清空，所以圖片存在資料庫；上傳時已重新壓縮成 WebP（通常 < 150 KB）。"""
    __tablename__ = "jersey_images"
    kind: Mapped[str] = mapped_column(String(10), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TacticsBoard(Base):
    """戰術板（18.3）：每個比賽日一張。data 是 JSON：
    {"ours": [{"member_id", "x", "y", "pos"}], "opp": [{"n", "x", "y"}]}；x、y 是 0～1 的比例（上方是對方球門）。
    version 每次儲存加 1，兩個人同時編輯時，後存的人會被擋下來重新整理（不會默默蓋掉別人的版本）。"""
    __tablename__ = "tactics_boards"
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"), primary_key=True)
    data: Mapped[str] = mapped_column(Text, default="{}")
    version: Mapped[int] = mapped_column(Integer, default=0)
    updated_by: Mapped[str] = mapped_column(String(60), default="")
    updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class TransportChoice(Base):
    """某人某天某一段的交通方式：minibus 小巴、car 搭車、self 自行前往、drive 自己開車。"""
    __tablename__ = "transport_choices"
    __table_args__ = (UniqueConstraint("member_id", "date_id", "leg"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))
    leg: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(10))
    car_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ChangeLog(Base):
    """變更紀錄：誰在什麼時間、什麼階段，把哪一天的什麼從 A 改成 B。
    不設外鍵，成員或日期被刪除後紀錄仍然保留。"""
    __tablename__ = "change_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    member_id: Mapped[int] = mapped_column(Integer)
    member_name: Mapped[str] = mapped_column(String(30))
    kind: Mapped[str] = mapped_column(String(12))  # attendance / room / transport
    day: Mapped[str] = mapped_column(String(10), default="")
    item: Mapped[str] = mapped_column(String(60), default="")
    before: Mapped[str] = mapped_column(String(80), default="")
    after: Mapped[str] = mapped_column(String(80), default="")
    actor: Mapped[str] = mapped_column(String(60))
    phase: Mapped[str] = mapped_column(String(10), default="")


class Message(Base):
    """訊息：broadcast 給所有人、direct 給某個人、system 系統自動通知（例如有人取消搭車）。
    recipient_id 為空代表所有人。不設外鍵，成員刪除後訊息仍保留。"""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kind: Mapped[str] = mapped_column(String(10))
    sender: Mapped[str] = mapped_column(String(60))
    sender_member_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    recipient_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    body: Mapped[str] = mapped_column(String(1000))
    # 版本 15：發送人身分（系統、管理員、社長、駕駛…）、收件人是以什麼身分收到、分類、對象
    sender_role: Mapped[str] = mapped_column(String(20), default="")
    as_role: Mapped[str] = mapped_column(String(30), default="")
    category: Mapped[str] = mapped_column(String(16), default="")
    # recipient 為空時的對象：all 所有人、drivers 所有駕駛、admin 管理員、
    # lodging 住宿負責人與管理員、transport 交通負責人與管理員（後三種用於回覆）
    # 注意：已部署的資料庫這欄是 VARCHAR(10)，值不可超過 10 個字元
    audience: Mapped[str] = mapped_column(String(10), default="all")
    parent_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 回覆的是哪一則


class MessageReaction(Base):
    """快速回應：ok 收到、question 有問題。每人每則一個。"""
    __tablename__ = "message_reactions"
    __table_args__ = (UniqueConstraint("message_id", "member_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(Integer)
    member_id: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(10))


class PushSubscription(Base):
    """推播訂閱：一位成員可以有多台裝置。endpoint 是推播服務給這台裝置的網址（每台裝置唯一）。"""
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(Integer, index=True)
    endpoint: Mapped[str] = mapped_column(String(600), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


ADMIN_READER = 0  # 管理員的已讀紀錄用 member_id = 0（管理員不是成員）


class MessageRead(Base):
    """誰已經讀過哪則訊息。"""
    __tablename__ = "message_reads"
    __table_args__ = (UniqueConstraint("message_id", "member_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    message_id: Mapped[int] = mapped_column(Integer)
    member_id: Mapped[int] = mapped_column(Integer)


class NoticeSection(Base):
    """注意事項頁的一個區塊：標題、對象、每行一個項目。"""
    __tablename__ = "notice_sections"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    title: Mapped[str] = mapped_column(String(80))
    audience: Mapped[str] = mapped_column(String(10), default="all")  # all 所有人、staff 領隊與檢視者
    body: Mapped[str] = mapped_column(String(3000), default="")


DEFAULT_NOTICES = [
    ("所有人應攜帶的東西 What everyone should bring", "all", "\n".join([
        "學生證和健保卡 Student ID card and NHI card",
        "深色及淺色共兩套球衣、球襪 Two kits (dark and light) with socks",
        "護脛 Shin guards",
        "球鞋（釘鞋） Football boots",
        "隱形眼鏡（近視者不能戴眼鏡比賽） Contact lenses (glasses are not allowed in matches)",
        "換洗衣物（有住宿者需要） Change of clothes (if staying overnight)",
        "充電器 Phone charger",
    ])),
    ("領隊或幹部應攜帶的東西 What leaders and officers should bring", "staff", "\n".join([
        "在學證明表（檢錄要用，務必帶到賽場！！） Proof of enrollment form (required at check-in — must bring!)",
        "足球（應分配人攜帶） Footballs (assign people to carry them)",
        "背心（應分配人攜帶） Training bibs (assign people to carry them)",
        "隊長臂章 Captain's armband",
    ])),
]


# 既有資料表要補的欄位：create_all 只會建立新資料表，不會替舊資料表加欄位，
# 所以在這裡用 ALTER TABLE 補上，原有資料不受影響。
_ADDED_COLUMNS = {
    "members": {
        "is_viewer": "BOOLEAN NOT NULL DEFAULT FALSE",
        "paid": "BOOLEAN NOT NULL DEFAULT FALSE",
        "paid_amount": "INTEGER NOT NULL DEFAULT 0",
        "role": "VARCHAR(16) NOT NULL DEFAULT 'player'",
        "bus_paid": "BOOLEAN NOT NULL DEFAULT FALSE",
        "bus_paid_amount": "INTEGER NOT NULL DEFAULT 0",
        "phone": "VARCHAR(20) NOT NULL DEFAULT ''",
        "helper_lodging": "BOOLEAN NOT NULL DEFAULT FALSE",
        "push_preview": "BOOLEAN NOT NULL DEFAULT FALSE",
        "officer": "VARCHAR(16) NOT NULL DEFAULT ''",
        "lodging_manager": "BOOLEAN NOT NULL DEFAULT FALSE",
        "transport_manager": "BOOLEAN NOT NULL DEFAULT FALSE",
    },
    "app_settings": {
        "demo_data": "BOOLEAN NOT NULL DEFAULT FALSE",
        "admin_session_ver": "INTEGER NOT NULL DEFAULT 0",
        "origin_name": "VARCHAR(30) NOT NULL DEFAULT '學校'",
        "transport_locked": "BOOLEAN NOT NULL DEFAULT FALSE",
        "bus_payer_id": "INTEGER",
        "bus_enabled": "BOOLEAN NOT NULL DEFAULT FALSE",
        "notices_seeded": "BOOLEAN NOT NULL DEFAULT FALSE",
        "viewers_migrated": "BOOLEAN NOT NULL DEFAULT FALSE",
        "fare_long": "INTEGER NOT NULL DEFAULT 0",
        "fare_short": "INTEGER NOT NULL DEFAULT 0",
        "hotel_map_url": "VARCHAR(300) NOT NULL DEFAULT ''",
        "messages_cleaned_on": "DATE",
        "lodging_payer_id": "INTEGER",
    },
    "car_meets": {"map_url": "VARCHAR(300) NOT NULL DEFAULT ''", "campus": "VARCHAR(3) NOT NULL DEFAULT ''"},
    "messages": {
        "sender_role": "VARCHAR(20) NOT NULL DEFAULT ''",
        "as_role": "VARCHAR(30) NOT NULL DEFAULT ''",
        "category": "VARCHAR(16) NOT NULL DEFAULT ''",
        "audience": "VARCHAR(10) NOT NULL DEFAULT 'all'",
        "parent_id": "INTEGER",
    },
    "attendance": {"plays": "BOOLEAN NOT NULL DEFAULT TRUE"},
    "room_types": {"price": "INTEGER NOT NULL DEFAULT 0"},
    "rooms": {"reserved": "BOOLEAN NOT NULL DEFAULT FALSE"},
    "room_placeholders": {"amount": "INTEGER"},
}


def _upgrade_schema():
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table, cols in _ADDED_COLUMNS.items():
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, ddl in cols.items():
                if name not in existing:
                    # 表名與欄位名來自上方固定字典，不是使用者輸入，沒有 SQL injection 風險
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))


# 版本 15.1：常用查詢的索引（名稱與欄位是固定字串，不是使用者輸入）
_INDEXES = {
    "ix_messages_recipient": "messages (recipient_id)",
    "ix_messages_at": "messages (at)",
    "ix_messages_sender_member": "messages (sender_member_id)",
    "ix_message_reads_member": "message_reads (member_id)",
    "ix_messages_parent": "messages (parent_id)",
    "ix_message_reactions_message": "message_reactions (message_id)",
    "ix_transport_choices_member": "transport_choices (member_id)",
}


def _ensure_indexes():
    with engine.begin() as conn:
        for name, target in _INDEXES.items():
            conn.execute(text(f"CREATE INDEX IF NOT EXISTS {name} ON {target}"))


def init_db():
    Base.metadata.create_all(engine)
    _upgrade_schema()
    _ensure_indexes()
    with SessionLocal() as db:
        if db.get(AppSettings, 1) is None:
            db.add(AppSettings(id=1))
            db.commit()
        s = db.get(AppSettings, 1)
        if not s.notices_seeded:
            # 第一次啟動放入預設內容；之後就算全部刪除也不會再自動補回
            for i, (title, audience, body) in enumerate(DEFAULT_NOTICES):
                db.add(NoticeSection(position=i, title=title, audience=audience, body=body))
            s.notices_seeded = True
            db.commit()
        from . import notify as nt
        nt.daily_cleanup(db)
        if not s.viewers_migrated:
            # 「檢視者」身分取消：原本的檢視者改為同時擔任住宿負責人與交通負責人，權限不中斷
            for m in db.scalars(select(Member).where(Member.is_viewer.is_(True))):
                m.lodging_manager = True
                m.transport_manager = True
                m.is_viewer = False
            s.viewers_migrated = True
            db.commit()
        # 版本 14：駕駛需要、而自己的車有開放的路段，沒選過的預設「自己開車」（只補空白，不覆蓋別的選擇）
        from . import transport as tp
        for driver_id in list(db.scalars(select(Car.driver_id))):
            tp.ensure_driver_defaults(db, driver_id)
        db.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
