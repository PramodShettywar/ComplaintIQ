"""ComplaintIQ REST API."""
import io
import json
import logging
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select

from .. import store, vectors
from ..agents import assistant, graph
from ..analytics import resolution as resmodel
from ..config import ROOT, get_policy, get_settings
from ..db import AgentRun, AuditLog, Cluster, Complaint, ReviewItem, init_db, session, utcnow
from ..nlp.classifier import get_classifier
from ..nlp.embeddings import get_embedder
from ..nlp.pii import mask
from ..nlp.preprocess import extract
from ..nlp.sentiment import analyse
from ..priority import PRIORITIES, breach_probability, due_at, score, sla_state
from ..rag.index import get_index, load_documents
from ..reports import build as reports
from ..taxonomy import CATEGORIES, ISSUES, TAXONOMY, issue_category
from .schemas import AnalyzeIn, AskIn, ClusterIn, ComplaintIn, ReviewIn, StatusIn
from .security import Actor, audit, current_actor, guard, require

log = logging.getLogger("complaintiq")
OPS_SOURCES = ("synthetic_in", "live")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    try:  # warm the models so the first request is fast
        get_classifier(), get_embedder(), get_index(), vectors.get_store()
        if store.count():
            store.ops_frame()
    except RuntimeError as e:
        log.warning("%s", e)
    yield


app = FastAPI(title="ComplaintIQ API", version="1.0.0", description="Banking complaint intelligence. Recommendations only: people make every consequential decision.", lifespan=lifespan)
app.middleware("http")(guard)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()], allow_methods=["GET", "POST", "PATCH"], allow_headers=["X-API-Key", "Content-Type"])


@app.exception_handler(Exception)
async def _unhandled(_: Request, e: Exception):
    log.exception("unhandled error")
    return JSONResponse({"detail": "Something went wrong on the server. The error was logged."}, 500)


def clean(o):
    """Make pandas and numpy values JSON-safe."""
    if isinstance(o, dict):
        return {str(k): clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [clean(v) for v in o]
    if o is None or o is pd.NaT:
        return None
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return None if not np.isfinite(o) else round(float(o), 4)
    if isinstance(o, (datetime, pd.Timestamp)):
        return o.isoformat()
    return o


def ops(days: int | None, source: str = "ops", category: str | None = None) -> pd.DataFrame:
    d = store.ops_frame(source)
    if category:
        d = d[d.category == category]
    if days and len(d):
        end = d.submitted_at.max() if source == "cfpb_us" else pd.Timestamp(store.now())
        d = d[d.submitted_at > end - pd.Timedelta(days=days)]
    return d


Days = Query(default=None, ge=1, le=3650)

# ---------- meta ----------


@app.get("/api/health", tags=["meta"])
def health():
    try:
        n = store.count()
    except Exception:
        return JSONResponse({"status": "error", "database": "unavailable"}, 503)
    return {"status": "ok" if n else "empty", "complaints": n, "database": get_settings().database_url.split(":")[0].split("+")[0]}


@app.get("/api/meta", tags=["meta"])
def meta(a: Actor = Depends(current_actor)):
    s = get_settings()
    return clean({"role": a.role, "auth_enabled": s.auth_enabled, "as_of": store.now(), "clock": s.clock, "categories": CATEGORIES, "issues": {c: [i.name for i in v["issues"]] for c, v in TAXONOMY.items()},
                  "priorities": PRIORITIES, "sources": store.frame().source.value_counts().to_dict(), "llm_provider": s.llm_provider, "classifier": get_classifier().name, "policy": get_policy()})


@app.get("/api/models", tags=["meta"])
def models(_: Actor = Depends(current_actor)):
    """Measured evaluation results, exactly as written by the training scripts."""
    out = {}
    for n in ("classification_synthetic", "classification_cfpb", "sentiment", "clustering", "duplicates", "forecast", "anomalies", "topics", "resolution_time", "rag_eval"):
        p = get_settings().artifacts_dir / f"{n}.json"
        out[n] = json.loads(p.read_text()) if p.exists() else None
    return out

# ---------- dashboards ----------


@app.get("/api/overview", tags=["dashboard"])
def overview(days: int | None = Days, source: Literal["ops", "cfpb_us"] = "ops", _: Actor = Depends(current_actor)):
    d = ops(days, source)
    if d.empty:
        return {"empty": True}
    done, pend = d[~d.pending], d[d.pending]
    freq = "W" if (d.submitted_at.max() - d.submitted_at.min()).days > 60 else "D"
    ser = d.groupby([d.submitted_at.dt.to_period(freq).dt.start_time, "sentiment"]).size().unstack(fill_value=0)
    prev = None
    if days and source == "ops":
        end = pd.Timestamp(store.now()) - pd.Timedelta(days=days)
        a = store.ops_frame()
        w = a[(a.submitted_at <= end) & (a.submitted_at > end - pd.Timedelta(days=days))]
        if len(w):
            prev = {"total": len(w), "critical": int((w.priority == "Critical").sum()), "avg_resolution_hours": w.resolution_hours.mean()}
    has_sla = source == "ops"
    return clean({"as_of": store.now(), "source": source, "kpis": {
        "total": len(d), "pending": len(pend), "resolved": len(done), "critical": int((d.priority == "Critical").sum()) if has_sla else None, "critical_pending": int((pend.priority == "Critical").sum()) if has_sla else None,
        "avg_resolution_hours": done.resolution_hours.mean(), "sla_breach_rate": (done.sla_state == "breached").mean() if has_sla else None, "overdue": int((d.sla_state == "overdue").sum()) if has_sla else None,
        "escalation_rate": d.escalated.mean() if has_sla else None, "negative_share": (d.sentiment == "negative").mean()}, "previous": prev,
        "volume": {"interval": "week" if freq == "W" else "day", "points": [{"date": i.date().isoformat(), "negative": r.get("negative", 0), "neutral": r.get("neutral", 0), "positive": r.get("positive", 0)} for i, r in ser.iterrows()]},
        "by_category": [{"category": k, "count": v} for k, v in d.category.value_counts().items()],
        "by_priority": [{"priority": p, "count": int((d.priority == p).sum())} for p in PRIORITIES] if has_sla else [],
        "by_channel": [{"channel": k, "count": v} for k, v in d.channel.value_counts().items()], "top_issues": [{"issue": k, "count": v} for k, v in d.issue.value_counts().head(8).items()],
        "alerts": {"emerging": (store.get_result("emerging") or {}).get("items", [])[:3] if has_sla else [], "reviews_pending": _pending_reviews()}})


def _pending_reviews() -> int:
    with session() as s:
        return s.scalar(select(func.count()).select_from(ReviewItem).where(ReviewItem.status == "pending")) or 0


@app.get("/api/sla", tags=["dashboard"])
def sla(days: int | None = Days, _: Actor = Depends(current_actor)):
    d = ops(days)
    if d.empty:
        return {"empty": True}
    pend, done, now = d[d.pending].copy(), d[~d.pending], store.now()
    if len(pend):
        med = resmodel.predict(pend, backlog=len(pend))
        el, sl = pend.age_hours.to_numpy(), ((pend.due_at - pend.submitted_at).dt.total_seconds() / 3600).to_numpy()
        pend["risk"] = [breach_probability(m, resmodel.sigma(), e, t) for m, e, t in zip(med, el, sl)] if med is not None else np.where(el >= sl, 1.0, el / sl)
    else:
        pend["risk"] = []
    q = pend.sort_values(["sla_state", "risk"], ascending=[True, False])
    q = pd.concat([q[q.sla_state == "overdue"].sort_values("due_at"), q[q.sla_state != "overdue"].sort_values("risk", ascending=False)])
    mon = done.groupby(done.submitted_at.dt.to_period("M")).agg(avg_hours=("resolution_hours", "mean"), breach_rate=("sla_state", lambda s: (s == "breached").mean()))
    esc = d.groupby(d.submitted_at.dt.to_period("M")).escalated.mean()
    pol = get_policy()
    return clean({"as_of": now, "policy": {"source": pol["policy_source"], "targets_hours": pol["sla"]["resolution_hours"], "overrides": pol["sla"].get("category_overrides", {})},
                  "kpis": {"pending": len(pend), "overdue": int((pend.sla_state == "overdue").sum()), "at_risk": int((pend.sla_state == "at_risk").sum()), "high_breach_risk": int(((pend.risk >= .5) & (pend.sla_state != "overdue")).sum()),
                           "avg_resolution_hours": done.resolution_hours.mean(), "breach_rate": (done.sla_state == "breached").mean(), "escalation_rate": d.escalated.mean()},
                  "queue": q.head(60)[["id", "category", "issue", "priority", "status", "submitted_at", "due_at", "sla_state", "age_hours", "risk", "escalated"]].to_dict("records"),
                  "trend": [{"month": str(i), "avg_hours": r.avg_hours, "breach_rate": r.breach_rate, "escalation_rate": esc.get(i)} for i, r in mon.iterrows()],
                  "by_priority": [{"priority": p, "pending": int((pend.priority == p).sum()), "overdue": int(((pend.priority == p) & (pend.sla_state == "overdue")).sum()), "total": int((d.priority == p).sum()),
                                   "breach_rate": (done[done.priority == p].sla_state == "breached").mean()} for p in PRIORITIES],
                  "by_category": [{"category": c, "avg_hours": g.resolution_hours.mean(), "breach_rate": (g[~g.pending].sla_state == "breached").mean(), "escalation_rate": g.escalated.mean(), "escalated": int(g.escalated.sum())} for c, g in d.groupby("category")]})


@app.get("/api/root-causes", tags=["analytics"])
def root_causes(category: str | None = None, _: Actor = Depends(current_actor)):
    with session() as s:
        q = select(Cluster).order_by(Cluster.size.desc())
        cs = s.scalars(q.where(Cluster.category == category) if category else q).all()
    d = store.ops_frame()
    mon = d.groupby([d.submitted_at.dt.to_period("M"), "category"]).size().unstack(fill_value=0)
    em = (store.get_result("emerging") or {}).get("items", [])
    return clean({"clusters": [{"id": c.id, "category": c.category, "label": c.label, "size": c.size, "rca_status": c.rca_status, "confirmed_cause": c.confirmed_cause, "confirmed_by": c.confirmed_by, **c.detail} for c in cs],
                  "emerging": [e for e in em if not category or e["category"] == category], "breakdown": [{"category": c, "issues": [{"issue": k, "count": v} for k, v in g.issue.value_counts().items()], "count": len(g)} for c, g in sorted(d.groupby("category"), key=lambda x: -len(x[1]))],
                  "monthly": [{"month": str(i), **r.to_dict()} for i, r in mon.iterrows()], "note": "Clusters are detected patterns. A cause is confirmed only when an analyst records it."})


@app.patch("/api/clusters/{cid}", tags=["analytics"])
def update_cluster(cid: int, b: ClusterIn, a: Actor = Depends(require("supervisor"))):
    """A person confirms or rejects a root cause. The system never does this itself."""
    if b.rca_status == "confirmed" and not (b.cause or "").strip():
        raise HTTPException(422, "Enter the confirmed cause")
    with session() as s:
        c = s.get(Cluster, cid)
        if not c:
            raise HTTPException(404, "Cluster not found")
        c.rca_status, c.confirmed_cause, c.confirmed_by = b.rca_status, mask(b.cause)[0] if b.rca_status == "confirmed" else None, a.name if b.rca_status != "detected_pattern" else None
        s.commit()
    audit(a, "cluster.rca", str(cid), status=b.rca_status)
    return {"id": cid, "rca_status": b.rca_status}


@app.get("/api/analytics/{key}", tags=["analytics"])
def analytics(key: Literal["forecast", "anomalies", "topics", "dissatisfaction", "emerging", "resolution_model"], _: Actor = Depends(current_actor)):
    r = store.get_result(key)
    if r is None:
        raise HTTPException(404, "Not computed yet. Run: python -m complaintiq.bootstrap")
    return r

# ---------- complaints ----------


def _row(c: Complaint, now: datetime) -> dict:
    d = {k.name: getattr(c, k.name) for k in Complaint.__table__.columns}
    d["sla_state"] = sla_state(c.submitted_at, c.due_at, c.resolved_at, now)
    return d


@app.get("/api/complaints", tags=["complaints"])
def list_complaints(q: str | None = Query(default=None, max_length=200), category: str | None = None, issue: str | None = None, sentiment: Literal["negative", "neutral", "positive"] | None = None,
                    urgency: Literal["High", "Medium", "Low"] | None = None, priority: Literal["Critical", "High", "Medium", "Low"] | None = None, status: str | None = None, source: Literal["ops", "synthetic_in", "live", "cfpb_us"] = "ops",
                    repeat: bool | None = None, cluster_id: int | None = None, sort: Literal["newest", "oldest", "priority"] = "newest", page: int = Query(1, ge=1, le=100000), size: int = Query(25, ge=1, le=100), _: Actor = Depends(current_actor)):
    c, w = Complaint, []
    w.append(c.source.in_(OPS_SOURCES) if source == "ops" else c.source == source)
    for col, v in ((c.category, category), (c.issue, issue), (c.sentiment, sentiment), (c.urgency, urgency), (c.priority, priority), (c.is_repeat, repeat), (c.cluster_id, cluster_id)):
        if v is not None:
            w.append(col == v)
    if status:
        w.append(c.status != "Resolved" if status == "Pending" else c.status == status)
    if q and q.strip():
        for t in q.split()[:8]:
            e = "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            w.append(or_(c.text.ilike(e, escape="\\"), c.id.ilike(e, escape="\\"), c.customer_id.ilike(e, escape="\\")))
    order = {"newest": (c.submitted_at.desc(), c.id.desc()), "oldest": (c.submitted_at, c.id), "priority": (c.priority_score.desc(), c.id)}[sort]
    now = store.now()
    with session() as s:
        total = s.scalar(select(func.count()).select_from(c).where(*w))
        rows = s.scalars(select(c).where(*w).order_by(*order).offset((page - 1) * size).limit(size)).all()
    return clean({"total": total, "page": page, "size": size, "items": [_row(r, now) for r in rows]})


def _get(s, cid: str) -> Complaint:
    c = s.get(Complaint, cid)
    if not c:
        raise HTTPException(404, "Complaint not found")
    return c


@app.get("/api/complaints/{cid}", tags=["complaints"])
def complaint(cid: str, a: Actor = Depends(current_actor)):
    now = store.now()
    with session() as s:
        c = _get(s, cid)
        d = _row(c, now)
        hist = s.scalars(select(AuditLog).where(AuditLog.target == cid, AuditLog.action != "complaint.view").order_by(AuditLog.at.desc()).limit(20)).all()
        dup = s.scalars(select(Complaint.id).where(Complaint.duplicate_of == cid)).all()
        cl = s.get(Cluster, c.cluster_id) if c.cluster_id else None
    if c.source != "cfpb_us":
        f = extract(c.text) | {"amount": c.amount}
        d["priority_factors"] = score(c.category, c.issue, f, analyse(c.text), c.is_repeat, c.escalated)["factors"]
        d["facts"] = f
    d |= {"history": [{"at": h.at, "actor": h.actor, "action": h.action, "detail": h.detail} for h in hist], "repeated_by": dup, "cluster": {"id": cl.id, "label": cl.label, "rca_status": cl.rca_status} if cl else None}
    audit(a, "complaint.view", cid)
    return clean(d)


@app.post("/api/analyze", tags=["ai"])
def analyze(b: AnalyzeIn, a: Actor = Depends(require("analyst"))):
    """Run the agent workflow without saving the complaint."""
    r = graph.run(b.text, customer_id=b.customer_id)
    audit(a, "ai.analyze", r["run_id"], review=r["human_review"]["required"])
    return clean(r)


@app.post("/api/complaints/{cid}/analyze", tags=["ai"])
def analyze_existing(cid: str, a: Actor = Depends(require("analyst"))):
    with session() as s:
        c = _get(s, cid)
    if c.source == "cfpb_us":
        raise HTTPException(409, "The workflow covers the Indian taxonomy, so it does not run on US CFPB complaints")
    r = graph.run(c.text, cid, c.customer_id, c.submitted_at, c.escalated)
    audit(a, "ai.analyze", cid, run=r["run_id"])
    return clean(r)


@app.post("/api/complaints", status_code=201, tags=["complaints"])
def create(b: ComplaintIn, a: Actor = Depends(require("analyst"))):
    """Register a complaint: mask PII, run the workflow, store it, and queue it for review when needed."""
    cid = f"LIVE-{uuid.uuid4().hex[:10].upper()}"
    r = graph.run(b.text, cid, b.customer_id)
    k, p = r["classification"], r["priority"]
    prev = r["root_cause"]["previous_complaint"]
    row = store.enrich({"complaint_id": cid, "complaint_text": b.text, "category": k["category"], "issue": k["issue"], "submitted_at": store.now(), "source": "live", "customer_id": b.customer_id, "channel": b.channel, "status": "Open",
                        "label_source": "model", "category_confidence": k["category_confidence"], "is_repeat": p["is_repeat"]})
    row |= {"priority": p["priority"], "priority_score": p["score"], "due_at": datetime.fromisoformat(p["due_at"]), "duplicate_of": prev["id"] if prev else None, "cluster_id": (r["root_cause"]["cluster"] or {}).get("id")}
    with session() as s:
        s.add(Complaint(**row))
        if r["human_review"]["required"]:
            s.add(ReviewItem(complaint_id=cid, reasons=r["human_review"]["reasons"], suggestion={"category": k["category"], "issue": k["issue"], "confidence": k["category_confidence"], "priority": p["priority"]}))
        s.commit()
    store.invalidate()
    try:
        vectors.get_store().add(cid, get_embedder().encode([row["text"]])[0])
    except OSError:
        log.exception("vector index update failed")
    audit(a, "complaint.create", cid, review=r["human_review"]["required"])
    return clean({"id": cid, "analysis": r})


@app.post("/api/complaints/ingest", tags=["complaints"])
async def ingest_csv(file: UploadFile = File(...), a: Actor = Depends(require("supervisor"))):
    """Bulk upload. Columns: complaint_text, submitted_at; optional complaint_id, customer_id, channel, category, issue."""
    raw = await file.read()
    if len(raw) > 10 * 1024 * 1024:
        raise HTTPException(413, "File is larger than 10 MB")
    try:
        df = pd.read_csv(io.BytesIO(raw), dtype=str)
    except (ValueError, UnicodeDecodeError) as e:
        raise HTTPException(422, "The file is not a readable CSV") from e
    if not {"complaint_text", "submitted_at"} <= set(df.columns):
        raise HTTPException(422, "The CSV needs complaint_text and submitted_at columns")
    if len(df) > 5000:
        raise HTTPException(413, "Upload at most 5,000 rows at a time")
    from starlette.concurrency import run_in_threadpool
    res = await run_in_threadpool(_ingest_df, df)
    audit(a, "complaint.ingest", None, **res)
    return res


def _ingest_df(df: pd.DataFrame) -> dict:
    n = len(df)
    df = df[[c for c in ("complaint_id", "complaint_text", "submitted_at", "customer_id", "channel", "category", "issue") if c in df]].copy()
    df["submitted_at"] = pd.to_datetime(df["submitted_at"], errors="coerce", utc=True).dt.tz_localize(None)
    df.loc[df.submitted_at > store.now(), "submitted_at"] = pd.NaT
    if "complaint_id" not in df:
        df["complaint_id"] = None
    df["complaint_id"] = [f"LIVE-{i}" if isinstance(i, str) and i.strip() else f"LIVE-{uuid.uuid4().hex[:10].upper()}" for i in df["complaint_id"]]
    df.loc[~df.complaint_id.str.fullmatch(r"[\w-]{3,32}"), "complaint_id"] = None
    df = df[df.complaint_text.fillna("").str.len().between(5, get_settings().max_complaint_chars) & df.submitted_at.notna() & df.complaint_id.notna()]
    if df.empty:
        return {"received": n, "inserted": 0, "rejected_invalid": n, "rejected_duplicate_id": 0, "queued_for_review": 0}
    pred = get_classifier().predict([mask(t)[0] for t in df.complaint_text])
    given = df.issue.isin(list(ISSUES)) if "issue" in df else pd.Series(False, index=df.index)
    df["label_source"] = np.where(given, "dataset", "model")
    df["issue"] = [i if g else p["issue"] for i, g, p in zip(df.get("issue", pd.Series(None, index=df.index)), given, pred)]
    df["category"] = [issue_category(i) for i in df["issue"]]
    df["category_confidence"] = [None if g else p["category_confidence"] for g, p in zip(given, pred)]
    df["source"], df["status"] = "live", "Open"
    res = store.ingest(df)
    ids = set(store.frame().id)
    pr = store.frame().set_index("id").priority
    q = [ReviewItem(complaint_id=i, reasons=([f"Low classification confidence ({p['category_confidence']:.0%})"] if not g and p["needs_review"] else []) + (["Critical priority needs a supervisor decision"] if pr.get(i) == "Critical" else []),
                    suggestion={"category": p["category"], "issue": p["issue"], "confidence": p["category_confidence"], "priority": pr.get(i)}) for i, p, g in zip(df.complaint_id, pred, given) if i in ids and ((p["needs_review"] and not g) or pr.get(i) == "Critical")]
    with session() as s:
        s.add_all(q)
        s.commit()
    return res | {"received": n, "rejected_invalid": n - res["inserted"] - res["rejected_duplicate_id"], "queued_for_review": len(q)}


@app.patch("/api/complaints/{cid}/status", tags=["complaints"])
def set_status(cid: str, b: StatusIn, a: Actor = Depends(require("analyst"))):
    """Only a person can change a status, and a reason is always recorded."""
    with session() as s:
        c = _get(s, cid)
        if c.source == "cfpb_us":
            raise HTTPException(409, "Public CFPB records are read-only")
        if b.status == "Resolved":
            if c.priority == "Critical" and a.role not in ("supervisor", "admin"):
                raise HTTPException(403, "A supervisor must resolve Critical complaints")
            if s.scalar(select(func.count()).select_from(ReviewItem).where(ReviewItem.complaint_id == cid, ReviewItem.status == "pending")):
                raise HTTPException(409, "Finish the pending human review before resolving this complaint")
            c.resolved_at = max(store.now(), c.submitted_at)
            c.resolution_hours = (c.resolved_at - c.submitted_at).total_seconds() / 3600
        else:
            c.resolved_at = c.resolution_hours = None
        old, c.status = c.status, b.status
        c.escalated = c.escalated or b.status == "Escalated"
        s.commit()
    store.invalidate()
    audit(a, "complaint.status", cid, old=old, new=b.status, reason=mask(b.reason)[0])
    return {"id": cid, "status": b.status}

# ---------- human review ----------


@app.get("/api/reviews", tags=["review"])
def reviews(status: Literal["pending", "approved", "corrected"] = "pending", page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100), _: Actor = Depends(require("analyst"))):
    with session() as s:
        total = s.scalar(select(func.count()).select_from(ReviewItem).where(ReviewItem.status == status))
        rs = s.execute(select(ReviewItem, Complaint.text).join(Complaint, Complaint.id == ReviewItem.complaint_id).where(ReviewItem.status == status).order_by(ReviewItem.id.desc()).offset((page - 1) * size).limit(size)).all()
    return clean({"total": total, "items": [{"id": r.id, "complaint_id": r.complaint_id, "text": t, "reasons": r.reasons, "suggestion": r.suggestion, "status": r.status, "decision": r.decision, "reviewer": r.reviewer, "created_at": r.created_at} for r, t in rs]})


@app.post("/api/reviews/{rid}", tags=["review"])
def decide(rid: int, b: ReviewIn, a: Actor = Depends(require("analyst"))):
    if b.decision == "correct" and not (b.issue or b.priority):
        raise HTTPException(422, "Choose a corrected issue or priority")
    if b.issue and b.issue not in ISSUES:
        raise HTTPException(422, "Unknown issue")
    with session() as s:
        r = s.get(ReviewItem, rid)
        if not r:
            raise HTTPException(404, "Review item not found")
        if r.status != "pending":
            raise HTTPException(409, "This item was already reviewed")
        c = _get(s, r.complaint_id)
        if c.priority == "Critical" and a.role not in ("supervisor", "admin"):
            raise HTTPException(403, "A supervisor must review Critical complaints")
        if b.decision == "correct":
            if b.issue:
                c.issue, c.category = b.issue, issue_category(b.issue)
                p = score(c.category, c.issue, extract(c.text) | {"amount": c.amount}, analyse(c.text), c.is_repeat, c.escalated)
                c.priority, c.priority_score = p["priority"], p["score"]
            c.priority = b.priority or c.priority
            c.due_at = due_at(c.category, c.priority, c.submitted_at)
        c.label_source = "human"
        r.status, r.reviewer, r.decided_at = "corrected" if b.decision == "correct" else "approved", a.name, utcnow()
        r.decision = {"issue": c.issue, "category": c.category, "priority": c.priority, "note": mask(b.note)[0]}
        s.commit()
        out = {"id": rid, "status": r.status, "decision": r.decision}
    store.invalidate()
    audit(a, "review.decide", r.complaint_id, decision=b.decision, priority=out["decision"]["priority"], issue=out["decision"]["issue"])
    return out

# ---------- assistant, knowledge, reports, audit ----------


@app.post("/api/assistant", tags=["ai"])
def ask(b: AskIn, a: Actor = Depends(current_actor)):
    r = assistant.ask(mask(b.question)[0])
    audit(a, "assistant.ask", None, intent=r["intent"])
    return clean(r)


@app.get("/api/knowledge/documents", tags=["knowledge"])
def documents(_: Actor = Depends(current_actor)):
    return clean([{k: (str(v) if k.startswith("effective") and v else v) for k, v in m.items()} for m, _ in load_documents()])


@app.get("/api/knowledge/search", tags=["knowledge"])
def knowledge(q: str = Query(min_length=2, max_length=300), category: str | None = None, k: int = Query(5, ge=1, le=20), _: Actor = Depends(current_actor)):
    return clean(get_index().search(q, k, category, store.now().date()))


@app.get("/api/reports/{kind}.{fmt}", tags=["reports"])
def report(kind: Literal["complaints", "root-cause", "escalations"], fmt: Literal["csv", "pdf"], days: int | None = Days, a: Actor = Depends(require("analyst"))):
    body = reports.to_csv(kind, days) if fmt == "csv" else reports.to_pdf(kind, days)
    audit(a, "report.download", f"{kind}.{fmt}", days=days)
    return Response(body, media_type="text/csv" if fmt == "csv" else "application/pdf", headers={"Content-Disposition": f'attachment; filename="complaintiq-{kind}.{fmt}"'})


@app.get("/api/runs/{run_id}", tags=["reports"])
def agent_run(run_id: str, _: Actor = Depends(require("analyst"))):
    with session() as s:
        r = s.get(AgentRun, run_id)
    if not r:
        raise HTTPException(404, "Run not found")
    return clean({"id": r.id, "complaint_id": r.complaint_id, "status": r.status, "trace": r.trace, "result": r.result, "created_at": r.created_at})


@app.get("/api/runs/{run_id}/report.pdf", tags=["reports"])
def run_pdf(run_id: str, a: Actor = Depends(require("analyst"))):
    with session() as s:
        r = s.get(AgentRun, run_id)
    if not r:
        raise HTTPException(404, "Run not found")
    audit(a, "report.download", run_id)
    return Response(reports.investigation_pdf(r.result["report"]), media_type="application/pdf", headers={"Content-Disposition": f'attachment; filename="investigation-{run_id[:8]}.pdf"'})


@app.get("/api/audit", tags=["audit"])
def audit_log(page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200), _: Actor = Depends(require("supervisor"))):
    with session() as s:
        total = s.scalar(select(func.count()).select_from(AuditLog))
        rows = s.scalars(select(AuditLog).order_by(AuditLog.id.desc()).offset((page - 1) * size).limit(size)).all()
    return clean({"total": total, "items": [{"id": r.id, "at": r.at, "actor": r.actor, "role": r.role, "action": r.action, "target": r.target, "detail": r.detail} for r in rows]})

# ---------- built frontend ----------


DIST = ROOT / "frontend" / "dist"
if (DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/favicon.svg", include_in_schema=False)
    def favicon():
        return FileResponse(DIST / "favicon.svg")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        return FileResponse(DIST / "index.html")


__all__ = ["app"]
