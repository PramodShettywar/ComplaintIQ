"""Ingestion and an in-memory analytics frame shared by API, agents and reports."""
import logging
import threading
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import func, insert, select, update

from .config import get_settings
from .db import AnalyticsResult, Complaint, get_engine, session, utcnow
from .nlp.pii import mask
from .nlp.preprocess import extract
from .nlp.sentiment import analyse
from .priority import due_at, score, sla_state

log = logging.getLogger(__name__)
REQUIRED = {"complaint_id", "complaint_text", "category", "submitted_at", "source"}


def enrich(row: dict) -> dict:
    """Mask PII, then derive sentiment, priority and SLA fields for one raw complaint."""
    text, pii = mask(str(row["complaint_text"]).strip())
    senti, facts = analyse(text), extract(text)
    amount = row.get("amount")
    amount = float(amount) if amount is not None and not pd.isna(amount) else facts["amount"]
    out = dict(id=row["complaint_id"], source=row["source"], customer_id=row.get("customer_id"), text=text, pii_masked=pii, category=row["category"], issue=row.get("issue"),
               label_source=row.get("label_source", "dataset"), category_confidence=row.get("category_confidence"), submitted_at=pd.Timestamp(row["submitted_at"]).to_pydatetime(),
               channel=row.get("channel"), city=row.get("city"), status=row.get("status", "Open"), amount=amount,
               resolved_at=None if pd.isna(row.get("resolved_at")) else pd.Timestamp(row["resolved_at"]).to_pydatetime(),
               resolution_hours=None if row.get("resolution_hours") is None or pd.isna(row["resolution_hours"]) else float(row["resolution_hours"]),
               sentiment=senti["sentiment"], sentiment_score=senti["sentiment_score"], anger=senti["anger"], frustration=senti["frustration"],
               dissatisfaction=senti["dissatisfaction"], urgency=senti["urgency"], reported_priority=row.get("reported_priority"), escalated=bool(row.get("escalated", False)),
               is_repeat=bool(row.get("is_repeat", False)) or senti["repeat_language"], duplicate_of=None, cluster_id=None, priority=None, priority_score=None, due_at=None)
    if row["source"] != "cfpb_us":  # CFPB rows keep only their real fields: no invented priority or SLA
        pr = score(row["category"], row.get("issue"), facts | {"amount": amount}, senti, out["is_repeat"], out["escalated"])
        out |= {"priority": pr["priority"], "priority_score": pr["score"], "due_at": due_at(row["category"], pr["priority"], out["submitted_at"])}
    return out


def ingest(df: pd.DataFrame, batch: int = 5000) -> dict:
    """Validate, enrich and bulk insert. Bad rows are rejected with a count, never silently fixed."""
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError(f"missing columns: {sorted(missing)}")
    n = len(df)
    bad = df["complaint_text"].isna() | (df["complaint_text"].astype(str).str.strip().str.len() < 5) | df["submitted_at"].isna() | df["complaint_id"].isna()
    df = df[~bad]
    dup = df["complaint_id"].duplicated()
    df = df[~dup]
    with session() as s:
        existing = set()
        ids = df["complaint_id"].tolist()
        for i in range(0, len(ids), 900):
            existing |= set(s.scalars(select(Complaint.id).where(Complaint.id.in_(ids[i:i + 900]))))
        df = df[~df["complaint_id"].isin(existing)]
        rows = [enrich(r) for r in df.astype(object).where(df.notna(), None).to_dict("records")]
        for i in range(0, len(rows), batch):
            s.execute(insert(Complaint), rows[i:i + batch])
        s.commit()
    invalidate()
    return {"received": n, "inserted": len(rows), "rejected_invalid": int(bad.sum()), "rejected_duplicate_id": int(dup.sum()) + len(existing)}


_lock, _cache = threading.Lock(), {}


def invalidate() -> None:
    _cache.clear()


def frame() -> pd.DataFrame:
    """All complaints without text, cached until the next write."""
    with _lock:
        if "df" not in _cache:
            cols = [c for c in Complaint.__table__.columns if c.name not in {"text", "pii_masked"}]
            with get_engine().connect() as c:
                df = pd.read_sql(select(*cols), c)
            for k in ("submitted_at", "resolved_at", "due_at"):
                df[k] = pd.to_datetime(df[k])
            _cache["df"] = df
        return _cache["df"]


def now() -> datetime:
    """Operational 'now': wall clock, or the newest complaint in the dataset for a stable demo."""
    if get_settings().clock == "live":
        return utcnow()
    df = frame()
    d = df[df.source != "cfpb_us"]["submitted_at"]
    return d.max().to_pydatetime() if len(d) else utcnow()


def ops_frame(source: str = "ops") -> pd.DataFrame:
    """Operational complaints (synthetic + live) with SLA state; source='cfpb_us' gives the real public sample."""
    key = f"ops:{source}"
    df = frame()
    with _lock:
        if key in _cache:
            return _cache[key]
    d = df[df.source == "cfpb_us"].copy() if source == "cfpb_us" else df[df.source != "cfpb_us"].copy()
    t = pd.Timestamp(now())
    done, has = d["resolved_at"].notna(), d["due_at"].notna()
    used = (t - d["submitted_at"]) / (d["due_at"] - d["submitted_at"])
    from .config import get_policy
    frac = get_policy()["sla"]["at_risk_fraction"]
    d["sla_state"] = np.select([~has, done & (d.resolved_at <= d.due_at), done, t > d.due_at, used >= frac],
                               ["not_applicable", "met", "breached", "overdue", "at_risk"], "on_track")
    d["pending"] = ~d["status"].isin(["Resolved"])
    d["age_hours"] = (t - d["submitted_at"]).dt.total_seconds() / 3600
    with _lock:
        _cache[key] = d
    return d


def texts(ids: list[str]) -> dict[str, str]:
    out = {}
    with session() as s:
        for i in range(0, len(ids), 900):
            out |= dict(s.execute(select(Complaint.id, Complaint.text).where(Complaint.id.in_(ids[i:i + 900]))).all())
    return out


def set_columns(rows: list[dict]) -> None:
    """Bulk update by primary key."""
    with session() as s:
        for i in range(0, len(rows), 5000):
            s.execute(update(Complaint), rows[i:i + 5000])
        s.commit()
    invalidate()


def save_result(key: str, payload: dict) -> None:
    with session() as s:
        s.merge(AnalyticsResult(key=key, payload=payload, created_at=utcnow()))
        s.commit()


def get_result(key: str) -> dict | None:
    with session() as s:
        r = s.get(AnalyticsResult, key)
        return r.payload if r else None


def count() -> int:
    with session() as s:
        return s.scalar(select(func.count()).select_from(Complaint)) or 0


__all__ = ["enrich", "ingest", "frame", "ops_frame", "now", "texts", "set_columns", "save_result", "get_result", "count", "sla_state"]
