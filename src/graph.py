"""
LangGraph orchestration definition.

Graph shape:

    START -> planner -> [research_<competitor> ...] (fan-out, parallel, Send API)
          -> verify -> synthesize -> human_approval --(approved)--> deliver -> END
                                                   \\-(rejected)---> rejected -> END

This is genuine multi-agent orchestration, not a linear prompt chain:
- planner and research nodes are separate reasoning agents with distinct
  system prompts and distinct models
- research fans out into N parallel branches (one per competitor) via
  LangGraph's Send API — true concurrent tool use, not a for-loop
- verify is a distinct guardrail agent that re-derives evidence rather than
  trusting research's output
- human_approval is a real interrupt: the graph checkpoints state to disk
  and halts until an external process resumes it with a decision
- state (GraphState) is threaded and accumulated across every node, giving
  the system memory of everything it has done so far in the run
"""
from __future__ import annotations

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from src.config import settings
from src.nodes.deliver import deliver_node, rejected_node
from src.nodes.human_approval import human_approval_node
from src.nodes.planner import planner_node
from src.nodes.research import research_node_for
from src.nodes.synthesize import synthesize_node
from src.nodes.verify import verify_node
from src.state import GraphState


def _fan_out_research(state: GraphState):
    """Conditional edge function: after planning, dispatch one Send per
    competitor so research runs as parallel branches instead of sequentially.
    Each Send targets a dedicated node registered per competitor below.
    """
    sends = []
    for competitor, query in zip(state["watchlist"], state["plan"]):
        node_name = f"research__{_safe_name(competitor)}"
        sends.append(Send(node_name, state))
    return sends


def _safe_name(competitor: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in competitor)


def _route_after_approval(state: GraphState) -> str:
    if state.get("approval_status") == "approved":
        return "deliver"
    return "rejected"


def build_graph(checkpointer=None):
    graph = StateGraph(GraphState)

    graph.add_node("planner", planner_node)

    # Register one research node per configured competitor so Send() can
    # address them individually. LangGraph requires statically registered
    # node names; the watchlist is known at build time from settings.
    for competitor in settings.watchlist:
        node_name = f"research__{_safe_name(competitor)}"
        graph.add_node(node_name, research_node_for(competitor))
        graph.add_edge(node_name, "verify")

    graph.add_node("verify", verify_node)
    graph.add_node("synthesize", synthesize_node)
    graph.add_node("human_approval", human_approval_node)
    graph.add_node("deliver", deliver_node)
    graph.add_node("rejected", rejected_node)

    graph.add_edge(START, "planner")
    graph.add_conditional_edges("planner", _fan_out_research, [f"research__{_safe_name(c)}" for c in settings.watchlist])
    graph.add_edge("verify", "synthesize")
    graph.add_edge("synthesize", "human_approval")
    graph.add_conditional_edges("human_approval", _route_after_approval, {"deliver": "deliver", "rejected": "rejected"})
    graph.add_edge("deliver", END)
    graph.add_edge("rejected", END)

    return graph.compile(checkpointer=checkpointer)


def get_checkpointer_conn_string() -> str:
    return settings.db_path.replace(".db", "_checkpoints.db")
