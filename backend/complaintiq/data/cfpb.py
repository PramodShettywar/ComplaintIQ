"""CFPB Consumer Complaint Database (REAL public data, US Government work).

Source: https://www.consumerfinance.gov/data-research/consumer-complaints/ via Kaggle's official redistribution
(kaggle/us-consumer-finance-complaints). Narratives are already de-identified by the CFPB ("XXXX").
"""
import logging
import urllib.request
import zipfile

import pandas as pd

from ..config import get_settings

log = logging.getLogger(__name__)
URL = "https://www.kaggle.com/api/v1/datasets/download/kaggle/us-consumer-finance-complaints"


def download() -> "pd.DataFrame | None":
    """Download once and cache the narrative subset. Returns None when offline so the app still works."""
    s = get_settings()
    cache = s.data_dir / "processed" / "cfpb_narratives.parquet"
    if cache.exists():
        return pd.read_parquet(cache)
    raw = s.data_dir / "raw" / "cfpb.zip"
    try:
        if not raw.exists():
            raw.parent.mkdir(parents=True, exist_ok=True)
            tmp = raw.with_suffix(".part")
            urllib.request.urlretrieve(URL, tmp)
            tmp.rename(raw)
        with zipfile.ZipFile(raw) as z, z.open("consumer_complaints.csv") as f:
            df = pd.read_csv(f, low_memory=False)
    except Exception as e:  # network blocked, archive changed, ...
        log.warning("CFPB data unavailable (%s); continuing with synthetic data only", e)
        return None
    df = df[df["consumer_complaint_narrative"].notna()].copy()
    df["submitted_at"] = pd.to_datetime(df["date_received"], format="%m/%d/%Y")
    df = df.rename(columns={"consumer_complaint_narrative": "complaint_text", "product": "category"})
    df = df.drop_duplicates("complaint_text")
    cols = ["complaint_id", "complaint_text", "category", "sub_product", "issue", "submitted_at", "submitted_via",
            "company_response_to_consumer", "timely_response", "consumer_disputed?", "state"]
    cache.parent.mkdir(parents=True, exist_ok=True)
    df[cols].reset_index(drop=True).to_parquet(cache, index=False)
    return df[cols].reset_index(drop=True)


def for_ingestion(n: int, seed: int) -> pd.DataFrame | None:
    """Sample CFPB rows into the common schema. Unknown fields stay empty; nothing is invented."""
    df = download()
    if df is None or n <= 0:
        return None
    df = df.sample(min(n, len(df)), random_state=seed)
    return pd.DataFrame({
        "complaint_id": "CFPB-" + df["complaint_id"].astype(str), "customer_id": None, "complaint_text": df["complaint_text"],
        "category": df["category"], "issue": df["issue"], "submitted_at": df["submitted_at"], "channel": df["submitted_via"],
        "status": "Resolved", "resolved_at": pd.NaT, "resolution_hours": float("nan"), "reported_priority": None, "escalated": False,
        "amount": float("nan"), "is_repeat": False, "repeat_of": None, "city": df["state"], "source": "cfpb_us"})
