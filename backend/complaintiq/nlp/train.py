"""Train and compare classifiers. Results are written to artifacts/, never typed by hand.

  python -m complaintiq.nlp.train synthetic [--no-transformer]
  python -m complaintiq.nlp.train cfpb [--no-transformer]
  python -m complaintiq.nlp.train sentiment
"""
import hashlib
import json
import sys
import time
import warnings

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score, precision_recall_fscore_support

from ..config import ROOT, get_settings
from ..data import cfpb
from ..taxonomy import CATEGORIES, issue_category
from .classifier import TransformerClassifier, make_tfidf_lr, make_tfidf_svm, to_category_proba
from .embeddings import ensure_minilm, get_embedder, minilm_dir

warnings.filterwarnings("ignore", category=FutureWarning)


def split_synthetic(df: pd.DataFrame):
    """Split by phrasing (assigned in data/phrases.py), so test wording is never seen in training."""
    return tuple(df[df["split"] == k] for k in ("train", "validation", "test"))


def grouped_cv(df: pd.DataFrame, factories: dict, folds: int = 4) -> dict:
    """Rotate the held-out phrasings so the estimate does not depend on a single split."""
    df = df[df["phrase_id"] >= 0].sample(min(24000, len(df)), random_state=0)
    out = {k: [] for k in factories}
    for f in range(folds):
        held = df["phrase_id"].isin([f, f + folds])
        for k, make in factories.items():
            m = make().fit(df[~held]["complaint_text"].tolist(), df[~held]["issue"].tolist())
            p = m.predict_proba(df[held]["complaint_text"].tolist())
            out[k].append((f1_score(df[held]["issue"], np.array(m.classes_)[p.argmax(1)], average="macro"),
                           f1_score(df[held]["category"], np.array(CATEGORIES)[to_category_proba(p, list(m.classes_)).argmax(1)], average="macro")))
    return {k: {"issue_macro_f1_mean": round(float(np.mean([a for a, _ in v])), 4), "issue_macro_f1_sd": round(float(np.std([a for a, _ in v])), 4),
                "category_macro_f1_mean": round(float(np.mean([b for _, b in v])), 4), "category_macro_f1_sd": round(float(np.std([b for _, b in v])), 4)} for k, v in out.items()}


def metrics(y, pred) -> dict:
    p, r, f, _ = precision_recall_fscore_support(y, pred, average="macro", zero_division=0)
    return {"accuracy": round(accuracy_score(y, pred), 4), "macro_precision": round(p, 4), "macro_recall": round(r, 4), "macro_f1": round(f, 4),
            "weighted_f1": round(f1_score(y, pred, average="weighted", zero_division=0), 4)}


def ece(conf: np.ndarray, ok: np.ndarray, bins: int = 10) -> float:
    """Expected calibration error."""
    b = np.clip((conf * bins).astype(int), 0, bins - 1)
    return round(float(sum(abs(conf[b == k].mean() - ok[b == k].mean()) * (b == k).mean() for k in range(bins) if (b == k).any())), 4)


class EmbeddingLR:
    """Frozen sentence embeddings with logistic regression."""

    def fit(self, x, y):
        from sklearn.linear_model import LogisticRegression
        self.lr = LogisticRegression(C=10, class_weight="balanced", max_iter=300).fit(get_embedder().encode(list(x)), y)
        self.classes_ = self.lr.classes_
        return self

    def predict_proba(self, x):
        return self.lr.predict_proba(get_embedder().encode(list(x)))


class ZeroShot:
    """No training: nearest taxonomy label in embedding space. A free stand-in for zero-shot LLM classification."""

    def fit(self, x, y):
        self.classes_ = np.array(sorted(set(y)))
        self.v = get_embedder().encode([str(c) for c in self.classes_])
        return self

    def predict_proba(self, x):
        z = np.exp(12 * get_embedder().encode(list(x)) @ self.v.T)
        return z / z.sum(1, keepdims=True)


def _gold():
    p = ROOT / "tests" / "gold_complaints.json"
    return json.loads(p.read_text()) if p.exists() else []


def _run(models, tr, va, te, label, cat_fn=None):
    """Fit and score each model. cat_fn maps issue probabilities to category predictions."""
    res, gold = {}, _gold() if cat_fn else []
    # Finished models are cached, keyed on data and settings, so an interrupted run resumes
    key = hashlib.sha256("|".join([label, *tr["complaint_text"], *va["complaint_text"], *te["complaint_text"], json.dumps(gold)]).encode()).hexdigest()[:12]
    cache = get_settings().models_dir / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    for name, (factory, cap) in models.items():
        done = cache / f"{key}_{name}_{cap}.json"
        if done.exists():
            res[name] = json.loads(done.read_text())
            print(f"{name:18s} from cache", flush=True)
            continue
        t0 = time.time()
        sub = tr if not cap or len(tr) <= cap else tr.sample(cap, random_state=0)
        m = factory().fit(sub["complaint_text"].tolist(), sub[label].tolist())
        fit_s, cl = time.time() - t0, None
        cl = np.array(list(m.classes_))
        r = {"train_rows": len(sub), "fit_seconds": round(fit_s, 1)}
        for split, d in (("validation", va), ("test", te)):
            t0 = time.time()
            p = m.predict_proba(d["complaint_text"].tolist())
            ms = 1000 * (time.time() - t0) / len(d)
            pred = cl[p.argmax(1)]
            r[split] = {label: metrics(d[label], pred)}
            if cat_fn:
                cp = cat_fn(p, list(cl))
                cpred = np.array(CATEGORIES)[cp.argmax(1)]
                r[split]["category"] = metrics(d["category"], cpred)
                conf, ok, r_cat = cp.max(1), cpred == d["category"].to_numpy(), cpred
            else:
                conf, ok, r_cat = p.max(1), pred == d[label].to_numpy(), pred
        r["inference_ms_per_text"] = round(ms, 3)
        r["ece_test"] = ece(conf, ok)
        r["review_curve"] = [{"threshold": t, "auto_share": round(float((conf >= t).mean()), 4),
                              "auto_accuracy": round(float(ok[conf >= t].mean()), 4) if (conf >= t).any() else None} for t in (0, .4, .5, .6, .7, .8, .9)]
        tgt = te["category"] if cat_fn else te[label]
        labs = CATEGORIES if cat_fn else sorted(tgt.unique())
        rep = classification_report(tgt, r_cat, labels=labs, output_dict=True, zero_division=0)
        r["per_category"] = {k: {a: round(b, 4) for a, b in rep[k].items()} for k in labs}
        r["confusion"] = {"labels": labs, "matrix": confusion_matrix(tgt, r_cat, labels=labs).tolist()}
        if gold:
            p = m.predict_proba([g["text"] for g in gold])
            pi, pc = cl[p.argmax(1)], np.array(CATEGORIES)[cat_fn(p, list(cl)).argmax(1)]
            r["gold"] = {"n": len(gold), "issue_accuracy": round(float(np.mean([a == g["issue"] for a, g in zip(pi, gold)])), 4),
                         "category_accuracy": round(float(np.mean([a == issue_category(g["issue"]) for a, g in zip(pc, gold)])), 4),
                         "category_macro_f1": round(f1_score([issue_category(g["issue"]) for g in gold], pc, average="macro", zero_division=0), 4)}
        res[name] = r
        done.write_text(json.dumps(r))
        print(f"{name:18s} fit {fit_s:6.1f}s", {k: v["macro_f1"] for k, v in r["test"].items()}, "gold", r.get("gold"), flush=True)
    return res


def _zoo(transformer: bool, epochs: int, cap: int, max_len: int, emb_cap: int):
    zoo = {"tfidf_lr": (make_tfidf_lr, None), "tfidf_svm": (make_tfidf_svm, None)}
    if ensure_minilm():
        zoo |= {"zero_shot_embed": (ZeroShot, None), "minilm_frozen_lr": (EmbeddingLR, emb_cap)}
        if transformer:
            class Tuned(TransformerClassifier):
                def fit(self, x, y):
                    return super().fit(x, y, epochs=epochs)
            zoo["minilm_finetuned"] = (lambda: Tuned(minilm_dir(), max_len=max_len), cap)
    return zoo


def fit_production(df: pd.DataFrame, name: str):
    """Fit one model on all phrasings and save it."""
    s = get_settings()
    s.models_dir.mkdir(exist_ok=True)
    if name == "minilm_finetuned":
        d = df.sample(min(16000, len(df)), random_state=1)
        m = TransformerClassifier(minilm_dir(), max_len=80).fit(d["complaint_text"].tolist(), d["issue"].tolist(), epochs=3)
        m.save(s.models_dir / "issue_minilm")
    else:
        m = {"tfidf_lr": make_tfidf_lr, "tfidf_svm": make_tfidf_svm}[name]().fit(df["complaint_text"].tolist(), df["issue"].tolist())
        joblib.dump(m, s.models_dir / f"issue_{name}.joblib", compress=3)
    return m


LLM_NOTE = "Not run: no LLM provider was configured in the build environment. Set CIQ_LLM_PROVIDER and run scripts/eval_llm.py to fill this in."


def train_synthetic(transformer: bool = True) -> dict:
    s = get_settings()
    df = pd.read_parquet(s.data_dir / "processed" / "synthetic_in.parquet")
    tr, va, te = split_synthetic(df)
    res = _run(_zoo(transformer, 3, 12000, 80, 12000), tr, va, te, "issue", to_category_proba)
    # Select on validation only; the test split and gold set are never used for selection
    cand = [k for k in res if k in {"tfidf_lr", "tfidf_svm", "minilm_finetuned"}]
    best = max(cand, key=lambda k: res[k]["validation"]["issue"]["macro_f1"])
    # Refit the winner on every phrasing for production; the hand-written gold set is its independent check
    final = fit_production(df, best)
    gold = _gold()
    gp = final.predict_proba([g["text"] for g in gold])
    gi, gc = np.array(list(final.classes_))[gp.argmax(1)], np.array(CATEGORIES)[to_category_proba(gp, list(final.classes_)).argmax(1)]
    prod_gold = {"n": len(gold), "issue_accuracy": round(float(np.mean([a == g["issue"] for a, g in zip(gi, gold)])), 4),
                 "category_accuracy": round(float(np.mean([a == issue_category(g["issue"]) for a, g in zip(gc, gold)])), 4),
                 "errors": [{"id": g["id"], "expected": g["issue"], "predicted": str(a)} for a, g in zip(gi, gold) if a != g["issue"]]}
    print("production refit gold", prod_gold["issue_accuracy"], prod_gold["category_accuracy"], flush=True)
    (s.models_dir / "production.json").write_text(json.dumps({"model": best, "selected_on": "validation issue macro-F1", "version": "1.0"}))
    out = {"dataset": "synthetic_in", "data_type": "SYNTHETIC", "split": "by phrasing: train wording never appears in validation or test",
           "rows": {"train": len(tr), "validation": len(va), "test": len(te)}, "selected": best, "production_refit_gold": prod_gold,
           "grouped_cv": grouped_cv(df, {"tfidf_lr": make_tfidf_lr, "tfidf_svm": make_tfidf_svm}), "models": res, "llm": LLM_NOTE}
    s.artifacts_dir.mkdir(exist_ok=True)
    (s.artifacts_dir / "classification_synthetic.json").write_text(json.dumps(out, indent=1))
    return out


def train_cfpb(transformer: bool = True) -> dict | None:
    s, df = get_settings(), cfpb.download()
    if df is None:
        return None
    df = df.sort_values("submitted_at").reset_index(drop=True)  # temporal split: train on the past, test on the future
    a, b = int(len(df) * .7), int(len(df) * .8)
    tr, va, te = df[:a], df[a:b], df[b:]
    res = _run(_zoo(transformer, 2, 8000, 128, 8000), tr, va.sample(3000, random_state=0), te.sample(6000, random_state=0), "category")
    out = {"dataset": "cfpb_us", "data_type": "REAL PUBLIC", "split": "temporal 70/10/20 by date received; 6,000 test rows sampled",
           "rows": {"train": len(tr), "validation": 3000, "test": 6000}, "models": res, "llm": LLM_NOTE}
    (s.artifacts_dir / "classification_cfpb.json").write_text(json.dumps(out, indent=1))
    return out


def eval_sentiment() -> dict:
    """Compare raw VADER, the hybrid lexicon and a supervised model on tone phrases the supervised model never saw."""
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    from .sentiment import analyse
    s = get_settings()
    df = pd.read_parquet(s.data_dir / "processed" / "synthetic_in.parquet")
    m = {"angry": "negative", "frustrated": "negative", "worried": "negative", "neutral": "neutral", "polite": "positive"}
    df["y"] = df["true_tone"].map(m)
    tr, te = df[df.tone_id <= 2], df[df.tone_id >= 3].sample(6000, random_state=0)
    v = SentimentIntensityAnalyzer()

    def raw(t):
        c = v.polarity_scores(t)["compound"]
        return "negative" if c <= -.05 else "positive" if c >= .05 else "neutral"
    sup = make_tfidf_lr(1.0).fit(tr["complaint_text"].tolist(), tr["y"].tolist())
    gold = _gold()
    preds = {"vader_raw": lambda x: [raw(t) for t in x], "hybrid_lexicon": lambda x: [analyse(t)["sentiment"] for t in x], "tfidf_lr_supervised": lambda x: list(sup.predict(x))}
    out = {"dataset": "synthetic_in", "data_type": "SYNTHETIC", "note": "Labels come from the generator's tone, on tone phrases unseen by the supervised model.", "models": {}}
    for k, f in preds.items():
        p, gp = f(te["complaint_text"].tolist()), f([g["text"] for g in gold])
        rep = classification_report(te["y"], p, output_dict=True, zero_division=0)
        out["models"][k] = metrics(te["y"], p) | {"per_class": {c: {a: round(b, 4) for a, b in rep[c].items()} for c in ("negative", "neutral", "positive")},
                                                  "confusion": {"labels": ["negative", "neutral", "positive"], "matrix": confusion_matrix(te["y"], p, labels=["negative", "neutral", "positive"]).tolist()},
                                                  "gold": metrics([g["sentiment"] for g in gold], gp)}
    an = [analyse(t) for t in te["complaint_text"]]
    tone = te["true_tone"].to_numpy()

    def det(flag, truth):
        p, r, f, _ = precision_recall_fscore_support(truth, flag, average="binary", zero_division=0)
        return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}
    out["emotion_detection"] = {"anger": det([a["anger"] >= .5 for a in an], tone == "angry"), "frustration": det([a["frustration"] >= .5 for a in an], tone == "frustrated"),
                                "repeat_language": det([a["repeat_language"] for a in an], te["is_repeat"].to_numpy())}
    (s.artifacts_dir / "sentiment.json").write_text(json.dumps(out, indent=1))
    for k, r in out["models"].items():
        print(k, r["macro_f1"], "gold", r["gold"])
    print(out["emotion_detection"])
    return out


if __name__ == "__main__":
    tf = "--no-transformer" not in sys.argv
    {"synthetic": lambda: train_synthetic(tf), "cfpb": lambda: train_cfpb(tf), "sentiment": eval_sentiment}[sys.argv[1]]()
