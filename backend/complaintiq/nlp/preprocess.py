"""Text normalisation and entity extraction."""
import re
import unicodedata

_HINGLISH = {"paisa": "money", "paise": "money", "nahi mila": "not received", "nahi": "not", "mera": "my", "bahut": "very",
             "dikkat": "problem", "abhi tak": "still", "bank wale": "bank", "pls": "please", "plz": "please", "acct": "account",
             "a/c": "account", "txn": "transaction", "amt": "amount", "recd": "received", "gaya": "gone", "kat": "deducted"}
_HING_RE = re.compile(r"(?<!\w)(" + "|".join(sorted(map(re.escape, _HINGLISH), key=len, reverse=True)) + r")(?!\w)")
_AMT = re.compile(r"(?i)(?:₹|\brs\.?|\binr\b|\brupees\b)\s*([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k\b)?|\b([\d,]+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|k)?\s*(?:rupees|rs\b|inr\b|/-)")
_BARE = re.compile(r"(?i)(?:amount|paid|sent|transfer(?:red)?|debited|deducted|withdrew|withdraw|lost|of|gone|emptied|spent|charged)\s+(?:of\s+)?(\d[\d,]{2,9})(?!\d|[/-]\d)\b(?!\s*(?:days?|times|minutes|hours))")
_MULT = {"lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7, "k": 1e3}


def normalise(text: str) -> str:
    """Lower-case, fold unicode, translate common Hinglish and shorthand, collapse whitespace and drop long digits."""
    t = unicodedata.normalize("NFKC", text or "").lower()
    t = _HING_RE.sub(lambda m: _HINGLISH[m.group(1)], t)
    t = re.sub(r"https?://\S+", " url ", t)
    t = re.sub(r"\[[a-z_]+\]", " ", t)
    t = re.sub(r"x{2,}", " ", t)            # CFPB redactions
    t = re.sub(r"\d[\d,./-]*", " num ", t)
    t = re.sub(r"[^a-z0-9\s']", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def extract_amounts(text: str) -> list[float]:
    out = []
    for m in _AMT.finditer(text):
        num, unit = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
        try:
            out.append(float(num.replace(",", "")) * _MULT.get((unit or "").lower(), 1))
        except ValueError:
            pass
    if not out:
        for m in _BARE.finditer(text):
            v = float(m.group(1).replace(",", ""))
            if not 1990 <= v <= 2035:
                out.append(v)
    return out


_PRODUCTS = {"UPI": r"\bupi\b|gpay|google pay|phonepe|bhim|paytm|\bqr\b", "NEFT": r"\bneft\b", "RTGS": r"\brtgs\b", "IMPS": r"\bimps\b",
             "Credit card": r"credit card", "Debit card": r"debit card|atm card", "ATM": r"\batm\b|cash machine", "Loan": r"\bloans?\b|\bemis?\b",
             "KYC": r"\b(?:re-?)?kyc\b", "Net banking": r"net ?banking|internet banking", "Mobile app": r"mobile (?:banking|app)|bank app",
             "Insurance": r"insurance|\bpolicy\b|insurer"}
_REF = re.compile(r"\b(?:CR\d{8}|(?:UTR|RRN|ref(?:erence)?)\D{0,12}[A-Z0-9]*\d{6,}[A-Z0-9]*)\b", re.I)
_DAYS = re.compile(r"(?i)\b(\d{1,3})\s*(day|week|month)s?\b")
_VULN = re.compile(r"(?i)senior citizen|pension|\b(?:old|elderly|late)\s+(?:father|mother|husband|wife|parents)|widow|disab|hospital|medicine|treatment|medical")
_UNAUTH = re.compile(r"(?i)unauthori[sz]ed|fraud|without my (?:knowledge|permission|consent)|did not (?:do|make|authori[sz]e)|scam|phish|hack|cheated|cloned|sim swap|duplicate sim|not me\b|never approved|neither i nor|shared (?:the )?otp|i have never been there|nobody in my family|asked for the code|intruder|tricked into")
# The customer handed over (or denies handing over) a secret. "Entered the OTP" is left out because it is a normal step.
_SECRET = r"(?:otp|pin|cvv|password|passcode|card (?:number|details)|(?:security|verification) code)"
_SHARED = re.compile(rf"(?i)\b(?:shar(?:ed|ing)|gave|given|told|read out|reading out|disclosed|revealed|handed over|took|passed on)\b[^.!?\n]{{0,40}}\b{_SECRET}\b")


def extract(text: str) -> dict:
    """Pull structured facts out of (already masked) complaint text."""
    amts = extract_amounts(text)
    days = [int(n) * {"day": 1, "week": 7, "month": 30}[u.lower()] for n, u in _DAYS.findall(text)]
    return {"products": [k for k, p in _PRODUCTS.items() if re.search(p, text, re.I)], "amount": max(amts) if amts else None,
            "references": _REF.findall(text)[:5], "days_mentioned": max(days) if days else None,
            "unauthorised_indicator": bool(_UNAUTH.search(text) or _SHARED.search(text)), "vulnerable_indicator": bool(_VULN.search(text))}


def missing_information(text: str, category: str | None, facts: dict) -> list[str]:
    """Facts an investigator will need but the complaint does not give."""
    out = []
    money = category in {"UPI Payments", "Fund Transfers", "Unauthorised Transactions", "ATM Services", "Charges & Fees"}
    if money and facts["amount"] is None:
        out.append("transaction amount")
    if money and not facts["references"]:
        out.append("transaction reference (UTR/RRN)")
    if money and not re.search(r"\d{1,2}[-/ ](?:\d{1,2}|[A-Za-z]{3})|today|yesterday|this morning", text):
        out.append("transaction date")
    if category == "Unauthorised Transactions" and not re.search(r"(?i)report|block|informed|called", text):
        out.append("when the customer first reported the transaction to the bank")
    return out
