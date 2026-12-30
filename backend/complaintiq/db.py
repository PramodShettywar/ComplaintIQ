"""SQLAlchemy models and session handling. Works on PostgreSQL and SQLite."""
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Complaint(Base):
    __tablename__ = "complaints"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source: Mapped[str] = mapped_column(String(20), index=True)          # synthetic_in | cfpb_us | live
    customer_id: Mapped[str | None] = mapped_column(String(32), index=True)
    text: Mapped[str] = mapped_column(Text)                              # always PII-masked
    pii_masked: Mapped[dict] = mapped_column(JSON, default=dict)
    category: Mapped[str] = mapped_column(String(64), index=True)
    issue: Mapped[str | None] = mapped_column(String(160), index=True)
    label_source: Mapped[str] = mapped_column(String(12), default="dataset")  # dataset | model | human
    category_confidence: Mapped[float | None] = mapped_column(Float)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    channel: Mapped[str | None] = mapped_column(String(32))
    city: Mapped[str | None] = mapped_column(String(48))
    status: Mapped[str] = mapped_column(String(24), index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)
    resolution_hours: Mapped[float | None] = mapped_column(Float)
    amount: Mapped[float | None] = mapped_column(Float)
    sentiment: Mapped[str] = mapped_column(String(10), index=True)
    sentiment_score: Mapped[float] = mapped_column(Float)
    anger: Mapped[float] = mapped_column(Float)
    frustration: Mapped[float] = mapped_column(Float)
    dissatisfaction: Mapped[float] = mapped_column(Float)
    urgency: Mapped[str] = mapped_column(String(8), index=True)
    priority: Mapped[str | None] = mapped_column(String(10), index=True)
    priority_score: Mapped[float | None] = mapped_column(Float)
    reported_priority: Mapped[str | None] = mapped_column(String(10))    # simulated historic triage label
    due_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False)
    is_repeat: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of: Mapped[str | None] = mapped_column(String(32))
    cluster_id: Mapped[int | None] = mapped_column(Integer, index=True)
    __table_args__ = (Index("ix_src_date", "source", "submitted_at"),)


class ReviewItem(Base):
    __tablename__ = "review_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    complaint_id: Mapped[str] = mapped_column(String(32), index=True)
    reasons: Mapped[list] = mapped_column(JSON)
    suggestion: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="pending", index=True)  # pending | approved | corrected
    decision: Mapped[dict | None] = mapped_column(JSON)
    reviewer: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime)


class Cluster(Base):
    __tablename__ = "clusters"
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(64), index=True)
    label: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(Integer)
    detail: Mapped[dict] = mapped_column(JSON)
    rca_status: Mapped[str] = mapped_column(String(20), default="detected_pattern")  # detected_pattern | confirmed | rejected
    confirmed_cause: Mapped[str | None] = mapped_column(Text)
    confirmed_by: Mapped[str | None] = mapped_column(String(64))


class AnalyticsResult(Base):
    __tablename__ = "analytics_results"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AgentRun(Base):
    __tablename__ = "agent_runs"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    complaint_id: Mapped[str | None] = mapped_column(String(32), index=True)
    status: Mapped[str] = mapped_column(String(20))
    trace: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str | None] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)


@lru_cache
def get_engine():
    url = get_settings().database_url
    if url.startswith("sqlite"):
        eng = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})

        @event.listens_for(eng, "connect")
        def _pragma(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
        return eng
    return create_engine(url, pool_pre_ping=True)


@lru_cache
def _factory():
    return sessionmaker(get_engine(), expire_on_commit=False)


def session() -> Session:
    return _factory()()


def init_db(drop: bool = False) -> None:
    if drop:
        Base.metadata.drop_all(get_engine())
    Base.metadata.create_all(get_engine())
