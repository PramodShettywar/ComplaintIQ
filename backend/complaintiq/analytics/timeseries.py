"""Volume forecasting, anomaly detection and dissatisfaction trends."""
import warnings

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge


def daily(df: pd.DataFrame, end: pd.Timestamp) -> pd.Series:
    """Daily counts. The last calendar day is dropped because it may be incomplete."""
    s = df.groupby(df.submitted_at.dt.normalize()).size()
    return s.reindex(pd.date_range(s.index.min(), end.normalize() - pd.Timedelta(days=1)), fill_value=0).astype(float)


def _seasonal_naive(y: pd.Series, h: int) -> np.ndarray:
    return np.array([y.iloc[-28 + (i % 7)::7].mean() for i in range(h)])


def _holt_winters(y: pd.Series, h: int) -> np.ndarray:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        c = _clip(y)
        return np.asarray(ExponentialSmoothing(c.to_numpy(), trend="add", damped_trend=True, seasonal="add", seasonal_periods=7).fit().forecast(h))


def _feat(ix: pd.DatetimeIndex, t0: pd.Timestamp) -> np.ndarray:
    t = np.asarray((ix - t0).days, float) / 365
    return np.column_stack([t] + [ix.day_of_week == d for d in range(6)] + [ix.day <= 5]).astype(float)


def _clip(y: pd.Series) -> pd.Series:
    """Limit past incident spikes so they do not distort the baseline."""
    med = y.rolling(28, min_periods=7, center=True).median()
    return y.clip(upper=med * 1.6)


def _ridge(y: pd.Series, h: int) -> np.ndarray:
    fut = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=h)
    return Ridge(1.0).fit(_feat(y.index, y.index[0]), _clip(y).to_numpy()).predict(_feat(fut, y.index[0]))


MODELS = {"seasonal_naive": _seasonal_naive, "holt_winters": _holt_winters, "ridge_calendar": _ridge}


def forecast(y: pd.Series, h: int = 30, folds: int = 6) -> dict:
    """Rolling-origin backtest picks the model; the 80% interval uses its real backtest errors."""
    err = {k: [] for k in MODELS}
    base = []
    for f in range(folds, 0, -1):
        cut = len(y) - f * h
        if cut < 120:
            continue
        tr, te = y[:cut], y[cut:cut + h].to_numpy()
        for k, m in MODELS.items():
            err[k].append(te - m(tr, h))
        base.append(te)
    if not base:
        raise ValueError("Not enough history: forecasting needs at least 150 days")
    tot = np.concatenate(base)
    sc = {k: {"mae": round(float(np.abs(np.concatenate(e)).mean()), 2), "wape": round(float(np.abs(np.concatenate(e)).sum() / tot.sum()), 4),
              "rmse": round(float(np.sqrt((np.concatenate(e) ** 2).mean())), 2)} for k, e in err.items()}
    best = min(sc, key=lambda k: sc[k]["mae"])
    lo, hi = np.quantile(np.concatenate(err[best]), [.1, .9])
    p = np.maximum(MODELS[best](y, h), 0)
    ix = pd.date_range(y.index[-1] + pd.Timedelta(days=1), periods=h)
    return {"model": best, "horizon_days": h, "backtest": {"folds": len(base), "scores": sc},
            "history": [{"date": d.date().isoformat(), "actual": int(v)} for d, v in y[-90:].items()],
            "forecast": [{"date": d.date().isoformat(), "forecast": round(float(v), 1), "low": round(float(max(v + lo, 0)), 1), "high": round(float(v + hi), 1)} for d, v in zip(ix, p)]}


def anomalies(df: pd.DataFrame, end: pd.Timestamp, z_min: float = 6.0, min_excess: int = 6) -> list[dict]:
    """Per-issue daily spikes against a trailing 28-day median, using only past data (usable in real time)."""
    out = []
    span = pd.date_range(df.submitted_at.min().normalize(), end.normalize())
    for (cat, issue), g in df.groupby(["category", "issue"]):
        y = g.groupby(g.submitted_at.dt.normalize()).size().reindex(span, fill_value=0).astype(float)
        past = y.shift(1).rolling(28, min_periods=14)
        med = past.median()
        scale = np.sqrt(np.maximum(past.mean().clip(upper=med + 3), 1.0))
        z = (y - med) / scale
        for d in y.index[(z >= z_min) & (y - med >= min_excess)]:
            out.append({"date": d.date().isoformat(), "category": cat, "issue": issue, "count": int(y[d]), "expected": round(float(med[d]), 1), "z_score": round(float(z[d]), 1)})
    return sorted(out, key=lambda a: a["date"], reverse=True)


def evaluate_anomalies(found: list[dict], incidents: list[dict]) -> dict:
    truth = {(i["issue"], (pd.Timestamp(i["start"]) + pd.Timedelta(days=k)).date().isoformat()) for i in incidents for k in range(i["days"])}
    got = {(a["issue"], a["date"]) for a in found}
    tp = len(truth & got)
    p, r = tp / max(len(got), 1), tp / max(len(truth), 1)
    hit = sum(any(a["issue"] == i["issue"] and pd.Timestamp(i["start"]) <= pd.Timestamp(a["date"]) < pd.Timestamp(i["start"]) + pd.Timedelta(days=i["days"]) for a in found) for i in incidents)
    return {"incident_days": len(truth), "flagged_days": len(got), "precision": round(p, 4), "recall": round(r, 4), "f1": round(2 * p * r / max(p + r, 1e-9), 4),
            "incidents_detected": hit, "incidents_total": len(incidents), "note": "Measured against incidents injected by the synthetic generator."}


def dissatisfaction(df: pd.DataFrame) -> dict:
    """Monthly dissatisfaction index (0-100) with trend per category."""
    d = df.assign(m=df.submitted_at.dt.to_period("M"))
    mon = d.groupby("m").agg(index=("dissatisfaction", "mean"), negative=("sentiment", lambda s: (s == "negative").mean()), anger=("anger", lambda s: (s >= .5).mean()))
    cats = []
    for c, g in d.groupby("category"):
        s = g.groupby("m").dissatisfaction.mean() * 100
        cats.append({"category": c, "index": round(float(g.dissatisfaction.mean() * 100), 1), "change_last_3m": round(float(s[-3:].mean() - s[-6:-3].mean()), 2) if len(s) >= 6 else None})
    return {"monthly": [{"month": str(i), "index": round(r["index"] * 100, 1), "negative_share": round(r.negative, 4), "anger_share": round(r.anger, 4)} for i, r in mon.iterrows()],
            "by_category": sorted(cats, key=lambda x: -x["index"])}
