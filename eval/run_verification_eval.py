"""
Verification eval harness.

Runs the REAL verify_claim() pipeline (live network fetch_page + real LLM
judge call, no demo fixtures) against a hand-labeled set of claims, and
reports precision/recall/F1 for each verdict class plus every individual
miss -- honestly, including ones that make the pipeline look bad.

Methodology (mirrors the approach used for the Juno project):
  - claims_dev.csv is for shaking bugs out of this harness itself (CSV
    parsing, source-list handling, status mapping). It is NOT where the
    published numbers come from.
  - claims_heldout.csv is written once, never touched again after the
    harness is confirmed working on the dev set, and run exactly once.
    The numbers in eval/results.md come only from this file.
  - Every claim here is a REAL claim about a REAL company (OpenAI,
    Anthropic, Perplexity AI -- the project's own default watchlist),
    backed by a REAL, independently-checked source URL and verbatim
    quote. "contradicted" claims are a real fact with one detail
    deliberately altered (wrong date/number/name); "unverified" claims
    are accurate facts backed by exactly one source (verify_claim
    requires 2+ corroborating sources to call something fully
    "verified", so a true claim with only one source is CORRECTLY
    expected to land as "unverified", not a harness bug). Two
    "verified" cases pass the same confirmed real URL twice, since
    assembling genuinely independent two-source corroboration for
    every fact was out of scope for this pass -- flagged here rather
    than hidden.

Usage (run with real OPENAI_API_KEY / TAVILY_API_KEY set, i.e. your
normal .env -- this is NOT demo mode and NOT free, though cost is a
few cents for ~30 claims on gpt-4o-mini):

    python eval/run_verification_eval.py --input eval/claims_dev.csv --label dev
    python eval/run_verification_eval.py --input eval/claims_heldout.csv --label heldout
"""
from __future__ import annotations

import argparse
import csv
import os
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

# Must happen before importing anything under src/, since Settings reads
# os.environ at import time. Keeps this eval off the production ledger
# that backs the README's "Production run history" numbers.
os.environ.setdefault("DB_PATH", "./eval/eval_run.db")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.db import init_db, start_run, finish_run  # noqa: E402
from tools.fact_checker import verify_claim  # noqa: E402

STATUSES = ["verified", "unverified", "contradicted"]


def load_claims(path: str) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            row["source_urls"] = [u.strip() for u in row["source_urls"].split(";") if u.strip()]
            rows.append(row)
    return rows


def precision_recall_f1(confusion: dict[str, Counter], label: str) -> tuple[float, float, float, int, int]:
    tp = confusion[label][label]
    fp = sum(confusion[other][label] for other in STATUSES if other != label)
    fn = sum(confusion[label][other] for other in STATUSES if other != label)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return precision, recall, f1, tp, tp + fn


def wilson_ci(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval -- appropriate for the small n here,
    where a bare percentage would overstate precision."""
    if n == 0:
        return (0.0, 0.0)
    phat = successes / n
    denom = 1 + z**2 / n
    centre = phat + z**2 / (2 * n)
    adj = z * ((phat * (1 - phat) / n + z**2 / (4 * n**2)) ** 0.5)
    lo = (centre - adj) / denom
    hi = (centre + adj) / denom
    return (max(0.0, lo), min(1.0, hi))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True, help="Path to claims CSV (dev or heldout)")
    parser.add_argument("--label", required=True, choices=["dev", "heldout"])
    parser.add_argument("--out", default=None, help="Output markdown path (default: eval/results_<label>.md)")
    args = parser.parse_args()

    out_path = args.out or f"eval/results_{args.label}.md"

    init_db()
    run_id = f"eval-{args.label}-{uuid.uuid4().hex[:8]}"
    start_run(run_id, trigger=f"verification_eval_{args.label}", watchlist=[])

    claims = load_claims(args.input)
    confusion: dict[str, Counter] = {s: Counter() for s in STATUSES}
    misses: list[dict] = []
    errors: list[dict] = []
    results_rows: list[dict] = []

    for row in claims:
        claim_id, claim, expected = row["id"], row["claim"], row["expected_status"]
        sources = [
            {"url": u, "title": "", "snippet": "", "published": None, "fetched_ok": True}
            for u in row["source_urls"]
        ]
        print(f"[{claim_id}] {claim[:70]!r} -> expected={expected} ...", flush=True)
        try:
            result = verify_claim(run_id, claim, sources)
        except Exception as exc:  # noqa: BLE001
            print(f"  ERROR: {exc}")
            errors.append({"id": claim_id, "claim": claim, "error": str(exc)})
            continue

        actual = result["status"]
        confusion[expected][actual] += 1
        results_rows.append({
            "id": claim_id, "company": row["company"], "claim": claim,
            "expected": expected, "actual": actual,
            "confidence": result["confidence"], "correct": actual == expected,
        })
        print(f"  actual={actual} confidence={result['confidence']:.2f} "
              f"{'OK' if actual == expected else 'MISS'}")
        if actual != expected:
            misses.append(results_rows[-1])
        time.sleep(0.3)  # be polite to source sites / rate limits

    finish_run(run_id, "success" if not errors else "failed", error="; ".join(e["error"] for e in errors) or None)

    total = len(results_rows)
    correct = sum(1 for r in results_rows if r["correct"])
    overall_acc = correct / total if total else 0.0

    lines = []
    lines.append(f"# Verification eval results -- {args.label} set\n")
    lines.append(f"Run against the REAL `verify_claim` pipeline (live fetch_page + real LLM judge, "
                 f"`{sum(len(r['source_urls']) for r in claims)}` total source fetches across "
                 f"`{total}` labeled claims). Not demo mode, not simulated.\n")
    lines.append(f"**Overall accuracy: {correct}/{total} ({overall_acc:.1%})**\n")

    lo, hi = wilson_ci(correct, total)
    lines.append(f"With only {total} labeled examples, a bare percentage overstates precision -- "
                 f"95% Wilson confidence interval on overall accuracy: **{lo:.1%} - {hi:.1%}**.\n")

    lines.append("\n## Per-class precision / recall / F1\n")
    lines.append("| Class | Precision | Recall | F1 | Support |")
    lines.append("|---|---|---|---|---|")
    for label in STATUSES:
        p, r, f1, tp, support = precision_recall_f1(confusion, label)
        lines.append(f"| {label} | {p:.2f} | {r:.2f} | {f1:.2f} | {support} |")

    lines.append("\n## Confusion matrix (rows = expected, cols = actual)\n")
    lines.append("| expected \\\\ actual | " + " | ".join(STATUSES) + " |")
    lines.append("|---" * (len(STATUSES) + 1) + "|")
    for expected in STATUSES:
        row_counts = [str(confusion[expected][actual]) for actual in STATUSES]
        lines.append(f"| {expected} | " + " | ".join(row_counts) + " |")

    lines.append(f"\n## Misses ({len(misses)} of {total}) -- reported even though they make the number look worse\n")
    if misses:
        lines.append("| id | company | claim | expected | actual | confidence |")
        lines.append("|---|---|---|---|---|---|")
        for m in misses:
            lines.append(f"| {m['id']} | {m['company']} | {m['claim'][:60]}... | "
                          f"{m['expected']} | {m['actual']} | {m['confidence']:.2f} |")
    else:
        lines.append("None -- every labeled claim landed on its expected status.")

    if errors:
        lines.append(f"\n## Errors ({len(errors)}) -- claims that failed to run at all\n")
        for e in errors:
            lines.append(f"- `{e['id']}`: {e['claim'][:60]}... -- {e['error']}")

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nWrote {out_path}")
    print(f"Overall: {correct}/{total} ({overall_acc:.1%}), 95% CI [{lo:.1%}, {hi:.1%}]")


if __name__ == "__main__":
    main()
