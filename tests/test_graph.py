"""
End-to-end graph test in DEMO_MODE: runs the full pipeline through planner
-> research (parallel) -> verify -> synthesize -> human_approval, asserts
it correctly pauses (interrupts) awaiting approval, then resumes it with an
approval decision and asserts delivery completes. This is the test that
proves the human-in-the-loop checkpoint is real (the graph provably halts
and provably requires an external resume call), not just logged as a
no-op.
"""
import sqlite3

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from src.graph import build_graph
from src.state import GraphState


def _fresh_graph():
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    checkpointer = SqliteSaver(conn)
    return build_graph(checkpointer=checkpointer)


def test_graph_pauses_for_human_approval():
    graph = _fresh_graph()
    config = {"configurable": {"thread_id": "test_thread_1"}}
    initial_state: GraphState = {
        "meta": {"run_id": "test_thread_1", "started_at": "now", "trigger": "manual"},
        "watchlist": ["Anthropic", "OpenAI"],
        "plan": [],
        "findings": [],
        "verified_claims": [],
        "errors": [],
        "token_usage": {},
        "node_timings": {},
    }

    for _ in graph.stream(initial_state, config=config, stream_mode="values"):
        pass

    snapshot = graph.get_state(config)
    assert snapshot.next == ("human_approval",) or "human_approval" in snapshot.next
    assert snapshot.values.get("report_markdown")


def test_graph_resumes_and_delivers_on_approval():
    graph = _fresh_graph()
    config = {"configurable": {"thread_id": "test_thread_2"}}
    initial_state: GraphState = {
        "meta": {"run_id": "test_thread_2", "started_at": "now", "trigger": "manual"},
        "watchlist": ["Anthropic", "OpenAI"],
        "plan": [],
        "findings": [],
        "verified_claims": [],
        "errors": [],
        "token_usage": {},
        "node_timings": {},
    }
    for _ in graph.stream(initial_state, config=config, stream_mode="values"):
        pass

    final = None
    for event in graph.stream(Command(resume={"status": "approved", "comment": "looks good"}), config=config, stream_mode="values"):
        final = event

    assert final["delivered"] is True


def test_graph_rejection_does_not_deliver():
    graph = _fresh_graph()
    config = {"configurable": {"thread_id": "test_thread_3"}}
    initial_state: GraphState = {
        "meta": {"run_id": "test_thread_3", "started_at": "now", "trigger": "manual"},
        "watchlist": ["Anthropic"],
        "plan": [],
        "findings": [],
        "verified_claims": [],
        "errors": [],
        "token_usage": {},
        "node_timings": {},
    }
    for _ in graph.stream(initial_state, config=config, stream_mode="values"):
        pass

    final = None
    for event in graph.stream(Command(resume={"status": "rejected", "comment": "not ready"}), config=config, stream_mode="values"):
        final = event

    assert final["delivered"] is False
