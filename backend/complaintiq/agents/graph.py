"""LangGraph workflow: seven agents with one responsibility each.

understand -> [classify, sentiment] in parallel -> root_cause -> priority -> (resolution | needs_information) -> report

Each agent runs with retries, has a safe fallback, and writes a trace entry. No agent can close a complaint, contact a customer
or move money: the graph only returns recommendations.
"""
import logging
import operator
import time
import uuid
from collections import Counter
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

from .. import store, vectors
from ..config import get_settings
from ..db import AgentRun, Cluster, session
from ..nlp import llm
from ..nlp.classifier import get_classifier
from ..nlp.embeddings import get_embedder
from ..nlp.pii import mask
from ..nlp.preprocess import extract, missing_information
from ..nlp.sentiment import analyse
from ..priority import due_at, escalation, score, sla_hours
from ..rag.recommend import recommend
from ..taxonomy import ISSUES, owning_queue

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


class State(TypedDict, total=False):
    run_id: str
    complaint_id: str | None
    customer_id: str | None
    raw_text: str
    submitted_at: datetime
    now: datetime
    escalated: bool
    text: str
    pii: dict
    facts: dict
    embedding: Any
    classification: dict
    sentiment: dict
    root_cause: dict
    priority: dict
    resolution: dict
    review_reasons: Annotated[list, operator.add]
    errors: Annotated[list, operator.add]
    trace: Annotated[list, operator.add]
    report: dict


def agent(name: str, fn: Callable[[State], dict], fallback: Callable[[State, Exception], dict]):
    """Wrap an agent with retries, fallback and tracing. fn returns (update, confidence, note)."""
    def run(state: State) -> dict:
        t0, err = time.perf_counter(), None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                upd, conf, note = fn(state)
                return upd | {"trace": [{"agent": name, "status": "ok", "attempts": attempt, "ms": round(1000 * (time.perf_counter() - t0), 1), "confidence": conf, "note": note}]}
            except Exception as e:  # noqa: BLE001 - agents must never crash the workflow
                err = e
                log.warning("agent %s attempt %d failed: %s", name, attempt, type(e).__name__)
                time.sleep(.05 * attempt)
        upd = fallback(state, err)
        upd["review_reasons"] = upd.get("review_reasons", []) + [f"{name} agent failed and used its fallback"]
        return upd | {"errors": [{"agent": name, "error": type(err).__name__}],
                      "trace": [{"agent": name, "status": "fallback", "attempts": MAX_ATTEMPTS, "ms": round(1000 * (time.perf_counter() - t0), 1), "confidence": 0.0, "note": type(err).__name__}]}
    return run


def understand(s: State):
    text, pii = mask(s["raw_text"].strip())
    f = extract(text)
    return {"text": text, "pii": pii, "facts": f, "embedding": get_embedder().encode([text])[0]}, 1.0, f"{sum(pii.values())} PII item(s) masked; products: {', '.join(f['products']) or 'none named'}"


def understand_fb(s: State, _):
    text, pii = mask(s["raw_text"])
    return {"text": text, "pii": pii, "embedding": None, "facts": {"products": [], "amount": None, "references": [], "days_mentioned": None, "unauthorised_indicator": False, "vulnerable_indicator": False}}


def classify(s: State):
    r, why = get_classifier().predict([s["text"]])[0], []
    r["model"] = get_classifier().name
    if r["needs_review"] and llm.enabled():  # second opinion only when the local model is unsure
        try:
            o = llm.classify(s["text"])
            r["llm_opinion"] = o
            if o["issue"] == r["issue"]:
                r["needs_review"] = False
        except llm.LLMUnavailable as e:
            r["llm_note"] = str(e)
    if r["needs_review"]:
        why = [f"Low classification confidence ({r['category_confidence']:.0%} category, {r['issue_confidence']:.0%} issue)"]
    r["explanation"] = get_classifier().explain(s["text"], r["issue"])
    return {"classification": r, "review_reasons": why}, r["category_confidence"], f"{r['category']} / {r['issue']}"


def classify_fb(s: State, _):
    return {"classification": {"category": "Customer Service", "category_confidence": 0.0, "issue": "Complaint not resolved or ignored", "issue_confidence": 0.0, "needs_review": True, "alternatives": [], "explanation": [], "model": "fallback"}}


def sentiment(s: State):
    r = analyse(s["text"])
    return {"sentiment": r}, round(min(1.0, .5 + abs(r["sentiment_score"]) / 2), 2), f"{r['sentiment']}, urgency {r['urgency']}"


def sentiment_fb(s: State, _):
    return {"sentiment": {"sentiment": "neutral", "sentiment_score": 0.0, "anger": 0.0, "frustration": 0.0, "worry": 0.0, "dissatisfaction": 0.0, "urgency": "Medium", "repeat_language": False, "escalation_language": False}}


def root_cause(s: State):
    v, cat = s["embedding"], s["classification"]["category"]
    hits = vectors.get_store().search(v, 25, s.get("complaint_id")) if v is not None else []
    df = store.frame().set_index("id")
    hits = [(i, sc) for i, sc in hits if i in df.index]
    near = [(i, sc) for i, sc in hits if sc >= .5]
    issues = Counter(df.at[i, "issue"] for i, _ in near)
    texts = store.texts([i for i, _ in near[:5]])
    previous = None
    if s.get("customer_id"):
        for i, sc in hits:
            if df.at[i, "customer_id"] == s["customer_id"] and sc >= .55:
                previous = {"id": i, "similarity": sc}
                break
    cl, nc = None, vectors.nearest_cluster(v, cat) if v is not None else None
    if nc:
        with session() as db:
            c = db.get(Cluster, nc[0])
            if c:
                cl = {"id": c.id, "label": c.label, "size": c.size, "similarity": round(nc[1], 3), "rca_status": c.rca_status, "confirmed_cause": c.confirmed_cause, "last_28_days": c.detail["last_28_days"]}
    em = [e for e in (store.get_result("emerging") or {}).get("items", []) if e["issue"] == s["classification"]["issue"]]
    r = {"similar_count": len(near), "similar": [{"id": i, "similarity": sc, "issue": df.at[i, "issue"], "status": df.at[i, "status"], "text": texts.get(i, "")[:220]} for i, sc in near[:5]],
         "issue_agreement": round(issues.most_common(1)[0][1] / len(near), 2) if near else None, "dominant_similar_issue": issues.most_common(1)[0][0] if near else None, "cluster": cl, "previous_complaint": previous,
         "emerging_trend": em[0] if em else None, "hypotheses": list(ISSUES[s["classification"]["issue"]][1].causes), "status": "detected_pattern",
         "note": "Patterns come from similar complaints. Causes are unconfirmed hypotheses until an analyst confirms them."}
    return {"root_cause": r}, r["issue_agreement"] or 0.0, f"{len(near)} similar complaints" + ("; emerging trend" if em else "")


def root_cause_fb(s: State, _):
    return {"root_cause": {"similar_count": 0, "similar": [], "issue_agreement": None, "dominant_similar_issue": None, "cluster": None, "previous_complaint": None, "emerging_trend": None, "hypotheses": [], "status": "unavailable", "note": "Similarity search was unavailable."}}


def priority(s: State):
    c, sub = s["classification"], s["submitted_at"]
    rep = bool(s["root_cause"]["previous_complaint"]) or s["sentiment"]["repeat_language"]
    pend = max(0.0, (s["now"] - sub).total_seconds() / 86400)
    r = score(c["category"], c["issue"], s["facts"], s["sentiment"], rep, s.get("escalated", False), pend)
    r |= {"sla_hours": sla_hours(c["category"], r["priority"]), "due_at": due_at(c["category"], r["priority"], sub).isoformat(), "escalation": escalation(r["priority"], c["category"], rep),
          "queue": owning_queue(c["category"]), "is_repeat": rep, "sla_note": "Internal target from config/policy.yaml, not a regulatory deadline"}
    why = [f"{r['priority']} priority needs a supervisor decision"] if r["priority"] == "Critical" else []
    if s["facts"]["unauthorised_indicator"] and c["category"] != "Unauthorised Transactions":
        why.append("Text suggests an unauthorised transaction but the category is different")
    return {"priority": r, "review_reasons": why}, min(1.0, .5 + c["category_confidence"] / 2), f"{r['priority']} ({r['score']} points)"


def priority_fb(s: State, _):
    h = sla_hours("", "High")
    return {"priority": {"priority": "High", "score": 0, "factors": [], "sla_hours": h, "due_at": due_at("", "High", s["submitted_at"]).isoformat(), "escalation": {"recommended": True, "reason": "Scoring failed, so the case is treated as High"},
                         "queue": owning_queue(s["classification"]["category"]), "is_repeat": False, "sla_note": "Fallback"}}


def route(s: State) -> str:
    """Very vague complaints go back for more information instead of receiving misleading guidance."""
    c = s["classification"]
    vague = len(s["text"].split()) < 4 or (c["category_confidence"] < .30 and not s["facts"]["products"])
    return "needs_information" if vague and s["priority"]["priority"] != "Critical" else "resolution"


def resolution(s: State):
    c = s["classification"]
    r = recommend(s["text"], c["category"], c["issue"], missing_information(s["text"], c["category"], s["facts"]), s["submitted_at"].date(), not c["needs_review"])
    conf = round(min(1.0, max([x["score"] for x in r["sources"]], default=0) * (.6 if c["needs_review"] else 1)), 2)
    return {"resolution": r}, conf, f"{len(r['sources'])} sources cited, {len(r['uncertainties'])} uncertainties"


def resolution_fb(s: State, _):
    return {"resolution": {"summary": "Guidance could not be retrieved. Send this case to a specialist.", "steps": [], "regulatory_guidance": [], "sources": [], "uncertainties": ["Knowledge base retrieval failed."], "mode": "fallback", "mode_note": None, "disclaimer": "Decision support only."}}


def needs_information(s: State):
    r = resolution_fb(s, None)["resolution"] | {"mode": "needs_information", "summary": "The complaint is too vague for a reliable recommendation. Ask the customer which product and transaction it concerns, with date, amount and reference.",
                                                "uncertainties": ["Product and issue are unclear from the text."]}
    return {"resolution": r, "review_reasons": ["Complaint text is too vague to classify safely"]}, 0.0, "Routed to information request"


def report(s: State):
    c, p, r, rc = s["classification"], s["priority"], s["resolution"], s["root_cause"]
    amt = s["facts"]["amount"]
    rep = {"title": f"Complaint investigation report{' ' + s['complaint_id'] if s.get('complaint_id') else ''}", "generated_for": "Internal use. Draft for human review.",
           "sections": [
               {"heading": "Summary", "text": f"The customer reports: {c['issue'].lower()} ({c['category']}). " + (f"Amount mentioned: Rs {amt:,.0f}. " if amt else "No amount was stated. ") + f"Tone is {s['sentiment']['sentiment']} with {s['sentiment']['urgency'].lower()} urgency."},
               {"heading": "Priority", "text": f"{p['priority']} ({p['score']} points). Main drivers: " + "; ".join(f["factor"] for f in p["factors"][:3]) + f". Internal target: {p['sla_hours']:g} hours. Owner: {p['queue']}."},
               {"heading": "Pattern evidence", "text": f"{rc['similar_count']} close matches among past complaints. " + (f"Nearest cluster: {rc['cluster']['label']} ({rc['cluster']['size']} complaints). " if rc["cluster"] else "") + ("This issue is currently above its normal volume. " if rc["emerging_trend"] else "") + "Root cause is not confirmed."},
               {"heading": "Hypotheses to check", "items": rc["hypotheses"]},
               {"heading": "Recommended next steps", "items": [f"{x['text']} [{x['citation']}]" for x in r["steps"]] or [r["summary"]]},
               {"heading": "Applicable guidance", "items": [f"{x['text']} [{x['citation']}]" for x in r["regulatory_guidance"]] or ["No regulatory passage matched."]},
               {"heading": "Uncertainty and missing information", "items": r["uncertainties"] or ["None flagged."]},
               {"heading": "Sources", "items": [f"[{x['n']}] {x['title']}, {x['section']} ({x['source_url']})" for x in r["sources"]]}]}
    return {"report": rep}, 1.0, "Structured report ready"


def report_fb(s: State, _):
    return {"report": {"title": "Complaint investigation report", "generated_for": "Draft", "sections": [{"heading": "Summary", "text": "Report generation failed. See the agent outputs."}]}}


@lru_cache
def build():
    g = StateGraph(State)
    for name, fn, fb in (("understand", understand, understand_fb), ("classify", classify, classify_fb), ("analyse_sentiment", sentiment, sentiment_fb), ("find_root_cause", root_cause, root_cause_fb),
                         ("prioritise", priority, priority_fb), ("recommend_resolution", resolution, resolution_fb), ("needs_information", needs_information, resolution_fb), ("write_report", report, report_fb)):
        g.add_node(name, agent(name, fn, fb))
    g.add_edge(START, "understand")
    g.add_edge("understand", "classify")
    g.add_edge("understand", "analyse_sentiment")
    g.add_edge(["classify", "analyse_sentiment"], "find_root_cause")
    g.add_edge("find_root_cause", "prioritise")
    g.add_conditional_edges("prioritise", route, {"resolution": "recommend_resolution", "needs_information": "needs_information"})
    g.add_edge("recommend_resolution", "write_report")
    g.add_edge("needs_information", "write_report")
    g.add_edge("write_report", END)
    return g.compile()


def run(text: str, complaint_id: str | None = None, customer_id: str | None = None, submitted_at: datetime | None = None, escalated: bool = False, persist: bool = True) -> dict:
    """Run the workflow on one complaint and return a JSON-safe result."""
    now = store.now()
    s = build().invoke({"run_id": str(uuid.uuid4()), "raw_text": text, "complaint_id": complaint_id, "customer_id": customer_id, "submitted_at": submitted_at or now, "now": now, "escalated": escalated,
                        "review_reasons": [], "errors": [], "trace": []})
    reasons = list(dict.fromkeys(s["review_reasons"]))
    out = {"run_id": s["run_id"], "complaint_id": complaint_id, "text": s["text"], "pii_masked": s["pii"], "facts": s["facts"], "classification": s["classification"], "sentiment": s["sentiment"], "root_cause": s["root_cause"],
           "priority": s["priority"], "resolution": s["resolution"], "report": s["report"], "human_review": {"required": bool(reasons), "reasons": reasons}, "errors": s["errors"], "trace": s["trace"],
           "llm_provider": get_settings().llm_provider}
    if persist:
        with session() as db:
            db.add(AgentRun(id=s["run_id"], complaint_id=complaint_id, status="fallback" if s["errors"] else "ok", trace=s["trace"],
                            result={k: out[k] for k in ("classification", "sentiment", "priority", "human_review", "report")}))
            db.commit()
    return out
