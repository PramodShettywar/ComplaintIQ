"""Knowledge base loading and hybrid retrieval (BM25 + embeddings), aware of category and effective dates."""
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from functools import lru_cache

import numpy as np
import yaml

from ..config import get_settings
from ..nlp.embeddings import get_embedder

_TOK = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of to and or in on for is are be by with from at as it its this that my i me not was were has have had but if can do no any after before".split())


def tokens(t: str) -> list[str]:
    out = []
    for w in _TOK.findall(t.lower()):
        if w not in _STOP:
            out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


@dataclass
class Chunk:
    doc: dict
    section: str
    text: str
    toks: Counter = field(default_factory=Counter)

    @property
    def chunk_id(self) -> str:
        return f"{self.doc['id']}#{re.sub(r'[^a-z0-9]+', '-', self.section.lower()).strip('-')}"


def _date(v) -> date | None:
    return v if isinstance(v, date) else date.fromisoformat(v) if v else None


def load_documents() -> list[tuple[dict, str]]:
    docs = []
    for p in sorted(get_settings().kb_dir.rglob("*.md")):
        raw = p.read_text()
        if not raw.startswith("---"):
            continue
        _, head, body = raw.split("---", 2)
        meta = yaml.safe_load(head)
        for k in ("effective_from", "effective_to"):
            meta[k] = _date(meta.get(k))
        docs.append((meta, body.strip()))
    return docs


class KnowledgeIndex:
    def __init__(self):
        self.documents = load_documents()
        self.chunks: list[Chunk] = []
        for meta, body in self.documents:
            if meta.get("status") != "approved":  # only approved sources can be cited
                continue
            for sec in re.split(r"(?m)^## ", body):
                if sec.strip():
                    title, _, text = sec.partition("\n")
                    if title.strip() == "Verification status":  # about the document itself, not guidance
                        continue
                    c = Chunk(meta, title.strip(), text.strip())
                    c.toks = Counter(tokens(f"{meta['title']} {title} {title} {text}"))
                    self.chunks.append(c)
        self.df = Counter(t for c in self.chunks for t in c.toks)
        self.avg = np.mean([sum(c.toks.values()) for c in self.chunks])
        self.emb = get_embedder().encode([f"{c.doc['title']}. {c.section}. {c.text}" for c in self.chunks], max_len=256)

    def _bm25(self, q: list[str]) -> np.ndarray:
        n, s = len(self.chunks), np.zeros(len(self.chunks))
        for i, c in enumerate(self.chunks):
            ln = sum(c.toks.values())
            for t in set(q):
                f = c.toks.get(t, 0)
                if f:
                    s[i] += math.log(1 + (n - self.df[t] + .5) / (self.df[t] + .5)) * f * 2.2 / (f + 1.2 * (.25 + .75 * ln / self.avg))
        return s

    def search(self, query: str, k: int = 5, category: str | None = None, on: date | None = None, authority: str | None = None, issue: str | None = None) -> list[dict]:
        """Ranked chunks. `on` drops rules that were not in force that day; `issue` keeps only sections approved for that issue."""
        b = self._bm25(tokens(query))
        dense = self.emb @ get_embedder().encode([query], max_len=256)[0]
        score = .5 * b / max(b.max(), 1e-9) + .5 * np.clip(dense, 0, 1)
        out = []
        for i in np.argsort(-score):
            c = self.chunks[i]
            m, sc = c.doc, float(score[i])
            if authority and m["authority"] != authority:
                continue
            if issue and issue not in (m.get("applies_to") or {}).get(c.section, []):
                continue
            if on and ((m["effective_from"] and on < m["effective_from"]) or (m["effective_to"] and on > m["effective_to"])):
                continue
            if category:
                cats = m.get("categories") or ["all"]
                sc += .25 if category in cats else 0 if "all" in cats else -.25
            out.append((sc, dense[i], c))
        out.sort(key=lambda x: -x[0])
        return [{"chunk_id": c.chunk_id, "document_id": c.doc["id"], "title": c.doc["title"], "section": c.section, "text": c.text, "authority": c.doc["authority"], "source_url": c.doc["source_url"],
                 "reference": c.doc.get("reference"), "verification": c.doc.get("verification", "internal"), "effective_from": str(c.doc["effective_from"] or ""), "effective_to": str(c.doc["effective_to"] or ""),
                 "score": round(sc, 4), "similarity": round(float(d), 4)} for sc, d, c in out[:k]]


@lru_cache
def get_index() -> KnowledgeIndex:
    return KnowledgeIndex()
