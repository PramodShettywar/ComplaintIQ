"""API integration, validation, roles, rate limits, audit and reports."""
import json

import pytest

TEXT = "Paid Rs 2,499 to a shop using GPay on 21 Dec. Money is deducted but the shopkeeper has not received it."


@pytest.fixture
def auth(monkeypatch):
    from complaintiq.config import get_settings
    monkeypatch.setattr(get_settings(), "auth_enabled", True)
    monkeypatch.setattr(get_settings(), "api_keys", "v:viewer,a:analyst,s:supervisor")
    return lambda k: {"X-API-Key": k}


def test_health_and_meta(client):
    assert client.get("/api/health").json()["status"] == "ok"
    m = client.get("/api/meta").json()
    assert len(m["categories"]) == 12 and m["sources"]["synthetic_in"] == 3000


def test_overview_totals_add_up(client):
    d = client.get("/api/overview").json()
    k = d["kpis"]
    assert k["pending"] + k["resolved"] == k["total"] == sum(c["count"] for c in d["by_category"]) == sum(p["negative"] + p["neutral"] + p["positive"] for p in d["volume"]["points"])


def test_cfpb_data_stays_separate(client):
    if not client.get("/api/meta").json()["sources"].get("cfpb_us"):
        pytest.skip("CFPB data not available offline")
    d = client.get("/api/overview?source=cfpb_us").json()
    assert d["kpis"]["total"] == 200 and d["kpis"]["sla_breach_rate"] is None
    c = client.get("/api/complaints?source=cfpb_us&size=1").json()["items"][0]
    assert c["priority"] is None and client.post(f"/api/complaints/{c['id']}/analyze").status_code == 409


def test_sla_board(client):
    d = client.get("/api/sla").json()
    assert sum(p["pending"] for p in d["by_priority"]) == d["kpis"]["pending"] and "not a regulatory deadline" in json.dumps(d["policy"]).lower()
    assert all(0 <= q["risk"] <= 1 for q in d["queue"])


@pytest.mark.parametrize("f", [{"category": "Loans"}, {"sentiment": "negative"}, {"urgency": "High"}, {"priority": "Critical"}, {"status": "Open"}])
def test_filters(client, f):
    r = client.get("/api/complaints", params=f).json()
    k, v = next(iter(f.items()))
    assert r["total"] > 0 and all(i[k] == v for i in r["items"])


def test_search_and_paging(client):
    a = client.get("/api/complaints?q=loan&size=5&page=1").json()
    b = client.get("/api/complaints?q=loan&size=5&page=2").json()
    assert all("loan" in (i["text"] + i["id"]).lower() for i in a["items"]) and not {i["id"] for i in a["items"]} & {i["id"] for i in b["items"]}
    assert client.get("/api/complaints", params={"q": "' OR 1=1 --"}).json()["total"] == 0
    assert client.get("/api/complaints", params={"q": "%"}).json()["total"] < 3000  # wildcard is escaped


def test_analyse_masks_pii_everywhere(client):
    r = client.post("/api/analyze", json={"text": TEXT + " Call me on 9876543210, card 4111 1111 1111 1111."})
    assert r.status_code == 200 and "9876543210" not in r.text and "4111" not in r.text
    assert r.json()["pii_masked"] == {"PHONE": 1, "CARD": 1}


def test_create_review_and_resolve_lifecycle(client):
    r = client.post("/api/complaints", json={"text": "Someone hacked my net banking and stole Rs 2,00,000. My phone is 9876543210. Help immediately!", "customer_id": "CUST0000001"}).json()
    cid = r["id"]
    c = client.get(f"/api/complaints/{cid}").json()
    assert c["status"] == "Open" and c["priority"] == "Critical" and "9876543210" not in c["text"] and c["label_source"] == "model"
    assert client.patch(f"/api/complaints/{cid}/status", json={"status": "Resolved", "reason": "trying early"}).status_code == 409  # review still pending
    item = next(i for i in client.get("/api/reviews").json()["items"] if i["complaint_id"] == cid)
    out = client.post(f"/api/reviews/{item['id']}", json={"decision": "correct", "issue": "Account takeover or SIM swap"}).json()
    assert out["status"] == "corrected" and out["decision"]["issue"] == "Account takeover or SIM swap"
    assert client.post(f"/api/reviews/{item['id']}", json={"decision": "approve"}).status_code == 409
    assert client.patch(f"/api/complaints/{cid}/status", json={"status": "Resolved", "reason": "verified by the fraud desk"}).status_code == 200
    actions = [h["action"] for h in client.get(f"/api/complaints/{cid}").json()["history"]]
    assert "complaint.status" in actions and "review.decide" in actions or "complaint.create" in actions


def test_new_complaint_is_searchable_by_similarity(client):
    text = "The purple kiosk at Nagpur swallowed my UPI payment of Rs 777"
    cid = client.post("/api/complaints", json={"text": text}).json()["id"]
    assert cid in {s["id"] for s in client.post("/api/analyze", json={"text": text}).json()["root_cause"]["similar"]}


def test_csv_ingestion_rejects_bad_rows(client):
    csv = ("complaint_id,complaint_text,submitted_at\nT1,\"My UPI payment of Rs 500 failed, call 9876543210\",2026-12-20\nT2,,2026-12-20\nT3,ATM did not give cash but debited,not-a-date\nT4,Loan NOC not issued after closure,2031-01-01\n")
    r = client.post("/api/complaints/ingest", files={"file": ("c.csv", csv, "text/csv")}).json()
    assert (r["received"], r["inserted"], r["rejected_invalid"]) == (4, 1, 3)
    assert "9876543210" not in client.get("/api/complaints/LIVE-T1").json()["text"]
    again = client.post("/api/complaints/ingest", files={"file": ("c.csv", csv, "text/csv")}).json()
    assert again["inserted"] == 0 and again["rejected_duplicate_id"] == 1


def test_csv_without_columns_is_rejected(client):
    assert client.post("/api/complaints/ingest", files={"file": ("c.csv", "a,b\n1,2\n", "text/csv")}).status_code == 422


@pytest.mark.parametrize("body", [{"text": "hi"}, {"text": "x" * 6000}, {}, {"text": TEXT, "customer_id": "Ramesh"}, {"text": TEXT, "extra": 1}])
def test_invalid_input_is_rejected(client, body):
    assert client.post("/api/analyze", json=body).status_code == 422


def test_unknown_complaint_is_404(client):
    assert client.get("/api/complaints/NOPE").status_code == 404


@pytest.mark.parametrize("kind", ["complaints", "root-cause", "escalations"])
def test_reports(client, kind):
    c, p = client.get(f"/api/reports/{kind}.csv?days=90"), client.get(f"/api/reports/{kind}.pdf?days=90")
    assert c.status_code == 200 and len(c.text.splitlines()) > 1 and "CUST" not in c.text
    assert p.content[:5] == b"%PDF-" and len(p.content) > 2000


def test_investigation_pdf(client):
    rid = client.post("/api/analyze", json={"text": TEXT}).json()["run_id"]
    assert client.get(f"/api/runs/{rid}/report.pdf").content[:5] == b"%PDF-"


def test_root_cause_confirmation_needs_a_person_and_a_cause(client):
    cid = client.get("/api/root-causes").json()["clusters"][-1]["id"]
    assert client.patch(f"/api/clusters/{cid}", json={"rca_status": "confirmed"}).status_code == 422
    assert client.patch(f"/api/clusters/{cid}", json={"rca_status": "confirmed", "cause": "Reversal batch failed on 3 Dec"}).status_code == 200
    c = next(x for x in client.get("/api/root-causes").json()["clusters"] if x["id"] == cid)
    assert c["rca_status"] == "confirmed" and c["confirmed_by"]
    client.patch(f"/api/clusters/{cid}", json={"rca_status": "detected_pattern"})


def test_csv_formula_injection_is_neutralised():
    from complaintiq.reports.build import _csv_safe
    assert not str(_csv_safe("=HYPERLINK(1)")).startswith("=") and _csv_safe(5) == 5


# ---------- security ----------

def test_roles(client, auth):
    assert client.get("/api/meta").status_code == 401 and client.get("/api/meta", headers=auth("wrong")).status_code == 401
    assert client.get("/api/overview", headers=auth("v")).status_code == 200
    assert client.post("/api/analyze", json={"text": TEXT}, headers=auth("v")).status_code == 403
    assert client.post("/api/analyze", json={"text": TEXT}, headers=auth("a")).status_code == 200
    assert client.get("/api/audit", headers=auth("a")).status_code == 403 and client.get("/api/audit", headers=auth("s")).status_code == 200


def test_analyst_cannot_resolve_critical(client, auth):
    cid = client.get("/api/complaints?priority=Critical&source=synthetic_in&size=1", headers=auth("a")).json()["items"][0]["id"]
    assert client.patch(f"/api/complaints/{cid}/status", json={"status": "Resolved", "reason": "should fail"}, headers=auth("a")).status_code == 403


def test_every_api_route_needs_a_key(client, auth):
    for path, ops in client.get("/openapi.json").json()["paths"].items():
        if path == "/api/health":
            continue
        for m in ops:
            p = path.replace("{kind}", "complaints").replace("{fmt}", "csv").replace("{key}", "forecast").replace("{rid}", "1").replace("{cid}", "1").replace("{run_id}", "1")
            assert client.request(m, p).status_code in (401, 422), (m, path)  # 422 only when the body is checked first
            if m == "get":
                assert client.get(p).status_code in (401, 422)


def test_rate_limit(client, monkeypatch):
    from complaintiq.api import security
    from complaintiq.config import get_settings
    monkeypatch.setattr(get_settings(), "rate_limit_per_minute", 3)
    monkeypatch.setattr(security, "limiter", security.RateLimiter())
    codes = [client.get("/api/meta").status_code for _ in range(5)]
    assert codes == [200, 200, 200, 429, 429]


def test_security_headers(client):
    h = client.get("/api/health").headers
    assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY" and h["cache-control"] == "no-store"


def test_audit_log_has_no_complaint_text(client):
    client.post("/api/analyze", json={"text": "Unique marker zebra: my UPI payment of Rs 500 failed"})
    r = client.get("/api/audit").text
    assert "ai.analyze" in r and "zebra" not in r


def test_no_endpoint_replies_to_customers_or_refunds(client):
    paths = " ".join(client.get("/openapi.json").json()["paths"]).lower()
    assert not any(w in paths for w in ("refund", "send", "reply", "deny", "auto"))
