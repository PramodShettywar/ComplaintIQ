"""Central configuration. Every value can be overridden by environment variables or .env."""
from functools import lru_cache
from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CIQ_", env_file=ROOT / ".env", extra="ignore")

    # Storage: SQLite is the fallback; set a postgresql+psycopg:// URL for PostgreSQL
    database_url: str = f"sqlite:///{ROOT / 'data' / 'complaintiq.db'}"
    data_dir: Path = ROOT / "data"
    models_dir: Path = ROOT / "models"
    artifacts_dir: Path = ROOT / "artifacts"
    kb_dir: Path = ROOT / "knowledge_base"
    policy_file: Path = ROOT / "config" / "policy.yaml"

    # Dataset
    synthetic_rows: int = 50_000
    cfpb_rows: int = 10_000
    seed: int = 42

    # Clock: "dataset" freezes "now" at the newest complaint so the demo stays stable; "live" uses real time
    clock: str = "dataset"

    # Human-review confidence thresholds
    category_confidence_threshold: float = 0.60
    issue_confidence_threshold: float = 0.45

    # LLM (optional): none | anthropic | openai_compatible (Ollama, vLLM, ...)
    llm_provider: str = "none"
    llm_model: str = ""
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = ""
    llm_timeout_seconds: float = 60.0

    # Security
    auth_enabled: bool = False
    api_keys: str = ""  # "key1:viewer,key2:analyst,key3:supervisor,key4:admin"
    demo_role: str = "supervisor"  # role used only when auth is disabled
    cors_origins: str = "http://localhost:5173,http://localhost:8000"
    rate_limit_per_minute: int = 240
    ai_rate_limit_per_minute: int = 30
    max_complaint_chars: int = 5000


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_policy() -> dict:
    """Load the configurable priority/SLA policy."""
    return yaml.safe_load(get_settings().policy_file.read_text())
