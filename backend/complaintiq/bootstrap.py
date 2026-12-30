"""One command that prepares everything: data, models, database, clusters and analytics.

  python -m complaintiq.bootstrap                full build (50k synthetic + 10k CFPB)
  python -m complaintiq.bootstrap --rows 4000    small build for tests or a quick look
  python -m complaintiq.bootstrap --if-empty     do nothing when the database already has data (used by Docker)
"""
import argparse
import json
import logging
import time

import numpy as np
import pandas as pd

from . import store, vectors
from .analytics import duplicates, resolution, rootcause, timeseries, topics
from .config import get_settings
from .data import cfpb, synthetic
from .db import Cluster, init_db, session
from .nlp.embeddings import ensure_minilm, fit_lsa, get_embedder

log = logging.getLogger("bootstrap")


def _write(name: str, obj: dict) -> None:
    d = get_settings().artifacts_dir
    d.mkdir(exist_ok=True)
    (d / name).write_text(json.dumps(obj, indent=1, default=str))


def ensure_model(df: pd.DataFrame, train: bool) -> None:
    """Use the trained model if present; otherwise fit the fast TF-IDF baseline so the app always works."""
    from .nlp.train import fit_production, train_synthetic
    s = get_settings()
    if train:
        train_synthetic(True)
    elif not (s.models_dir / "production.json").exists():
        name = "minilm_finetuned" if ensure_minilm() and len(df) >= 20000 else "tfidf_lr"
        log.info("fitting production classifier: %s", name)
        fit_production(df, name)
        (s.models_dir / "production.json").write_text(json.dumps({"model": name, "selected_on": "see artifacts/classification_synthetic.json", "version": "1.0"}))


def analyse(df: pd.DataFrame, emb: np.ndarray, truth: dict[str, str]) -> None:
    """Compute and store all batch analytics. df = operational rows with text, aligned with emb."""
    end = pd.Timestamp(df.submitted_at.max())
    gt = json.loads((get_settings().artifacts_dir / "synthetic_ground_truth.json").read_text())
    log.info("clustering")
    lab, infos, ev = rootcause.cluster(df, emb)
    with session() as s:
        s.query(Cluster).delete()
        s.add_all(Cluster(**i) for i in infos)
        s.commit()
    cents = {i["id"]: emb[lab == i["id"]].mean(0) for i in infos}
    vectors.save_centroids({k: v / np.linalg.norm(v) for k, v in cents.items()}, {i["id"]: i["category"] for i in infos})
    _write("clustering.json", ev)
    log.info("duplicates")
    du = duplicates.evaluate(df, emb, truth)
    links = duplicates.same_customer(df, emb, du["selected_threshold"])
    _write("duplicates.json", du)
    store.set_columns([{"id": i, "cluster_id": int(c) if c > 0 else None, "duplicate_of": links.get(i, (None,))[0]} for i, c in zip(df["id"], lab)])
    log.info("topics, trends and forecasts")
    tp = topics.model(df)
    em = {"items": rootcause.emerging(df, end), "ground_truth": gt["emerging"]["issue"]}
    an = timeseries.anomalies(df, end)
    ae = timeseries.evaluate_anomalies(an, gt["incidents"])
    store.save_result("topics", tp)
    store.save_result("emerging", em)
    store.save_result("anomalies", {"items": an, "evaluation": ae})
    _write("topics.json", tp)
    _write("anomalies.json", ae | {"emerging_detected": em})
    try:
        fc = timeseries.forecast(timeseries.daily(df, end))
        store.save_result("forecast", fc)
        _write("forecast.json", {k: fc[k] for k in ("model", "horizon_days", "backtest")})
    except ValueError as e:
        log.warning("forecast skipped: %s", e)
    store.save_result("dissatisfaction", timeseries.dissatisfaction(df))
    log.info("resolution-time model")
    store.save_result("resolution_model", resolution.train(df, end))


def run(rows: int | None = None, cfpb_rows: int | None = None, train: bool = False) -> None:
    s, t0 = get_settings(), time.time()
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for d in (s.models_dir, s.artifacts_dir, s.data_dir / "processed"):
        d.mkdir(parents=True, exist_ok=True)
    if rows:
        s.synthetic_rows = rows
    log.info("generating %d synthetic complaints", s.synthetic_rows)
    syn = synthetic.main()
    if not ensure_minilm():
        fit_lsa(syn["complaint_text"].tolist())
    ensure_model(syn, train)
    log.info("loading the database")
    init_db(drop=True)
    print(json.dumps({"synthetic": store.ingest(syn)}))
    real = cfpb.for_ingestion(s.cfpb_rows if cfpb_rows is None else cfpb_rows, s.seed)
    if real is not None:
        print(json.dumps({"cfpb": store.ingest(real)}))
    df = store.ops_frame().copy().reset_index(drop=True)
    tx = store.texts(df["id"].tolist())
    df["text"] = df["id"].map(tx)
    log.info("embedding %d complaints", len(df))
    emb = get_embedder().encode(df["text"].tolist(), max_len=80)
    vectors.save(df["id"].to_numpy(), emb)
    vectors.get_store.cache_clear()
    truth = dict(syn.loc[syn.is_repeat, ["complaint_id", "repeat_of"]].itertuples(index=False))
    analyse(df, emb, truth)
    log.info("ready in %.0f s", time.time() - t0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    a = argparse.ArgumentParser()
    a.add_argument("--rows", type=int)
    a.add_argument("--cfpb-rows", type=int)
    a.add_argument("--train", action="store_true", help="run the full model comparison before loading")
    a.add_argument("--if-empty", action="store_true")
    o = a.parse_args()
    init_db()
    if o.if_empty and store.count():
        log.info("database already has data; nothing to do")
    else:
        run(o.rows, o.cfpb_rows, o.train)
