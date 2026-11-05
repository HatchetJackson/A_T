"""資料庫連線與資料表定義。本機用 SQLite，正式環境用 Neon Postgres。"""
from datetime import date

from sqlalchemy import (Boolean, Date, ForeignKey, Integer, String,
                        UniqueConstraint, create_engine, inspect, text)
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


class Attendance(Base):
    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("member_id", "date_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    member_id: Mapped[int] = mapped_column(ForeignKey("members.id"))
    date_id: Mapped[int] = mapped_column(ForeignKey("competition_dates.id"))
    mode: Mapped[str] = mapped_column(String(16))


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


# 既有資料表要補的欄位：create_all 只會建立新資料表，不會替舊資料表加欄位，
# 所以在這裡用 ALTER TABLE 補上，原有資料不受影響。
_ADDED_COLUMNS = {
    "members": {
        "is_viewer": "BOOLEAN NOT NULL DEFAULT FALSE",
        "paid": "BOOLEAN NOT NULL DEFAULT FALSE",
        "paid_amount": "INTEGER NOT NULL DEFAULT 0",
    },
    "room_types": {"price": "INTEGER NOT NULL DEFAULT 0"},
    "rooms": {"reserved": "BOOLEAN NOT NULL DEFAULT FALSE"},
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


def init_db():
    Base.metadata.create_all(engine)
    _upgrade_schema()
    with SessionLocal() as db:
        if db.get(AppSettings, 1) is None:
            db.add(AppSettings(id=1))
            db.commit()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
