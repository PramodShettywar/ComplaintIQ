"""Duplicate and repeat complaint detection using embeddings."""
import numpy as np
import pandas as pd


def same_customer(df: pd.DataFrame, emb: np.ndarray, threshold: float = .55, window_days: int = 45) -> dict[str, tuple[str, float]]:
    """Link a complaint to an earlier one by the SAME customer about a similar matter."""
    out, ids, when = {}, df["id"].to_numpy(), df["submitted_at"].to_numpy()
    for _, ix in df.reset_index(drop=True).groupby("customer_id").indices.items():
        if len(ix) < 2:
            continue
        ix = ix[np.argsort(when[ix])]
        sim = emb[ix] @ emb[ix].T
        for j in range(1, len(ix)):
            gap = (when[ix[j]] - when[ix[:j]]) / np.timedelta64(1, "D")
            s = np.where(gap <= window_days, sim[j, :j], -1)
            k = int(s.argmax())
            if s[k] >= threshold:
                out[ids[ix[j]]] = (ids[ix[k]], round(float(s[k]), 3))
    return out


def evaluate(df: pd.DataFrame, emb: np.ndarray, truth: dict[str, str]) -> dict:
    """Tune the threshold on customers in the first half, report on the second half."""
    cust = df["customer_id"].fillna("").to_numpy()
    half = np.array([hash_id(c) % 2 == 0 for c in cust])
    res = {}

    def sc(mask, t):
        got = same_customer(df[mask], emb[mask], t)
        ids = set(df["id"][mask])
        tr = {k for k in truth if k in ids}
        tp = len(tr & set(got))
        p, r = tp / max(len(got), 1), tp / max(len(tr), 1)
        return {"threshold": t, "precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / max(p + r, 1e-9), 4), "true_repeats": len(tr), "flagged": len(got)}
    res["tuning"] = [sc(half, round(t, 2)) for t in np.arange(.3, .8, .05)]
    best = max(res["tuning"], key=lambda x: x["f1"])["threshold"]
    return res | {"selected_threshold": best, "test": sc(~half, best), "note": "Truth = repeat complaints injected by the synthetic generator."}


def hash_id(s: str) -> int:
    return sum(ord(c) * (i + 1) for i, c in enumerate(s))
