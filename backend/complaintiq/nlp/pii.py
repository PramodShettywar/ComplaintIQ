"""PII detection and masking for Indian banking text. Runs before anything is stored, embedded or sent to an LLM."""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Finding:
    kind: str
    start: int
    end: int


_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],[4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],[8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],[9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]


def verhoeff_ok(num: str) -> bool:
    """Aadhaar checksum."""
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def luhn_ok(num: str) -> bool:
    """Payment card checksum."""
    t = 0
    for i, ch in enumerate(reversed(num)):
        d = int(ch)
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        t += d
    return t % 10 == 0


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


# Order matters: more specific patterns first; overlapping later matches are dropped.
_PATTERNS: list[tuple[str, re.Pattern, "callable | None"]] = [
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)+\b"), None),
    ("UPI_ID", re.compile(r"\b[\w.-]{2,}@[a-zA-Z][a-zA-Z0-9]{1,}\b"), None),
    ("SECRET", re.compile(r"(?i)\b(?:otp|cvv2?|m?pin|passcode|password)\b\s*(?:number|no\.?|code)?\s*(?:is|was|:|=|-)?\s*((?=\S*\d)\S{3,16})"), None),
    ("CARD", re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), lambda m: luhn_ok(_digits(m))),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}\b"), lambda m: verhoeff_ok(_digits(m))),
    ("AADHAAR", re.compile(r"(?i)\b(?:aadhaar|aadhar|adhar|uid)\b\D{0,20}(\d{4}[ -]?\d{4}[ -]?\d{4})\b"), None),
    ("PAN", re.compile(r"(?i)\b[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z]\b"), None),
    ("PASSPORT", re.compile(r"(?i)\bpassport\b\D{0,15}\b([A-Z]\d{7})\b"), None),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?!\d)"), None),
    ("ACCOUNT", re.compile(r"(?i)\b(?:a/?c|acc(?:oun)?t)\b[^\d\n]{0,20}(\d(?:[ -]?\d){8,17})\b"), None),
    ("ACCOUNT", re.compile(r"(?<![\dA-Za-z])\d{11,18}(?![\dA-Za-z])"), None),
    ("DOB", re.compile(r"(?i)\b(?:dob|date of birth|born on)\b\W{0,5}(\d{1,2}[-/ .]\w{2,9}[-/ .]\d{2,4})"), None),
]


_REFERENCE = re.compile(r"(?i)\b(?:utr|rrn|ref(?:erence)?|txn|transaction)\b[^\d\n]{0,12}$")


def detect(text: str) -> list[Finding]:
    out: list[Finding] = []
    for kind, pat, check in _PATTERNS:
        for m in pat.finditer(text):
            g = 1 if pat.groups else 0
            a, b = m.span(g)
            if check and not check(m.group(g)):
                continue
            if kind == "ACCOUNT" and not g and _REFERENCE.search(text[max(0, a - 30):a]):
                continue  # payment references are needed to investigate and do not identify the customer
            if any(a < f.end and b > f.start for f in out):
                continue
            out.append(Finding(kind, a, b))
    return sorted(out, key=lambda f: f.start)


def mask(text: str) -> tuple[str, dict[str, int]]:
    """Replace each finding with [KIND]. Returns the masked text and counts per kind, never the raw values."""
    counts: dict[str, int] = {}
    parts, pos = [], 0
    for f in detect(text):
        parts += [text[pos:f.start], f"[{f.kind}]"]
        pos = f.end
        counts[f.kind] = counts.get(f.kind, 0) + 1
    return "".join(parts) + text[pos:], counts
