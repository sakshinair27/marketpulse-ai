"""
Shared graph state for the LangGraph orchestration.

This is the single object threaded through every node. Each node reads what
it needs and returns a partial update (LangGraph merges dict updates into
state), so state acts as the agent's working memory across the whole
multi-step run -- this is what makes the pipeline "agentic" rather than a
linear prompt chain: later nodes make decisions based on accumulated
findings, verification results, and prior errors, not just the last message.
"""
from __future__ import annotations

import operator
from typing import Annotated, Literal, TypedDict


class SourceDoc(TypedDict):
    url: str
    title: str
    snippet: str
    published: str | None
    fetched_ok: bool


class CompetitorFindings(TypedDict):
    competitor: str
    raw_sources: list[SourceDoc]
    summary: str
    claims: list[str]


class VerifiedClaim(TypedDict):
    claim: str
    competitor: str
    status: Literal["verified", "unverified", "contradicted"]
    corroborating_sources: list[str]
    confidence: float
    # Second, independent signal from tools.stance_classifier (a fine-tuned
    # DistilBERT+LoRA model) alongside the LLM judge above. "stance_source"
    # is "not_evaluated" when the classifier is disabled/unavailable, so a
    # missing signal is always visibly distinguishable from a real one.
    stance: Literal["SUPPORTS", "REFUTES", "NEUTRAL"]
    stance_confidence: float
    stance_source: Literal["model", "not_evaluated"]
    stance_agrees_with_judge: bool | None


class RunMeta(TypedDict):
    run_id: str
    started_at: str
    trigger: str  # "schedule" | "manual" | "webhook"


def _merge_dicts(left: dict, right: dict) -> dict:
    merged = dict(left)
    merged.update(right)
    return merged


class GraphState(TypedDict, total=False):
    meta: RunMeta
    watchlist: list[str]

    # Populated by planner node
    plan: list[str]  # ordered list of sub-tasks (one per competitor + synthesis step)

    # Populated by research node (accumulates across parallel branches)
    findings: Annotated[list[CompetitorFindings], operator.add]

    # Populated by verify node
    verified_claims: Annotated[list[VerifiedClaim], operator.add]

    # Populated by synthesize node
    report_markdown: str
    report_path: str

    # Human-in-the-loop
    approval_status: Literal["pending", "approved", "rejected", "edited"]
    approver_comment: str

    # Delivery
    delivered: bool
    delivery_channel: str

    # Error tracking (per-node accumulation so failures are visible to later
    # nodes and to the reliability report, not swallowed silently)
    errors: Annotated[list[str], operator.add]

    # Cost / reliability bookkeeping
    token_usage: Annotated[dict, _merge_dicts]
    node_timings: Annotated[dict, _merge_dicts]
