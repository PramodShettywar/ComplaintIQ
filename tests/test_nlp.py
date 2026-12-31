"""Data generation, preprocessing, PII, sentiment and classification."""
import json
from collections import Counter
from pathlib import Path

import pandas as pd
import pytest
from complaintiq.data import synthetic
from complaintiq.nlp.pii import mask
from complaintiq.nlp.preprocess import extract, extract_amounts, missing_information, normalise
from complaintiq.nlp.sentiment import analyse
from complaintiq.taxonomy import CATEGORIES, ISSUES

GOLD = json.loads((Path(__file__).parent / "gold_complaints.json").read_text())


# ---------- synthetic data ----------

@pytest.fixture(scope="module")
def df():
    return synthetic.generate(4000, seed=7)


def test_generator_schema_and_coverage(df):
    assert len(df) == 4000 and df.complaint_id.is_unique
    assert set(df.category) == set(CATEGORIES) and set(df.issue) <= set(ISSUES)
    assert (df.source == "synthetic_in").all()
    assert df.customer_id.str.fullmatch(r"CUST\d+").all()


def test_generator_is_reproducible():
    a, b = synthetic.generate(300, seed=3), synthetic.generate(300, seed=3)
    pd.testing.assert_frame_equal(a, b)


def test_generator_dates_are_consistent(df):
    done = df[df.resolved_at.notna()]
    assert (done.resolved_at >= done.submitted_at).all()
    assert df.loc[df.status == "Resolved", "resolved_at"].notna().all()
    assert df.loc[df.status != "Resolved", "resolved_at"].isna().all()


def test_generated_text_has_no_unmasked_card_or_aadhaar(df):
    kinds = Counter(k for t in df.complaint_text for k in mask(t)[1])
    assert not kinds["CARD"] and not kinds["AADHAAR"] and not kinds["PAN"]


# ---------- PII ----------

@pytest.mark.parametrize("raw,kind", [
    ("my card 4111 1111 1111 1111 was used", "CARD"), ("mail me at test.user@example.com", "EMAIL"), ("send to someone@okbank", "UPI_ID"),
    ("call 98765 43210 please", "PHONE"), ("PAN is ABCPE1234F", "PAN"), ("aadhaar number 1234 5678 9012", "AADHAAR"),
    ("account no 123456789012 is blocked", "ACCOUNT"), ("the OTP is 482913", "SECRET"), ("cvv 123 leaked", "SECRET"), ("DOB 12/03/1988", "DOB")])
def test_pii_is_masked(raw, kind):
    out, counts = mask(raw)
    assert counts == {kind: 1} and f"[{kind}]" in out
    assert not any(tok in out for tok in ("4111", "test.user", "someone@", "43210", "ABCPE", "9012", "482913", "1988"))


def test_pii_keeps_amounts_and_references():
    t = "Rs 25,000 debited on 12 Dec, UTR 512345678901"
    assert mask(t) == (t, {})


# ---------- preprocessing ----------

@pytest.mark.parametrize("t,v", [("Rs 2,499 gone", [2499]), ("₹1.5 lakh lost", [150000]), ("paid 500 rupees", [500]), ("Rs. 20k", [20000]), ("on 12/12/2026", []), ("no amount", [])])
def test_amounts(t, v):
    assert extract_amounts(t) == v


def test_normalise_hinglish_and_noise():
    n = normalise("Paisa NAHI mila!!  Txn https://x.y/z 1234")
    assert "money" in n and "transaction" in n and "http" not in n and "1234" not in n


def test_extract_and_missing_information():
    f = extract("Someone took Rs 9000 by UPI without my permission. My father is a senior citizen.")
    assert f["amount"] == 9000 and "UPI" in f["products"] and f["unauthorised_indicator"] and f["vulnerable_indicator"]
    assert "transaction reference (UTR/RRN)" in missing_information("money gone", "UPI Payments", extract("money gone"))


# ---------- sentiment ----------

def test_sentiment_direction():
    assert analyse("This is the worst bank ever, I am furious and disgusted!!")["sentiment"] == "negative"
    assert analyse("Thank you, the staff were excellent and very helpful.")["sentiment"] == "positive"


def test_emotion_urgency_and_repeat_flags():
    r = analyse("I am tired of this. Third complaint already. I need the money urgently today or I will go to the Ombudsman.")
    assert r["repeat_language"] and r["escalation_language"] and r["urgency"] == "High" and r["frustration"] > 0


# ---------- classification on hand-written complaints ----------

def test_gold_set_is_large_and_valid():
    assert len(GOLD) >= 30 and {ISSUES[g["issue"]][0] for g in GOLD} == set(CATEGORIES)


def test_classifier_on_gold_set(built):
    """The test build uses the fast TF-IDF model trained on 3,000 rows. The threshold catches regressions; real scores are in TESTING_REPORT.md."""
    from complaintiq.nlp.classifier import get_classifier
    pred = get_classifier().predict([g["text"] for g in GOLD])
    acc = sum(p["category"] == ISSUES[g["issue"]][0] for p, g in zip(pred, GOLD)) / len(GOLD)
    assert acc >= .70, acc


def test_prediction_is_consistent_and_uncertain_text_goes_to_review(built):
    from complaintiq.nlp.classifier import get_classifier
    c = get_classifier()
    for p in c.predict([g["text"] for g in GOLD[:10]]):
        assert ISSUES[p["issue"]][0] == p["category"] and 0 <= p["category_confidence"] <= 1
    assert c.predict(["hello there general matter"])[0]["needs_review"]


def test_handing_over_a_secret_is_a_fraud_signal():
    from complaintiq.nlp.preprocess import extract
    risky = ["He sounded official so I gave him the code, I mean the OTP, and the balance became zero.", "My father told the caller his ATM PIN and lost his pension.",
             "I read out the OTP and lost 1,20,000.", "I never shared my password with anyone but money is gone."]
    normal = ["I entered the OTP but the payment page timed out.", "OTP is not coming on my mobile.", "I want to change my UPI PIN.", "The branch gave me a new form for KYC."]
    assert all(extract(t)["unauthorised_indicator"] for t in risky)
    assert not any(extract(t)["unauthorised_indicator"] for t in normal)
