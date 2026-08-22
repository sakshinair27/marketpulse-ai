import os

os.environ.setdefault("DEMO_MODE", "true")
os.environ.setdefault("OPENAI_API_KEY", "sk-demo")
os.environ.setdefault("TAVILY_API_KEY", "tvly-demo")
os.environ.setdefault("DB_PATH", "./data/test_marketpulse.db")
os.environ.setdefault("PENDING_DIR", "./data/test_pending")
os.environ.setdefault("WATCHLIST", "Anthropic,OpenAI")

import pytest


@pytest.fixture(autouse=True)
def _clean_db():
    import time
    from pathlib import Path

    from src.db import init_db

    Path("./data").mkdir(exist_ok=True)
    db_path = Path(os.environ["DB_PATH"])
    for attempt in range(10):
        try:
            if db_path.exists():
                db_path.unlink()
            break
        except PermissionError:
            time.sleep(0.2)
    init_db()
    yield