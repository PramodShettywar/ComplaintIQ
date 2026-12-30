"""Priority policy, SLA, clustering, trends, forecasting and duplicates."""
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
import pytest
from complaintiq.analytics import timeseries
from complaintiq.nlp.preprocess import extract
from complaintiq.nlp.sentiment import analyse
from complaintiq.priority import PRIORITIES, breach_probability, due_at, escalation, score, sla_hours, sla_state

T0 = datetime(2026, 12, 1, 9)
CALM = analyse("I would like to report this.")


def pr(cat, issue, text, **k):
    return score(cat, issue, extract(text), analyse(text), **k)


def test_unauthorised_high_value_is_critical():
    r = pr("Unauthorised Transactions", "Phishing or OTP fraud", "Rs 1,50,000 stolen by fraud. Block my account immediately!")
    assert r["priority"] == "Critical" and r["score"] == pytest.approx(sum(f["points"] for f in r["factors"]), abs=.2)


def test_minor_issue_is_low():
    assert pr("Credit Cards", "Credit card rewards or cashback missing", "Cashback has not been posted.")["priority"] == "Low"


def test_sentiment_alone_never_changes_severity_much():
    angry = analyse("DISGUSTING!!! Worst bank ever. I am furious, pathetic and shameful service!!!") | {"urgency": "Low", "repeat_language": False, "escalation_language": False}
    a = score("Credit Cards", "Credit card rewards or cashback missing", {"amount": None}, angry)
    b = score("Credit Cards", "Credit card rewards or cashback missing", {"amount": None}, CALM | {"sentiment": "neutral", "anger": 0, "urgency": "Low"})
    assert 0 < a["score"] - b["score"] <= 5 and a["priority"] == "Low"


@pytest.mark.parametrize("kw", [{"is_repeat": True}, {"escalated": True}, {"pending_days": 20}])
def test_history_raises_the_score(kw):
    t = "NEFT of Rs 8,000 has not been credited."
    assert pr("Fund Transfers", "NEFT or RTGS credit delayed", t, **kw)["score"] > pr("Fund Transfers", "NEFT or RTGS credit delayed", t)["score"]


def test_sla_targets_follow_policy_and_order():
    h = [sla_hours("UPI Payments", p) for p in PRIORITIES]
    assert h == sorted(h) and sla_hours("Loans", "Medium") > sla_hours("UPI Payments", "Medium")
    assert due_at("UPI Payments", "Critical", T0) == T0 + timedelta(hours=h[0])


def test_sla_states():
    due = T0 + timedelta(hours=100)
    assert sla_state(T0, due, None, T0 + timedelta(hours=10)) == "on_track"
    assert sla_state(T0, due, None, T0 + timedelta(hours=90)) == "at_risk"
    assert sla_state(T0, due, None, T0 + timedelta(hours=101)) == "overdue"
    assert sla_state(T0, due, T0 + timedelta(hours=5), T0 + timedelta(hours=500)) == "met"
    assert sla_state(T0, due, T0 + timedelta(hours=120), T0 + timedelta(hours=500)) == "breached"
    assert sla_state(T0, None, None, T0) == "not_applicable"


def test_breach_probability_grows_with_time():
    p = [breach_probability(50, .6, e, 72) for e in (0, 30, 60, 71, 72)]
    assert p == sorted(p) and p[-1] == 1.0 and 0 < p[0] < 1


def test_escalation_rules():
    assert escalation("Critical", "UPI Payments", False)["recommended"]
    assert not escalation("Low", "UPI Payments", True)["recommended"]


def test_forecast_learns_weekly_pattern():
    ix = pd.date_range("2025-01-01", periods=400)
    y = pd.Series(100 + 30 * (ix.day_of_week < 5) + np.random.default_rng(0).normal(0, 3, 400), index=ix)
    f = timeseries.forecast(y)
    assert len(f["forecast"]) == 30 and f["backtest"]["scores"][f["model"]]["wape"] < .06
    assert all(x["low"] <= x["forecast"] <= x["high"] for x in f["forecast"])


def test_anomaly_detector_finds_planted_spike_only():
    rng, end = np.random.default_rng(1), pd.Timestamp("2026-06-30 18:00")
    days = pd.date_range("2026-01-01", "2026-06-30")
    rows = [(d + pd.Timedelta(hours=10), "UPI Payments", "UPI transaction declined") for d in days for _ in range(rng.poisson(8) + (60 if d == pd.Timestamp("2026-05-10") else 0))]
    found = timeseries.anomalies(pd.DataFrame(rows, columns=["submitted_at", "category", "issue"]), end)
    assert "2026-05-10" in {f["date"] for f in found} and len(found) <= 2


# ---------- results of the real bootstrap ----------

def test_clusters_are_patterns_not_causes(client):
    r = client.get("/api/root-causes").json()
    assert len(r["clusters"]) >= 10
    for c in r["clusters"]:
        assert c["rca_status"] == "detected_pattern" and c["confirmed_cause"] is None and c["hypotheses"] and c["representatives"]


def test_stored_analytics_are_available(client):
    for k in ("forecast", "anomalies", "topics", "dissatisfaction", "emerging", "resolution_model"):
        assert client.get(f"/api/analytics/{k}").status_code == 200, k


def test_evaluation_results_are_exposed(client):
    m = client.get("/api/models").json()
    assert 0 <= m["duplicates"]["test"]["precision"] <= 1 and m["clustering"]["clusters"] >= 10
