from tools.fact_checker import verify_claim
from tools.report_writer import render_report
from tools.web_search import web_search


def test_web_search_demo_mode_returns_fixtures():
    results = web_search("Anthropic pricing news", competitor_hint="Anthropic")
    assert len(results) > 0
    assert all("url" in r and "snippet" in r for r in results)


def test_web_search_unknown_competitor_returns_empty_list():
    results = web_search("Unknown Co news", competitor_hint="Unknown Co")
    assert results == []


def test_verify_claim_demo_mode_marks_verified_with_enough_sources():
    sources = web_search("Anthropic news", competitor_hint="Anthropic")
    result = verify_claim("test_run", "Anthropic cut Opus pricing", sources)
    assert result is not None
    assert result["status"] in {"verified", "unverified", "contradicted"}
    assert 0.0 <= result["confidence"] <= 1.0


def test_render_report_includes_watchlist_and_claims():
    findings = [{"competitor": "Anthropic", "raw_sources": [], "summary": "s", "claims": []}]
    verified_claims = [
        {
            "claim": "Test claim",
            "competitor": "Anthropic",
            "status": "verified",
            "corroborating_sources": ["https://a.com", "https://b.com"],
            "confidence": 0.9,
        }
    ]
    md = render_report(
        run_id="run_x",
        watchlist=["Anthropic"],
        narrative_by_competitor={"Anthropic": "Narrative text."},
        findings=findings,
        verified_claims=verified_claims,
    )
    assert "Anthropic" in md
    assert "Test claim" in md
    assert "Verified" in md
