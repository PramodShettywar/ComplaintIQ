"""AI Operations Assistant: turns a question into a query over live complaint data, or a cited knowledge-base answer.

Numbers always come from the database. An optional LLM may only rephrase them, and is rejected if it adds a number.
"""
import re
from datetime import timedelta

import pandas as pd

from .. import store
from ..nlp import llm
from ..priority import PRIORITIES
from ..rag.recommend import answer as kb_answer
from ..taxonomy import CATEGORIES, ISSUES

_CAT = {"UPI Payments": r"\bupi\b|gpay|phonepe", "Fund Transfers": r"neft|rtgs|imps|fund transfer", "Unauthorised Transactions": r"unauthori[sz]ed|fraud|phishing", "Credit Cards": r"credit cards?", "Debit Cards": r"debit cards?",
        "Loans": r"\bloans?\b|\bemi\b", "Account Opening & KYC": r"\bkyc\b|account opening", "Net & Mobile Banking": r"net ?banking|mobile (?:app|banking)|\botp\b", "ATM Services": r"\batm\b", "Charges & Fees": r"\bcharges\b|\bfees?\b",
        "Customer Service": r"customer service|staff", "Insurance & Disputes": r"insurance"}
SUGGESTIONS = ["Which issues are rising right now?", "How many complaints are overdue?", "Summarise UPI complaints in the last 30 days", "What are the top issues in loans?", "Were there any unusual spikes?",
               "What volume do you expect next month?", "Which category takes the longest to resolve?", "What does the RBI Ombudsman scheme cover?"]


def _filters(q: str, df: pd.DataFrame, end: pd.Timestamp) -> tuple[pd.DataFrame, list[str]]:
    d, desc = df, []
    cat = next((c for c, rx in _CAT.items() if re.search(rx, q)), None)
    if cat:
        d, _ = d[d.category == cat], desc.append(cat)
    pr = next((p for p in PRIORITIES if re.search(rf"\b{p.lower()}\b", q)), None)
    if pr:
        d, _ = d[d.priority == pr], desc.append(f"{pr} priority")
    st = re.search(r"\b(negative|positive|neutral)\b", q)
    if st:
        d, _ = d[d.sentiment == st.group(1)], desc.append(f"{st.group(1)} sentiment")
    m = re.search(r"(?:last|past)\s+(\d+)?\s*(day|week|month|quarter|year)s?", q)
    if m:
        n = int(m.group(1) or 1) * {"day": 1, "week": 7, "month": 30, "quarter": 91, "year": 365}[m.group(2)]
        d, _ = d[d.submitted_at > end - timedelta(days=n)], desc.append(f"last {n} days")
    elif "today" in q:
        d, _ = d[d.submitted_at >= end.normalize()], desc.append("today")
    elif "this month" in q:
        d, _ = d[d.submitted_at >= end.normalize().replace(day=1)], desc.append("this month")
    return d, desc


def _n(x) -> str:
    return f"{int(x):,}"


def _table(cols: list[str], rows: list[list]) -> dict:
    return {"columns": cols, "rows": rows}


def ask(question: str) -> dict:
    q, end = question.lower().strip(), pd.Timestamp(store.now())
    df = store.ops_frame()
    d, desc = _filters(q, df, end)
    scope = f" ({', '.join(desc)})" if desc else ""
    ref = re.search(r"\b((?:syn|cfpb|live)-[\w]+)\b", q)
    if ref:
        res = _complaint(ref.group(1).upper())
    elif re.search(r"\brbi\b|ombudsman|regulat|\brule|guideline|\bsop\b|procedure|policy|liabilit|entitle|compensation|how (?:do|should) (?:i|we)", q):
        a = kb_answer(question, end.date())
        res = {"intent": "knowledge", "answer": a["answer"], "sources": [{k: s[k] for k in ("n", "title", "section", "source_url", "authority", "verification")} for s in a["sources"]]}
    elif re.search(r"forecast|expect|predict|next (?:month|week)|project", q):
        f = store.get_result("forecast")
        if not f:
            return _empty("forecast")
        tot, lo, hi = (sum(x[k] for x in f["forecast"]) for k in ("forecast", "low", "high"))
        bt = f["backtest"]["scores"][f["model"]]
        res = {"intent": "forecast", "answer": f"About {_n(tot)} complaints are expected over the next {f['horizon_days']} days, or {tot / f['horizon_days']:.0f} a day, across all categories. In backtests this model's daily error averaged {bt['wape']:.1%} of volume.",
               "table": _table(["Date", "Forecast", "Low", "High"], [[x["date"], x["forecast"], x["low"], x["high"]] for x in f["forecast"][:7]])}
    elif re.search(r"spike|anomal|unusual|outage|incident", q):
        a = [x for x in (store.get_result("anomalies") or {}).get("items", []) if not (cat := next((c for c, rx in _CAT.items() if re.search(rx, q)), None)) or x["category"] == cat]
        res = {"intent": "anomalies", "answer": f"{len(a)} unusual issue-days were detected. The most recent was {a[0]['date']}: {a[0]['issue']}, with {a[0]['count']} complaints against about {a[0]['expected']:.0f} expected." if a else "No unusual spikes were detected.",
               "table": _table(["Date", "Issue", "Complaints", "Expected"], [[x["date"], x["issue"], x["count"], x["expected"]] for x in a[:10]])}
    elif re.search(r"rising|emerging|increas|grow|trend(?:ing)?\b|worse", q) and not re.search(r"dissatisf|sentiment", q):
        e = (store.get_result("emerging") or {}).get("items", [])
        res = {"intent": "emerging", "answer": (f"{len(e)} issue(s) are well above their usual share. The strongest is {e[0]['issue']}: {e[0]['recent_count']} complaints in 28 days against about {e[0]['expected_count']:.0f} expected. This is a detected pattern, not a confirmed cause."
                                               if e else "No issue is currently above its usual share by a significant margin."), "table": _table(["Issue", "Last 28 days", "Expected", "Growth"], [[x["issue"], x["recent_count"], x["expected_count"], f"{x['growth']:.0%}"] for x in e])}
    elif re.search(r"overdue|sla|breach|at risk|late", q):
        p, done = d[d.pending], d[~d.pending]
        od, ar = p[p.sla_state == "overdue"], p[p.sla_state == "at_risk"]
        t = od.groupby("category").size().sort_values(ascending=False)
        br = (done.sla_state == "breached").mean() if len(done) else 0
        res = {"intent": "sla", "answer": f"{_n(len(od))} of {_n(len(p))} pending complaints are overdue and {_n(len(ar))} are at risk{scope}. {br:.1%} of resolved complaints missed the internal target." + (f" {t.index[0]} has the most overdue cases ({_n(t.iloc[0])})." if len(t) else ""),
               "table": _table(["Category", "Overdue"], [[k, int(v)] for k, v in t.items()])}
    elif re.search(r"long(?:est)?|slow|resolution time|how fast|quick", q):
        t = d.groupby("category").resolution_hours.agg(["mean", "median"]).dropna().sort_values("mean", ascending=False)
        if t.empty:
            return _empty("resolution_time")
        res = {"intent": "resolution_time", "answer": f"{t.index[0]} takes longest to resolve{scope}, at {t['mean'].iloc[0] / 24:.1f} days on average. {t.index[-1]} is fastest at {t['mean'].iloc[-1] / 24:.1f} days.",
               "table": _table(["Category", "Average days", "Median days"], [[k, round(r["mean"] / 24, 1), round(r["median"] / 24, 1)] for k, r in t.iterrows()])}
    elif re.search(r"escalat", q):
        t = d.groupby("category").escalated.mean().sort_values(ascending=False)
        res = {"intent": "escalation", "answer": f"{d.escalated.mean():.1%} of complaints were escalated{scope}." + (f" {t.index[0]} has the highest rate at {t.iloc[0]:.1%}." if len(t) else ""), "table": _table(["Category", "Escalation rate"], [[k, f"{v:.1%}"] for k, v in t.items()])}
    elif re.search(r"summar|overview|tell me about|explain|what.*happening|recurring|root cause|common|top|main|frequent|most", q):
        if not len(d):
            return _empty("summary")
        t, neg = d.issue.value_counts(), (d.sentiment == "negative").mean()
        res = {"intent": "summary", "answer": f"There are {_n(len(d))} complaints{scope}. The most common issue is {t.index[0]} ({t.iloc[0] / len(d):.0%}). {neg:.0%} have negative sentiment and {_n(d.pending.sum())} are still pending. "
               + (f"Hypotheses to check for the top issue: {'; '.join(ISSUES[t.index[0]][1].causes).lower()}. These are not confirmed causes." if t.index[0] in ISSUES else ""), "table": _table(["Issue", "Complaints", "Share"], [[k, int(v), f"{v / len(d):.0%}"] for k, v in t.head(6).items()])}
    elif re.search(r"how many|number of|count|total|pending|open|volume", q):
        if re.search(r"pending|open|unresolved", q):
            d, desc = d[d.pending], desc + ["pending"]
        elif re.search(r"resolved|closed", q):
            d, desc = d[~d.pending], desc + ["resolved"]
        t = d.category.value_counts()
        res = {"intent": "count", "answer": f"{_n(len(d))} complaints match" + (f" ({', '.join(desc)})." if desc else "."), "table": _table(["Category", "Complaints"], [[k, int(v)] for k, v in t.items()])}
    else:
        a = kb_answer(question, end.date())
        if a["grounded"]:
            res = {"intent": "knowledge", "answer": a["answer"], "sources": [{k: s[k] for k in ("n", "title", "section", "source_url", "authority", "verification")} for s in a["sources"]]}
        else:
            return {"intent": "unknown", "answer": "I can't answer that from the complaint data or the knowledge base. Try one of the suggested questions.", "suggestions": SUGGESTIONS, "mode": "deterministic", "as_of": end.isoformat()}
    res |= {"mode": "deterministic", "as_of": end.isoformat(), "suggestions": SUGGESTIONS}
    if llm.enabled() and res["intent"] != "knowledge":
        _polish(question, res)
    return res


def _polish(question: str, res: dict) -> None:
    try:
        t = llm.complete("Rewrite the answer clearly in at most 4 sentences for a bank operations manager. Use only facts in the answer and table. Do not add numbers or causes.", f"Question: {question}\nAnswer: {res['answer']}\nTable: {res.get('table')}", None, 2000)
        facts = re.sub(r"[,\s]", "", f"{res['answer']} {res.get('table')}")
        if all(n.replace(",", "").rstrip(".") in facts for n in re.findall(r"\d[\d,.]*", t)):
            res |= {"answer": t.strip(), "mode": "llm_grounded"}
    except llm.LLMUnavailable:
        pass


def _empty(intent: str) -> dict:
    return {"intent": intent, "answer": "There is no data for that question yet.", "suggestions": SUGGESTIONS, "mode": "deterministic", "as_of": store.now().isoformat()}


def _complaint(cid: str) -> dict:
    df = store.frame()
    r = df[df.id == cid]
    if r.empty:
        return {"intent": "complaint", "answer": f"No complaint has the ID {cid}."}
    r = r.iloc[0]
    txt = store.texts([cid])[cid]
    return {"intent": "complaint", "answer": f"{cid} is a {r.category} complaint about '{r.issue}', received {r.submitted_at:%d %b %Y}. Status: {r.status}. " + (f"Priority: {r.priority}. " if r.priority else "") + f"Sentiment: {r.sentiment}, urgency {r.urgency}.\n\n\"{txt[:400]}\"", "complaint_id": cid}


assert set(_CAT) == set(CATEGORIES)
