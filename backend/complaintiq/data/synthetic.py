"""Synthetic Indian banking complaint generator.

Everything here is fabricated: customers, amounts, references and incidents. Volumes, incident dates and resolution
times come from the documented rules below, so analytics on this data show METHOD quality, not real Indian banking trends.
"""
import json
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from ..config import get_settings
from ..taxonomy import ISSUES, TAXONOMY, issue_category
from . import phrases as P

END = datetime(2026, 12, 30, 18, 0)
START = datetime(2025, 1, 1)
CHANNELS = ["Mobile App", "Email", "Call Centre", "Branch", "Web Portal", "Social Media"]
CHANNEL_P = [0.31, 0.20, 0.21, 0.12, 0.12, 0.04]
CATEGORY_P = {  # deliberately imbalanced
    "UPI Payments": .235, "Fund Transfers": .10, "Unauthorised Transactions": .10, "Credit Cards": .105, "Debit Cards": .06,
    "Loans": .10, "Account Opening & KYC": .08, "Net & Mobile Banking": .075, "ATM Services": .05, "Charges & Fees": .05,
    "Customer Service": .03, "Insurance & Disputes": .015}
# Injected incidents: ground truth used to evaluate anomaly detection.
INCIDENTS = [
    {"start": "2025-03-29", "days": 3, "issue": "UPI transaction declined", "multiplier": 14, "note": "UPI switch outage"},
    {"start": "2025-07-14", "days": 2, "issue": "Net banking outage", "multiplier": 25, "note": "Net banking downtime"},
    {"start": "2025-10-18", "days": 4, "issue": "UPI refund delayed", "multiplier": 9, "note": "Festive-season refund backlog"},
    {"start": "2026-02-09", "days": 3, "issue": "OTP not received", "multiplier": 18, "note": "SMS aggregator failure"},
    {"start": "2026-05-04", "days": 5, "issue": "Account frozen due to KYC", "multiplier": 12, "note": "Bulk KYC freeze run"},
    {"start": "2026-08-21", "days": 2, "issue": "ATM cash not dispensed but debited", "multiplier": 18, "note": "ATM switch fault"},
    {"start": "2026-10-31", "days": 3, "issue": "EMI deducted twice or incorrectly", "multiplier": 12, "note": "Duplicate mandate presentation"},
]
# Slow ramp in the last weeks: ground truth for "emerging trend" detection.
EMERGING = {"issue": "Phishing or OTP fraud", "start": "2026-11-20", "max_multiplier": 4.0}


def _amount(rng, issue: str) -> int:
    scale = {"Loans": 10.0, "Unauthorised Transactions": 9.9, "Fund Transfers": 9.6, "Charges & Fees": 6.0,
             "Insurance & Disputes": 9.4, "ATM Services": 8.5}.get(issue_category(issue), 7.8)
    v = float(np.clip(rng.lognormal(scale, 0.9), 49, 2_500_000))
    return int(round(v / 100) * 100) if v > 1000 else int(v)


def _typo(rng, s: str) -> str:
    chars = list(s)
    for _ in range(max(1, len(s) // 60)):
        i = int(rng.integers(1, len(chars) - 1))
        r = rng.random()
        if r < .4:
            chars[i], chars[i - 1] = chars[i - 1], chars[i]
        elif r < .75:
            chars[i] = ""
        else:
            chars[i] = chars[i] * 2
    return "".join(chars)


def _pick(rng, seq):
    return seq[int(rng.integers(len(seq)))]


def render(rng, issue: str, when: datetime, repeat: bool, amount: int, phrase_idx: int, tone: str, tone_idx: int,
           urgent: bool, escalate: bool, vague: bool) -> str:
    """Compose one complaint text with noise: typos, Hinglish, mixed issues and vague wording."""
    slots = {"amt": f"{amount:,}" if rng.random() < .5 else str(amount), "bank2": _pick(rng, ["another bank", "Bank B", "Bank C"]),
             "merch": _pick(rng, P.MERCHANTS), "days": int(rng.integers(3, 45)), "n": int(rng.integers(2, 6)),
             "date": (when - timedelta(days=int(rng.integers(1, 20)))).strftime(_pick(rng, ["%d %b", "%d/%m/%Y", "%d-%m"])),
             "city": _pick(rng, P.CITIES), "ref": f"CR{rng.integers(10**7, 10**8)}", "chan": _pick(rng, ["app", "call centre", "website"])}
    core = _pick(rng, P.VAGUE) if vague else P.vary(rng, P.CORE[issue][phrase_idx])
    parts = [_pick(rng, P.OPEN), core]
    if rng.random() < .45:
        parts.append(_pick(rng, P.CONTEXT))
    if rng.random() < .13:  # a second, distracting issue
        other, split = _pick(rng, list(ISSUES)), P.SPLIT[issue][phrase_idx]
        parts.append("Also " + P.vary(rng, _pick(rng, [c for c, sp in zip(P.CORE[other], P.SPLIT[other]) if sp == split])))  # same split: no leakage
    if repeat:
        parts.append(_pick(rng, P.REPEAT))
    parts.append(P.TONE[tone][tone_idx])
    if urgent:
        parts.append(_pick(rng, P.URGENT))
    if escalate:
        parts.append(_pick(rng, P.ESCALATE))
    text = ". ".join(p.format(**slots).strip().rstrip(".,") for p in parts if p) + "."
    if rng.random() < .12:
        for a, b in P.HINGLISH:
            if rng.random() < .6:
                text = text.replace(a, b)
    if rng.random() < .22:
        text = _typo(rng, text)
    if rng.random() < .15:
        text = text.lower()
    if tone == "angry" and rng.random() < .25:
        text = text.upper()
    return text


def generate(n: int | None = None, seed: int | None = None) -> pd.DataFrame:
    s = get_settings()
    n, rng = n or s.synthetic_rows, np.random.default_rng(seed or s.seed)
    days = pd.date_range(START, END.date(), freq="D")
    issues = list(ISSUES)
    cat_p = np.array([CATEGORY_P[issue_category(i)] for i in issues])
    within = np.array([1 / len(TAXONOMY[issue_category(i)]["issues"]) for i in issues])
    skew = rng.dirichlet(np.ones(len(issues)) * 12) * len(issues)
    base = cat_p * within * skew
    trend = 1 + 0.45 * np.arange(len(days)) / len(days)
    dow = np.array([1.12, 1.08, 1.04, 1.0, 1.02, .86, .72])[days.day_of_week]
    month_start = np.where(days.day <= 5, 1.18, 1.0)
    w = np.outer(trend * dow * month_start, base) * rng.lognormal(0, .10, (len(days), 1))
    for inc in INCIDENTS:
        d0 = days.get_loc(pd.Timestamp(inc["start"]))
        w[d0:d0 + inc["days"], issues.index(inc["issue"])] *= inc["multiplier"]
    d0 = days.get_loc(pd.Timestamp(EMERGING["start"]))
    w[d0:, issues.index(EMERGING["issue"])] *= np.linspace(1.2, EMERGING["max_multiplier"], len(days) - d0)
    n_repeat = int(n * .06)
    draws = rng.multinomial(n - n_repeat, (w / w.sum()).ravel()).reshape(w.shape)

    rows = []
    n_customers = int(n * .72)

    def add(issue, when, cust, repeat_of=None, prev=None):
        tone_p = {"angry": .22, "frustrated": .34, "worried": .16, "neutral": .22, "polite": .06}
        if ISSUES[issue][1].severity <= 9:
            tone_p = {"angry": .15, "frustrated": .30, "worried": .05, "neutral": .38, "polite": .12}
        if repeat_of:
            tone_p = {"angry": .42, "frustrated": .42, "worried": .10, "neutral": .06, "polite": .0}
        tone = str(rng.choice(list(tone_p), p=list(tone_p.values())))
        amount = prev["amount"] if prev else _amount(rng, issue)
        phrase_idx = prev["phrase_id"] if prev and rng.random() < .6 else int(rng.integers(8))
        tone_idx = int(rng.integers(5))
        sev = ISSUES[issue][1].severity
        urgent = bool(rng.random() < (.10 + .012 * sev))
        escalate = bool(rng.random() < (.05 + (.25 if repeat_of else 0)))
        vague = bool(rng.random() < .03)
        text = render(rng, issue, when, bool(repeat_of), amount, phrase_idx, tone, tone_idx, urgent, escalate, vague)
        has_amt = str(amount) in text.replace(",", "")
        # Historic triage label: latent risk plus human noise
        risk = sev * 1.6 + (12 if amount > 100000 else 6 if amount > 25000 else 0) + (8 if repeat_of else 0) + (6 if urgent else 0) + rng.normal(0, 6)
        pr = "Critical" if risk > 52 else "High" if risk > 34 else "Medium" if risk > 17 else "Low"
        cat = issue_category(issue)
        channel = str(rng.choice(CHANNELS, p=CHANNEL_P))
        median_h = {"Critical": 17, "High": 46, "Medium": 100, "Low": 170}[pr]
        median_h *= {"Loans": 1.6, "Insurance & Disputes": 1.8, "Account Opening & KYC": 1.25, "Net & Mobile Banking": .75}.get(cat, 1.0)
        median_h *= {"Branch": 1.25, "Email": 1.15, "Mobile App": .9}.get(channel, 1.0) * (1.3 if repeat_of else 1)
        median_h *= 1.15 if when.weekday() >= 4 else 1.0
        hours = float(np.clip(rng.lognormal(np.log(median_h), .55), .5, 24 * 90))
        if rng.random() < .025:  # long-tail cases that get stuck
            hours = min(hours * float(rng.uniform(5, 14)), 24 * 120)
        closed = when + timedelta(hours=hours)
        escalated = bool(rng.random() < ({"Critical": .34, "High": .14, "Medium": .05, "Low": .015}[pr] + (.15 if repeat_of else 0) + (.12 if escalate else 0)))
        resolved = closed <= END
        status = "Resolved" if resolved else ("Escalated" if escalated else str(rng.choice(["Open", "In Progress", "Awaiting Customer"], p=[.35, .5, .15])))
        rows.append(dict(customer_id=cust, complaint_text=text, category=cat, issue=issue, submitted_at=when, channel=channel, status=status,
                         resolved_at=closed if resolved else pd.NaT, resolution_hours=round(hours, 1) if resolved else np.nan,
                         reported_priority=pr, escalated=escalated, amount=amount if has_amt else np.nan, true_tone=tone, tone_id=tone_idx, phrase_id=-1 if vague else phrase_idx, split=P.SPLIT[issue][phrase_idx],
                         is_repeat=bool(repeat_of), repeat_of=repeat_of, city=str(_pick(rng, P.CITIES)), _k=len(rows)))
        return rows[-1] | {"amount": amount}

    originals = []
    hour_p = np.array([1, 1, 1, 1, 1, 2, 3, 5, 8, 11, 13, 13, 11, 10, 11, 12, 12, 11, 9, 8, 7, 5, 3, 2], float)
    hour_p /= hour_p.sum()
    for di, ii in zip(*np.nonzero(draws)):
        for _ in range(draws[di, ii]):
            when = days[di].to_pydatetime() + timedelta(hours=int(rng.choice(24, p=hour_p)), minutes=int(rng.integers(60)))
            when = min(when, END - timedelta(minutes=int(rng.integers(1, 600))))
            r = add(issues[ii], when, f"CUST{int(rng.integers(1, n_customers)):07d}")
            if r["submitted_at"] < END - timedelta(days=30):
                originals.append(r)
    for k in rng.choice(len(originals), n_repeat, replace=False):
        o = originals[k]
        add(o["issue"], o["submitted_at"] + timedelta(days=float(rng.uniform(1, 28))), o["customer_id"], repeat_of=o["_k"], prev=o)

    df = pd.DataFrame(rows).sort_values("submitted_at", kind="stable").reset_index(drop=True)
    df.insert(0, "complaint_id", [f"SYN-{i + 1:06d}" for i in range(len(df))])
    ids = dict(zip(df["_k"], df["complaint_id"]))
    df["repeat_of"] = df["repeat_of"].map(ids).astype("object")
    df["source"] = "synthetic_in"
    return df.drop(columns="_k")


def main() -> pd.DataFrame:
    s = get_settings()
    df = generate()
    out = s.data_dir / "processed"
    out.mkdir(parents=True, exist_ok=True)
    df.to_parquet(out / "synthetic_in.parquet", index=False)
    df.sample(min(1000, len(df)), random_state=1).sort_values("complaint_id").to_csv(out / "sample_1000.csv", index=False)
    s.artifacts_dir.mkdir(exist_ok=True)
    (s.artifacts_dir / "synthetic_ground_truth.json").write_text(json.dumps({"incidents": INCIDENTS, "emerging": EMERGING, "end": END.isoformat(), "rows": len(df)}, indent=2))
    return df


if __name__ == "__main__":
    d = main()
    print(d.shape, d.issue.nunique())
