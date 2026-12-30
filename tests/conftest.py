"""Builds a small, isolated copy of the application (3,000 synthetic complaints) for the whole test run.

The repository's own database, models and evaluation results are never touched.
"""
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TMP = Path(tempfile.mkdtemp(prefix="ciq-test-"))
for d in ("data/raw", "data/processed", "models", "artifacts"):
    (TMP / d).mkdir(parents=True)
for rel in ("models/minilm", "data/raw/cfpb.zip", "data/processed/cfpb_narratives.parquet"):  # reuse downloads when they exist
    if (ROOT / rel).exists():
        (TMP / rel).symlink_to(ROOT / rel)
os.environ.setdefault("OMP_NUM_THREADS", "2")  # avoids thread thrashing on small machines
os.environ |= {"CIQ_DATA_DIR": str(TMP / "data"), "CIQ_MODELS_DIR": str(TMP / "models"), "CIQ_ARTIFACTS_DIR": str(TMP / "artifacts"), "CIQ_LLM_PROVIDER": "none", "CIQ_AUTH_ENABLED": "false",
               "CIQ_RATE_LIMIT_PER_MINUTE": "100000", "CIQ_AI_RATE_LIMIT_PER_MINUTE": "100000"}
os.environ["CIQ_DATABASE_URL"] = os.environ.get("CIQ_TEST_DATABASE_URL") or f"sqlite:///{TMP / 'test.db'}"

import pytest  # noqa: E402


@pytest.fixture(scope="session")
def built():
    """Run the real bootstrap once."""
    from complaintiq import bootstrap
    bootstrap.run(rows=3000, cfpb_rows=200)
    return TMP


@pytest.fixture(scope="session")
def client(built):
    from complaintiq.api.main import app
    from fastapi.testclient import TestClient
    with TestClient(app) as c:
        yield c
