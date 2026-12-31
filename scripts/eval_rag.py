"""Measure policy retrieval: is the right document near the top, are answers cited, and are unanswerable questions refused?

  PYTHONPATH=backend python scripts/eval_rag.py
"""
import json
import re
from datetime import date

from complaintiq.config import ROOT, get_settings
from complaintiq.rag.index import get_index
from complaintiq.rag.recommend import answer, grounded, recommend

ON = date(2026, 12, 30)
# question, acceptable documents. Questions are worded differently from the documents.
QUESTIONS = [
    ("My shop payment through UPI was cut from my account but the merchant never got it. How long can the bank take?", {"RBI-DPCP-2026", "CIQ-SOP-02"}),
    ("Machine did not give notes but account was debited, what is the reversal time?", {"RBI-DPCP-2026", "CIQ-SOP-08"}),
    ("How much per day does the bank owe for a late IMPS reversal?", {"RBI-DPCP-2026"}),
    ("Does the customer need to ask for delay compensation?", {"RBI-DPCP-2026"}),
    ("What is the maximum award the ombudsman can give?", {"RBI-IOS-2026"}),
    ("Can a customer go straight to the RBI ombudsman without writing to the bank?", {"RBI-IOS-2026", "CIQ-SOP-10"}),
    ("Is there a limit on the disputed amount under the integrated scheme?", {"RBI-IOS-2026"}),
    ("Who reviews complaints the bank rejects before telling the customer?", {"RBI-IO-2026"}),
    ("Can the bank overrule its internal ombudsman?", {"RBI-IO-2026"}),
    ("How fast must house papers be returned after the loan is repaid?", {"RBI-RBC-2025", "CIQ-SOP-06"}),
    ("Are penal charges on a missed EMI allowed?", {"RBI-RBC-2025"}),
    ("How many days to close a credit card?", {"RBI-CARDS-2025", "CIQ-SOP-05"}),
    ("Can a bank send a credit card nobody asked for?", {"RBI-CARDS-2025"}),
    ("How soon must a card billing dispute be explained?", {"RBI-CARDS-2025"}),
    ("How often does a low-risk customer need to update KYC?", {"RBI-KYC-2025"}),
    ("How many reminders before KYC expires?", {"RBI-KYC-2025"}),
    ("When should a NEFT credit reach the beneficiary?", {"RBI-NEFT-FAQ"}),
    ("What interest is due on a delayed RTGS return?", {"RBI-RTGS-FAQ"}),
    ("Customer shared an OTP with a fraudster, what do we do first?", {"CIQ-SOP-04"}),
    ("What are our internal targets for critical complaints?", {"CIQ-SOP-01"}),
    ("Who is allowed to approve a refund or close a complaint?", {"CIQ-SOP-01", "CIQ-SOP-10"}),
    ("Customer sent money to the wrong account number", {"CIQ-SOP-03"}),
    ("Recovery agents are threatening the borrower", {"CIQ-SOP-06", "RBI-RBC-2025"}),
    ("How long must someone wait for the bank before going to the ombudsman?", {"RBI-IOS-2026"}),
    ("Who has to prove the customer was at fault in an online fraud?", {"RBI-LIABILITY-2025"}),
    ("Can the bank charge a fee when I repay my floating rate home loan early?", {"RBI-RBC-2025"}),
    ("At what hours may collection staff phone a borrower?", {"RBI-RBC-2025"}),
    ("Policy was sold with a fixed deposit without consent", {"CIQ-SOP-09"}),
    ("Customer cannot log in to the mobile app after an update", {"CIQ-SOP-08"}),
    ("KYC documents submitted but account is still frozen", {"CIQ-SOP-07", "RBI-KYC-2025"}),
]
UNANSWERABLE = ["What is the capital of France?", "What is the best mutual fund to buy?", "How do I bake sourdough bread?", "Who won the cricket world cup?", "What is the home loan interest rate at my bank today?", "Which movie should I watch tonight?"]


def main() -> dict:
    ix, h1, h3, rr, misses, cited = get_index(), 0, 0, 0.0, [], 0
    for q, ok in QUESTIONS:
        ids = [h["document_id"] for h in ix.search(q, 5, None, ON)]
        rank = next((i for i, d in enumerate(ids, 1) if d in ok), None)
        h1, h3, rr = h1 + (rank == 1), h3 + bool(rank and rank <= 3), rr + (1 / rank if rank else 0)
        if not rank or rank > 3:
            misses.append({"question": q, "expected": sorted(ok), "got": ids[:3]})
        a = answer(q, ON)
        cited += bool(a["grounded"] and grounded(a["answer"], a["sources"])[0])
    refused = [q for q in UNANSWERABLE if not answer(q, ON)["grounded"]]
    # Recommendations: each sentence must be copied from the source it cites
    gold = json.loads((ROOT / "tests" / "gold_complaints.json").read_text())
    from complaintiq.taxonomy import ISSUES
    sent = bad = 0
    for g in gold:
        r = recommend(g["text"], ISSUES[g["issue"]][0], g["issue"], on=ON)
        src = {s["n"]: re.sub(r"\s+", " ", s["text"]) for s in r["sources"]}
        for x in r["steps"] + r["regulatory_guidance"]:
            sent += 1
            bad += x["text"] not in src.get(x["citation"], "")
    n = len(QUESTIONS)
    out = {"n": n, "hit_rate_at_1": h1 / n, "hit_rate_at_3": h3 / n, "mrr_at_5": round(rr / n, 3), "answers_with_valid_citations": cited / n, "misses": misses,
           "unanswerable": {"n": len(UNANSWERABLE), "refused": len(refused), "wrongly_answered": [q for q in UNANSWERABLE if q not in refused]},
           "recommendations": {"complaints": len(gold), "sentences": sent, "sentences_not_in_cited_source": bad},
           "note": "Questions were written by the same author as the documents, so real questions will do worse."}
    (get_settings().artifacts_dir / "rag_eval.json").write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    print(json.dumps(main(), indent=1))
