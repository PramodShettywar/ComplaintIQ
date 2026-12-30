"""Explainable priority scoring and configurable SLA rules (config/policy.yaml)."""
import math
from datetime import datetime, timedelta

from .config import get_policy
from .taxonomy import MONEY_MISSING_ISSUES, issue_severity

PRIORITIES = ["Critical", "High", "Medium", "Low"]


def score(category: str, issue: str | None, facts: dict, senti: dict, is_repeat: bool = False, escalated: bool = False,
          pending_days: float = 0) -> dict:
    """Return priority, numeric score and the contribution of every factor."""
    p = get_policy()["priority"]
    w, c = p["weights"], []

    def add(factor: str, pts: float, why: str):
        if pts:
            c.append({"factor": factor, "points": round(pts, 1), "reason": why})

    add("Issue type", issue_severity(issue) * w["issue_severity"], f"Base severity of '{issue or category}'")
    if facts.get("unauthorised_indicator") or category == "Unauthorised Transactions":
        add("Unauthorised transaction indicator", w["unauthorised_indicator"], "Text or category suggests activity the customer did not authorise")
    amt = facts.get("amount") or 0
    for limit in (100000, 25000, 5000):
        if amt >= limit:
            add("Financial impact", w[f"amount_over_{limit}"], f"Amount mentioned is Rs {amt:,.0f}")
            break
    if issue in MONEY_MISSING_ISSUES:
        add("Customer money outstanding", w["money_not_received"], "Funds have left the customer and are not accounted for")
    if senti["urgency"] in ("High", "Medium"):
        add("Urgency language", w[f"urgency_{senti['urgency'].lower()}"], f"{senti['urgency']} urgency wording")
    if is_repeat or senti.get("repeat_language"):
        add("Repeated complaint", w["repeat_complaint"], "Customer has raised this before")
    if escalated or senti.get("escalation_language"):
        add("Escalation history", w["prior_escalation"], "Already escalated, or customer mentions the Ombudsman or legal action")
    if facts.get("vulnerable_indicator"):
        add("Possible customer vulnerability", w["vulnerable_customer"], "Mentions age, bereavement, medical need or similar")
    for d in (30, 15, 7):
        if pending_days > d:
            add("Time pending", w[f"pending_over_{d}_days"], f"Pending for {pending_days:.0f} days")
            break
    s = (w["sentiment_negative"] if senti["sentiment"] == "negative" else 0) + (w["anger"] if senti["anger"] >= .5 else 0)
    add("Sentiment (capped)", min(s, p["sentiment_cap"]), "Negative tone. Capped so tone alone can never set severity")
    total = sum(x["points"] for x in c)
    pr = next((k for k in PRIORITIES[:3] if total >= p["thresholds"][k]), "Low")
    return {"priority": pr, "score": round(total, 1), "factors": sorted(c, key=lambda x: -x["points"])}


def sla_hours(category: str, priority: str) -> float:
    s = get_policy()["sla"]
    return s.get("category_overrides", {}).get(category, {}).get(priority, s["resolution_hours"][priority])


def due_at(category: str, priority: str, submitted: datetime) -> datetime:
    return submitted + timedelta(hours=sla_hours(category, priority))


def sla_state(submitted: datetime, due: datetime | None, resolved: datetime | None, now: datetime) -> str:
    if due is None:
        return "not_applicable"
    if resolved is not None:
        return "met" if resolved <= due else "breached"
    if now > due:
        return "overdue"
    used = (now - submitted) / (due - submitted)
    return "at_risk" if used >= get_policy()["sla"]["at_risk_fraction"] else "on_track"


def escalation(priority: str, category: str, is_repeat: bool) -> dict:
    e = get_policy()["escalation"]
    if priority in e["recommend_for_priorities"]:
        return {"recommended": True, "reason": f"{priority} priority cases go to a supervisor under {get_policy()['policy_document']}"}
    if is_repeat and priority in e["escalate_repeat_if_priority"]:
        return {"recommended": True, "reason": "Repeated complaint at High priority or above"}
    return {"recommended": False, "reason": "No escalation rule matched"}


def breach_probability(median_hours: float, sigma: float, elapsed_h: float, sla_h: float) -> float:
    """P(resolution takes longer than the SLA | still open after elapsed_h), assuming log-normal resolution time."""
    if elapsed_h >= sla_h:
        return 1.0

    def surv(h):
        return 1.0 if h <= 0 else .5 * math.erfc((math.log(h) - math.log(max(median_hours, .1))) / (sigma * math.sqrt(2)))
    return round(min(1.0, surv(sla_h) / max(surv(elapsed_h), 1e-9)), 4)
