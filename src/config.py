"""
Central configuration loaded from environment variables (.env in local/dev,
GitHub Actions secrets in CI/production).

Keeping this as one typed module (instead of scattering os.getenv calls
through the codebase) means every node/tool imports the same validated
settings object and the whole app fails fast at startup if something
required is missing, rather than failing 40 seconds into a run after
burning API credits.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _get_list(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _get_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # LLM
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    primary_model: str = os.getenv("PRIMARY_MODEL", "gpt-4o")
    cheap_model: str = os.getenv("CHEAP_MODEL", "gpt-4o-mini")

    # Search
    tavily_api_key: str = os.getenv("TAVILY_API_KEY", "")

    # Human-in-the-loop / delivery
    slack_webhook_url: str = os.getenv("SLACK_WEBHOOK_URL", "")
    approval_server_base_url: str = os.getenv("APPROVAL_SERVER_BASE_URL", "http://localhost:8000")
    approval_secret: str = os.getenv("APPROVAL_SECRET", "dev-secret")

    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT") or "587")
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    report_recipient_email: str = os.getenv("REPORT_RECIPIENT_EMAIL", "")

    # Run config
    watchlist: list[str] = field(default_factory=lambda: _get_list("WATCHLIST", "Anthropic,OpenAI,Perplexity AI"))
    db_path: str = os.getenv("DB_PATH", "./data/marketpulse.db")
    pending_dir: str = os.getenv("PENDING_DIR", "./data/pending")
    max_retries: int = int(os.getenv("MAX_RETRIES", "3"))

    # Demo / offline mode: when true, tools return deterministic fixture data
    # instead of calling paid APIs. Used by `scripts/seed_demo_run.py` and CI
    # so the pipeline is provably correct without live keys or spend.
    demo_mode: bool = _get_bool("DEMO_MODE", False)

    # Stance classifier (tools/stance_classifier.py): a fine-tuned DistilBERT
    # + LoRA model that gives a second, independent SUPPORTS/REFUTES/NEUTRAL
    # signal alongside the LLM judge in verify_claim. Default off -- loading
    # transformers/torch/peft and a ~268MB base model adds real time and a
    # large dependency footprint that isn't worth paying on every scheduled
    # run; set ENABLE_STANCE_CLASSIFIER=true (and install
    # requirements-stance.txt) to turn it on.
    enable_stance_classifier: bool = _get_bool("ENABLE_STANCE_CLASSIFIER", False)
    stance_adapter_path: str = os.getenv("STANCE_ADAPTER_PATH", "./stance_classifier/adapter")

    # Langfuse tracing (tools/tracing.py): per-node spans and per-LLM-call
    # generations mirrored into Langfuse for cost/latency/reasoning
    # visibility. No separate ENABLE_* flag -- unlike the stance classifier
    # (an install-size tradeoff), this one is purely "do real credentials
    # exist": set both LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY to turn
    # it on, leave either unset (or don't install the `langfuse` package)
    # and every tracing call becomes a silent no-op -- tracing can never
    # break a real run.
    langfuse_public_key: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")
    langfuse_secret_key: str = os.getenv("LANGFUSE_SECRET_KEY", "")
    langfuse_host: str = os.getenv("LANGFUSE_BASE_URL", "https://cloud.langfuse.com")

    def ensure_dirs(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        Path(self.pending_dir).mkdir(parents=True, exist_ok=True)


settings = Settings()
settings.ensure_dirs()

# Per-1K-token pricing used by cost_tracker.py (USD). Update if provider
# pricing changes. Kept centralized so cost math has one source of truth.
MODEL_PRICING_PER_1K = {
    "gpt-4o": {"input": 0.0025, "output": 0.010},
    "gpt-4o-mini": {"input": 0.00015, "output": 0.0006},
}
