"""Resolution-time prediction (features known at submission) with SHAP explanations."""
import json

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score, roc_auc_score

from ..config import get_settings
from ..priority import breach_probability, sla_hours

CAT = ["category", "issue", "channel", "priority", "urgency", "sentiment"]
NUM = ["amount_log", "dow", "month_start", "is_repeat", "dissatisfaction", "priority_score", "backlog"]


def features(df: pd.DataFrame, levels: dict[str, list[str]], backlog: pd.Series | None = None) -> pd.DataFrame:
    x = pd.DataFrame(index=df.index)
    for c in CAT:
        x[c] = pd.Categorical(df[c], categories=levels[c]).codes.astype(float)
        x.loc[x[c] < 0, c] = np.nan
    x["amount_log"] = np.log1p(df["amount"].astype(float))
    x["dow"], x["month_start"] = df.submitted_at.dt.day_of_week, (df.submitted_at.dt.day <= 5).astype(int)
    x["is_repeat"], x["dissatisfaction"], x["priority_score"] = df.is_repeat.astype(int), df.dissatisfaction, df.priority_score
    x["backlog"] = backlog if backlog is not None else np.nan
    return x[CAT + NUM].astype(float)


def open_backlog(df: pd.DataFrame, end: pd.Timestamp) -> pd.Series:
    """Number of cases open at the moment each complaint arrived."""
    sub, res = np.sort(df.submitted_at.to_numpy()), np.sort(df.resolved_at.dropna().to_numpy())
    t = df.submitted_at.to_numpy()
    return pd.Series(np.searchsorted(sub, t) - np.searchsorted(res, t), index=df.index)


def train(df: pd.DataFrame, end: pd.Timestamp) -> dict:
    """Temporal split. Cases from the last 120 days are excluded because long ones there are still open (censoring bias)."""
    s = get_settings()
    bl = open_backlog(df, end)
    d = df[df.resolution_hours.notna() & (df.submitted_at < end - pd.Timedelta(days=120))].sort_values("submitted_at")
    levels = {c: sorted(df[c].dropna().unique()) for c in CAT}
    cut = int(len(d) * .8)
    tr, te = d[:cut], d[cut:]
    y, yt = np.log(tr.resolution_hours), te.resolution_hours.to_numpy()
    xtr, xte = features(tr, levels, bl[tr.index]), features(te, levels, bl[te.index])
    gb = HistGradientBoostingRegressor(max_iter=250, learning_rate=.05, max_leaf_nodes=31, min_samples_leaf=60, categorical_features=CAT, early_stopping=True, random_state=0).fit(xtr, y)
    oh = lambda f: pd.get_dummies(f.assign(**{c: pd.Categorical(f[c], categories=range(len(levels[c]))) for c in CAT}), columns=CAT).fillna(0).astype(float)  # noqa: E731
    ri = Ridge(1.0).fit(oh(xtr), y)
    med = tr.groupby("priority").resolution_hours.median()
    preds = {"global_median": np.full(len(te), tr.resolution_hours.median()), "priority_median": te.priority.map(med).to_numpy(), "ridge": np.exp(ri.predict(oh(xte))), "hist_gradient_boosting": np.exp(gb.predict(xte))}
    sla = np.array([sla_hours(c, p) for c, p in zip(te.category, te.priority)])
    br = yt > sla
    sc = {k: {"mae_hours": round(mean_absolute_error(yt, p), 2), "median_ae_hours": round(float(np.median(np.abs(yt - p))), 2), "r2_log": round(r2_score(np.log(yt), np.log(p)), 4),
              "sla_breach_auc": round(roc_auc_score(br, p / sla), 4)} for k, p in preds.items()}
    sig = float(np.std(np.log(yt) - np.log(preds["hist_gradient_boosting"])))
    import shap
    smp = xte.sample(min(1500, len(xte)), random_state=0)
    sv = np.abs(shap.TreeExplainer(gb).shap_values(smp)).mean(0)
    imp = sorted(({"feature": f, "mean_abs_shap": round(float(v), 4)} for f, v in zip(xte.columns, sv)), key=lambda z: -z["mean_abs_shap"])
    joblib.dump({"model": gb, "levels": levels, "sigma": sig}, s.models_dir / "resolution.joblib")
    out = {"rows": {"train": len(tr), "test": len(te)}, "split": "temporal 80/20", "scores": sc, "selected": "hist_gradient_boosting", "residual_sigma_log": round(sig, 4), "shap_importance": imp, "actual_breach_rate_test": round(float(br.mean()), 4)}
    (s.artifacts_dir / "resolution_time.json").write_text(json.dumps(out, indent=1))
    return out


_m = None


def predict(df: pd.DataFrame, backlog: float | None = None) -> np.ndarray | None:
    """Median predicted resolution hours, or None when no model is trained."""
    global _m
    p = get_settings().models_dir / "resolution.joblib"
    if not p.exists():
        return None
    if _m is None or _m[0] != p.stat().st_mtime:
        _m = (p.stat().st_mtime, joblib.load(p))
    b = _m[1]
    return np.exp(b["model"].predict(features(df, b["levels"], pd.Series(backlog, index=df.index, dtype=float))))


def sigma() -> float:
    return _m[1]["sigma"] if _m else .6


__all__ = ["train", "predict", "sigma", "breach_probability", "open_backlog"]
