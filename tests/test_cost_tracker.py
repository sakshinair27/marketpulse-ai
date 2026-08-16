from src.cost_tracker import compute_cost_usd, record_llm_usage
from src.db import get_conn


def test_compute_cost_usd_known_model():
    cost = compute_cost_usd("gpt-4o", prompt_tokens=1000, completion_tokens=1000)
    assert cost == round(0.0025 + 0.010, 6)


def test_compute_cost_usd_unknown_model_falls_back_conservatively():
    cost = compute_cost_usd("some-future-model", prompt_tokens=1000, completion_tokens=1000)
    assert cost > 0


def test_record_llm_usage_writes_row():
    summary = record_llm_usage(
        run_id="test_run_1",
        node_name="test_node",
        model="gpt-4o-mini",
        usage={"prompt_tokens": 500, "completion_tokens": 200},
    )
    assert summary["cost_usd"] > 0

    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM llm_calls WHERE run_id = ?", ("test_run_1",)).fetchall()
        assert len(rows) == 1
