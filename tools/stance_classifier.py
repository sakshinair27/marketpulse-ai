"""
Tool: classify_stance
Second, independent verification signal alongside tools.fact_checker's LLM
judge. Loads a DistilBERT base fine-tuned with a LoRA adapter (see
stance_classifier/train.py) to classify a (claim, evidence) pair as
SUPPORTS / REFUTES / NEUTRAL -- a lightweight, non-LLM cross-check on the
same verification question the LLM judge is answering.

Trained on a class-balanced subset of CLIMATE-FEVER (Diggelmann et al.,
2020): 57.5% test accuracy / 0.576 macro F1 across 240 held-out examples
(random baseline for 3 classes is ~33%). See stance_classifier/results.txt
for the full per-class breakdown and stance_classifier/train.py for the
training run that produced the committed adapter.

Feature-flagged behind settings.enable_stance_classifier (default False):
loading transformers/torch/peft and a ~268MB base model adds real time and
a ~500MB+ dependency footprint to CI and to the scheduled GitHub Actions
run (15-minute budget), so it's opt-in rather than unconditionally live --
same reasoning as DEMO_MODE's fixture-vs-real-API split in llm_client.py.
When disabled (or the optional deps aren't installed), classify_stance
degrades to a clearly-labeled "not_evaluated" result instead of raising,
so verify_claim's guardrail behavior is unaffected either way.
"""
from __future__ import annotations

import logging

from src.config import settings

logger = logging.getLogger("marketpulse.tools.stance_classifier")

LABELS = ["SUPPORTS", "REFUTES", "NEUTRAL"]
_MAX_EVIDENCE_CHARS = 2000  # tokenizer truncates to 128 tokens anyway; this just avoids feeding it megabytes of page text

_tokenizer = None
_model = None
_load_failed = False


def _load_model() -> bool:
    """Lazily loads the base model + LoRA adapter once per process. Returns
    False (and logs once) if the optional ML deps aren't installed or the
    adapter directory is missing -- never raises, so a missing dependency
    degrades the signal instead of breaking verification."""
    global _tokenizer, _model, _load_failed

    if _tokenizer is not None and _model is not None:
        return True
    if _load_failed:
        return False

    try:
        import torch  # noqa: F401
        from peft import PeftModel
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        base_model = AutoModelForSequenceClassification.from_pretrained(
            "distilbert-base-uncased",
            num_labels=3,
            id2label={i: l for i, l in enumerate(LABELS)},
            label2id={l: i for i, l in enumerate(LABELS)},
        )
        model = PeftModel.from_pretrained(base_model, settings.stance_adapter_path)
        model.eval()

        _tokenizer = AutoTokenizer.from_pretrained(settings.stance_adapter_path)
        _model = model
        return True
    except Exception as exc:  # noqa: BLE001 - optional signal, never fatal
        logger.warning(
            "stance_classifier: model unavailable (%s) -- continuing with the "
            "LLM judge as the sole verification signal", exc,
        )
        _load_failed = True
        return False


def classify_stance(claim: str, evidence_text: str) -> dict:
    """Classifies whether `evidence_text` supports, refutes, or is neutral
    toward `claim`. Returns {"stance": str, "stance_confidence": float,
    "stance_source": "model" | "not_evaluated"}.

    Mirrors llm_client.call_llm's DEMO_MODE pattern: when the signal is
    disabled or unavailable, this returns a clearly-labeled placeholder
    rather than a confident-looking fake classification.
    """
    if not settings.enable_stance_classifier:
        return {"stance": "NEUTRAL", "stance_confidence": 0.0, "stance_source": "not_evaluated"}

    if not _load_model():
        return {"stance": "NEUTRAL", "stance_confidence": 0.0, "stance_source": "not_evaluated"}

    import torch

    inputs = _tokenizer(
        claim, evidence_text[:_MAX_EVIDENCE_CHARS],
        truncation=True, max_length=128, padding=True, return_tensors="pt",
    )
    with torch.no_grad():
        logits = _model(**inputs).logits
        probs = torch.softmax(logits, dim=-1)[0]
        pred_idx = int(torch.argmax(probs).item())

    return {
        "stance": LABELS[pred_idx],
        "stance_confidence": round(float(probs[pred_idx]), 4),
        "stance_source": "model",
    }
