import os
from datetime import datetime, timezone
from sqlalchemy import create_engine, String, ForeignKey, UniqueConstraint, JSON
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///krikbuzz.db"), pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
now = lambda: datetime.now(timezone.utc)

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    name: Mapped[str] = mapped_column(String(60))
    password: Mapped[str] = mapped_column(String(100))
    role: Mapped[str] = mapped_column(String(5), default="fan")

class Match(Base):
    __tablename__ = "matches"
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    team_a: Mapped[str] = mapped_column(String(60))
    team_b: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(12), default="live")

class Ball(Base):
    __tablename__ = "balls"
    __table_args__ = (UniqueConstraint("match_id", "seq"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    match_id: Mapped[str] = mapped_column(ForeignKey("matches.id"), index=True)
    seq: Mapped[int]
    innings: Mapped[int]
    data: Mapped[dict] = mapped_column(JSON)
    created: Mapped[datetime] = mapped_column(default=now)
