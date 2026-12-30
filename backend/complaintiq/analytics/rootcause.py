"""Complaint clustering, recurring issues and emerging trends.

A cluster is a DETECTED PATTERN. Causes attached to it are hypotheses from the taxonomy until a person confirms one.
"""
import numpy as np
import pandas as pd
from sklearn.cluster import MiniBatchKMeans
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.metrics import adjusted_rand_score, normalized_mutual_info_score, silhouette_score

from ..nlp.preprocess import normalise
from ..taxonomy import ISSUES

_STOP = set("num my i is the to in and a of it for on not me have has was from am but no with that this they are be by at please bank sir dear hi hello team madam account also very still since days "
            "customer branch years reference complaint kindly check look into help urgently immediately resolve need nobody service number an or as so do did your you we our even after though which been "
            "when who there their his her he she had were will would can cannot could because by i'm im same this's s t before already raising again".split())


def _terms(texts: pd.Series, labels: np.ndarray, top: int = 6) -> dict[int, list[str]]:
    """Class-based TF-IDF: words frequent in a cluster and rare elsewhere."""
    docs = pd.Series([normalise(t) for t in texts])
    groups = docs.groupby(labels).apply(lambda x: " ".join(x.head(400)))
    cv = CountVectorizer(ngram_range=(1, 2), min_df=1, stop_words=list(_STOP), token_pattern=r"(?u)\b[a-z']{3,}\b")
    m = cv.fit_transform(groups).toarray().astype(float)
    tf = m / np.maximum(m.sum(1, keepdims=True), 1)
    idf = np.log(1 + m.sum() / len(groups) / np.maximum(m.sum(0), 1))
    w, names = tf * idf, np.array(cv.get_feature_names_out())
    out = {}
    for i, g in enumerate(groups.index):
        picked: list[str] = []
        for t in names[np.argsort(-w[i])[:40]]:
            if not any(t in p or p in t for p in picked):
                picked.append(str(t))
            if len(picked) == top:
                break
        out[g] = picked
    return out


def cluster(df: pd.DataFrame, emb: np.ndarray, seed: int = 0) -> tuple[np.ndarray, list[dict], dict]:
    """K-means inside each category; K picked by silhouette. df needs id, text, category, issue, submitted_at, amount, dissatisfaction."""
    lab, infos, nid = np.full(len(df), -1), [], 1
    cats = df["category"].to_numpy()
    rng = np.random.default_rng(seed)
    end = df["submitted_at"].max()
    for cat in sorted(set(cats)):
        idx = np.nonzero(cats == cat)[0]
        if len(idx) < 40:
            continue
        x = emb[idx]
        sub = rng.choice(len(idx), min(1500, len(idx)), replace=False)
        best = None
        for k in range(3, min(11, len(idx) // 10)):
            km = MiniBatchKMeans(k, random_state=seed, n_init=4, batch_size=2048).fit(x)
            sl = silhouette_score(x[sub], km.labels_[sub]) if len(set(km.labels_[sub])) > 1 else -1
            if best is None or sl > best[0]:
                best = (sl, k, km)
        sl, k, km = best
        d = df.iloc[idx]
        terms = _terms(d["text"], km.labels_)
        for c in range(k):
            m = km.labels_ == c
            if not m.any():
                continue
            g, sims = d[m], x[m] @ (km.cluster_centers_[c] / np.linalg.norm(km.cluster_centers_[c]))
            top, shares = [], g["issue"].value_counts(normalize=True)
            for i in np.argsort(-sims):  # distinct representative complaints
                t = g["text"].iloc[i]
                if all(t[:40] != o["text"][:40] for o in top):
                    top.append({"id": g["id"].iloc[i], "text": t[:260]})
                if len(top) == 3:
                    break
            dom = shares.index[0]
            r4, p12 = int((g.submitted_at > end - pd.Timedelta(days=28)).sum()), int(((g.submitted_at <= end - pd.Timedelta(days=28)) & (g.submitted_at > end - pd.Timedelta(days=112))).sum())
            infos.append({"id": nid, "category": cat, "label": dom, "size": int(m.sum()), "detail": {
                "top_terms": terms[c], "dominant_issue": dom, "dominant_issue_share": round(float(shares.iloc[0]), 3), "representatives": top,
                "cohesion": round(float(sims.mean()), 3), "silhouette": round(float(sl), 3), "avg_dissatisfaction": round(float(g.dissatisfaction.mean()), 3),
                "total_amount": float(g.amount.sum()), "last_28_days": r4, "previous_84_days_per_28": round(p12 / 3, 1),
                "hypotheses": list(ISSUES[dom][1].causes) if dom in ISSUES else [],
                "evidence_note": "Detected pattern from text similarity. Possible causes are unconfirmed hypotheses for investigation."}})
            lab[idx[m]] = nid
            nid += 1
    ok = lab > 0
    truth, dom_of = df["issue"].to_numpy()[ok], {i["id"]: i["detail"]["dominant_issue"] for i in infos}
    ev = {"clusters": len(infos), "rows": int(ok.sum()), "adjusted_rand_index": round(adjusted_rand_score(truth, lab[ok]), 4),
          "normalised_mutual_info": round(normalized_mutual_info_score(truth, lab[ok]), 4),
          "purity": round(float(np.mean([dom_of[c] == t for c, t in zip(lab[ok], truth)])), 4),
          "mean_silhouette": round(float(np.mean([i["detail"]["silhouette"] for i in infos])), 4),
          "note": "ARI, NMI and purity compare clusters with the generator's issue labels, which the clustering never sees."}
    for i in infos:  # make repeated labels distinguishable
        if sum(j["label"] == i["label"] and j["category"] == i["category"] for j in infos) > 1:
            i["label"] = f"{i['label']} ({', '.join(i['detail']['top_terms'][:2])})"
    return lab, infos, ev


def emerging(df: pd.DataFrame, end: pd.Timestamp, recent: int = 28, base: int = 84, min_count: int = 15, z_min: float = 4.0) -> list[dict]:
    """Issues whose recent volume, as a share of all complaints, is far above their own baseline."""
    r = df[df.submitted_at > end - pd.Timedelta(days=recent)]
    b = df[(df.submitted_at <= end - pd.Timedelta(days=recent)) & (df.submitted_at > end - pd.Timedelta(days=recent + base))]
    if len(b) == 0 or len(r) == 0:
        return []
    out = []
    for (cat, issue), n in r.groupby(["category", "issue"]).size().items():
        bn = int(((b.category == cat) & (b.issue == issue)).sum())
        exp = max(bn / len(b) * len(r), .5)
        z = (n - exp) / np.sqrt(exp * (1 + len(r) / len(b)))
        if n >= min_count and z >= z_min and n / exp >= 1.4:
            out.append({"category": cat, "issue": issue, "recent_count": int(n), "expected_count": round(float(exp), 1), "growth": round(float(n / exp - 1), 3), "z_score": round(float(z), 2),
                        "hypotheses": list(ISSUES[issue][1].causes) if issue in ISSUES else [], "status": "detected_pattern"})
    return sorted(out, key=lambda x: -x["z_score"])
