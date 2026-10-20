from tools.fact_checker import verify_claim
from tools.stance_classifier import classify_stance
from tools.web_search import web_search


def test_classify_stance_returns_not_evaluated_when_disabled():
    # ENABLE_STANCE_CLASSIFIER is unset in tests (see conftest.py), so this
    # must never try to import torch/transformers or touch the adapter --
    # it should degrade cleanly instead of raising.
    result = classify_stance("Anthropic cut Opus pricing", "Some source text.")
    assert result["stance_source"] == "not_evaluated"
    assert result["stance"] in {"SUPPORTS", "REFUTES", "NEUTRAL"}
    assert result["stance_confidence"] == 0.0


def test_verify_claim_includes_stance_fields_even_when_classifier_disabled():
    sources = web_search("Anthropic news", competitor_hint="Anthropic")
    result = verify_claim("test_run", "Anthropic cut Opus pricing", sources)
    assert result is not None
    # The stance keys must always be present on a VerifiedClaim -- downstream
    # code (report_writer, reliability ledger) can rely on them existing
    # rather than checking for a missing key.
    assert result["stance_source"] == "not_evaluated"
    assert result["stance_agrees_with_judge"] is None
