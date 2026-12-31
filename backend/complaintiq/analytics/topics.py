"""Topic modelling with NMF on TF-IDF, scored by NPMI coherence."""
import numpy as np
import pandas as pd
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer

from ..nlp.preprocess import normalise
from .rootcause import _STOP

# Greetings, emotion and filler words describe tone, not the banking topic. Tone is measured by nlp/sentiment.py
_TONE = set("""daylight robbery screenshot screenshots attached helping fed itself response mistake says shows never ombudsman resolved times gone someone sir madam dear team manager respected hello please kindly needful request requesting regards thank thanks help advise next step lawyer police tired frustrated furious disgusted pathetic nonsense worst ever
absolutely ridiculous shameful unacceptable annoying cheating worried scared tense hard earned poor really very nothing moves people running pillar post enough following had what how why does did through tomorrow today
emergency urgent immediately hospital fees treatment sending send complaint complained complain reminder again same issue problem still yet waiting since days day week month reference number branch""".split())


def npmi(words: list[list[str]], binary, vocab: dict) -> float:
    n, sc = binary.shape[0], []
    for ws in words:
        ix = [vocab[w] for w in ws]
        sub = binary[:, ix].toarray() > 0
        p = sub.mean(0)
        for i in range(len(ix)):
            for j in range(i):
                pij = (sub[:, i] & sub[:, j]).mean()
                sc.append(-1.0 if pij == 0 else np.log(pij / (p[i] * p[j])) / -np.log(pij) if pij < 1 else 1.0)
    return float(np.mean(sc)) if n else 0.0


def model(df: pd.DataFrame, ks=(12, 16, 20, 24), sample: int = 12000, seed: int = 0) -> dict:
    d = df.sample(min(sample, len(df)), random_state=seed)
    tv = TfidfVectorizer(preprocessor=normalise, stop_words=list(_STOP | _TONE), min_df=min(10, max(1, len(d) // 200)), max_df=.4, max_features=6000, token_pattern=r"(?u)\b[a-z]{3,}\b")
    x = tv.fit_transform(d["text"])
    names, best, tried = tv.get_feature_names_out(), None, []
    for k in ks:
        if k >= min(x.shape):
            continue
        m = NMF(k, init="nndsvd", random_state=seed, max_iter=250)
        w = m.fit_transform(x)
        words = [[str(names[i]) for i in np.argsort(-c)[:8]] for c in m.components_]
        co = npmi(words, x, tv.vocabulary_)
        tried.append({"k": k, "npmi": round(co, 4)})
        if best is None or co > best[0]:
            best = (co, w, words)
    co, w, words = best
    dom, end = w.argmax(1), d.submitted_at.max()
    rec = (d.submitted_at > end - pd.Timedelta(days=60)).to_numpy()
    topics = []
    for t, ws in enumerate(words):
        m = dom == t
        if m.any():
            topics.append({"topic": t + 1, "words": ws, "share": round(float(m.mean()), 4), "recent_share": round(float((m & rec).sum() / max(rec.sum(), 1)), 4),
                           "top_category": str(d["category"][m].mode().iloc[0])})
    return {"topics": sorted(topics, key=lambda x: -x["share"]), "coherence_npmi": round(co, 4), "candidates": tried, "documents": len(d)}
