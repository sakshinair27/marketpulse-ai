"""
Tool: render_report
Deterministic (non-LLM) markdown renderer that turns verified claims + the
LLM-authored narrative sections into the final structured report file. Kept
separate from the LLM synthesis step so formatting (headers, citation
tables, confidence badges) is 100% consistent and doesn't depend on the
model correctly following markdown instructions every time.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from src.state import CompetitorFindings, VerifiedClaim

_STATUS_BADGE = {
    "verified": "✅ Verified",
    "unverified": "⚠️ Single-source (unverified)",
    "contradicted": "❌ Could not corroborate",
}


def render_report(
    run_id: str,
    watchlist: list[str],
    narrative_by_competitor: dict[str, str],
    findings: list[CompetitorFindings],
    verified_claims: list[VerifiedClaim],
) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = []
    lines.append(f"# Competitive Intelligence Report")
    lines.append(f"*Run `{run_id}` — generated {now}*\n")
    lines.append(f"**Watchlist:** {', '.join(watchlist)}\n")
    lines.append("---\n")

    for competitor in watchlist:
        lines.append(f"## {competitor}\n")
        narrative = narrative_by_competitor.get(competitor, "_No findings this run._")
        lines.append(narrative + "\n")

        claims = [c for c in verified_claims if c["competitor"] == competitor]
        if claims:
            lines.append("**Key claims & verification status:**\n")
            lines.append("| Claim | Status | Confidence | Sources |")
            lines.append("|---|---|---|---|")
            for c in claims:
                badge = _STATUS_BADGE.get(c["status"], c["status"])
                sources = ", ".join(f"[{i+1}]" for i in range(len(c["corroborating_sources"]))) or "—"
                lines.append(f"| {c['claim']} | {badge} | {c['confidence']:.0%} | {sources} |")
            lines.append("")

        comp_findings = next((f for f in findings if f["competitor"] == competitor), None)
        if comp_findings and comp_findings["raw_sources"]:
            lines.append("**Sources:**\n")
            for i, src in enumerate(comp_findings["raw_sources"]):
                lines.append(f"{i+1}. [{src['title']}]({src['url']}) — {src.get('published') or 'n/a'}")
            lines.append("")

        lines.append("---\n")

    total_claims = len(verified_claims)
    verified_count = sum(1 for c in verified_claims if c["status"] == "verified")
    lines.append("## Verification Summary\n")
    lines.append(f"- {verified_count}/{total_claims} claims independently corroborated by 2+ sources")
    lines.append(f"- {sum(1 for c in verified_claims if c['status'] == 'unverified')} claims single-sourced (flagged, not treated as fact)")
    lines.append(f"- {sum(1 for c in verified_claims if c['status'] == 'contradicted')} claims could not be corroborated and were excluded from headline findings")

    return "\n".join(lines)


def save_report(run_id: str, markdown: str, pending_dir: str) -> str:
    path = Path(pending_dir) / f"{run_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    return str(path)
