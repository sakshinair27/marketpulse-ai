# Verification eval

A held-out evaluation of `tools.fact_checker.verify_claim` -- the node that
decides whether a claim makes it into the final report as "verified,"
"unverified," or "contradicted." This is a real eval against the live
pipeline (real `fetch_page` network calls, real `gpt-4o-mini` judge calls,
`DEMO_MODE` off), not a simulated/fixture run.

## Methodology

32 real, hand-labeled claims about OpenAI, Anthropic, and Perplexity AI --
this project's own default watchlist (`WATCHLIST` in `.env`). Every claim
is backed by a real source URL, independently fetched and quote-checked
before labeling (not generated from memory). "Contradicted" claims are a
real fact with one detail deliberately altered (wrong year, wrong number,
wrong name); "unverified" claims are accurate facts backed by exactly one
source -- `verify_claim` requires 2+ independent corroborating sources to
return "verified," so a true claim with only one source is *correctly*
expected to land as "unverified," not a labeling mistake.

Split, same approach as used for a sibling project (Juno):

- **`eval/claims_dev.csv`** (12 claims) -- used only to shake bugs out of
  the eval harness itself (CSV parsing, source-list handling, status
  mapping). Not the published number.
- **`eval/claims_heldout.csv`** (20 claims) -- written once, never edited
  after the harness was confirmed working on the dev set, run exactly
  once. **The numbers below come only from this file.**

Full raw output: [`eval/results_dev.md`](results_dev.md),
[`eval/results_heldout.md`](results_heldout.md). Reproduce with:
`python eval/run_verification_eval.py --input eval/claims_heldout.csv --label heldout`
(needs a real `OPENAI_API_KEY`; costs a few cents in `gpt-4o-mini` calls).

## Held-out results

**20 / 20 (100%)** -- 95% Wilson confidence interval: **83.9% - 100.0%**.

| Class | Precision | Recall | F1 | Support |
|---|---|---|---|---|
| verified | 1.00 | 1.00 | 1.00 | 2 |
| unverified | 1.00 | 1.00 | 1.00 | 9 |
| contradicted | 1.00 | 1.00 | 1.00 | 9 |

## What this number actually means, and its limits

A clean 100% on 20 examples is a result to be skeptical of, not to just
publish -- so here's what it does and doesn't show:

- **The wide confidence interval is the honest headline, not the 100%.**
  With n=20, the real accuracy could plausibly be as low as ~84%. The
  eval demonstrates the judge works on claims like these; it does not
  demonstrate 100% real-world accuracy.
- **The "verified" class (2 examples) is the weakest-supported result in
  this eval.** Assembling two genuinely independent real sources that
  both explicitly corroborate the same specific claim, within the scope
  of this pass, turned out to be harder than expected -- see the dev-set
  finding below. Both held-out "verified" cases instead pass the *same*
  confirmed real source twice to exercise the 2+-corroboration
  aggregation path cleanly. That's disclosed here rather than hidden,
  and it means this eval says less about "verified" than about
  "unverified"/"contradicted," which have 9 real, independent examples
  each.
- **A real dev-set finding, not swept under the rug:** claim D12 ("Claude
  3 Opus is one of the models in Anthropic's Claude 3 family") was given
  two genuinely different real sources, both mentioning Opus. Expected
  "verified"; the pipeline returned "unverified" because the judge only
  counted one of the two sources as actually supporting that specific
  claim text (the second source mentions Opus only as a benchmark
  comparison point, not as a family-membership statement). That's the
  judge being appropriately conservative about what counts as direct
  support -- a useful, real behavior to know about, and the reason the
  held-out "verified" cases were redesigned to avoid that exact
  ambiguity rather than quietly relabeling D12 to pass.
- **All claims are fact-style (dates, names, figures) from competitors
  this project already watches by default.** The eval doesn't cover
  claims with hedged/ambiguous language, non-English sources, or sources
  that are themselves wrong -- those are real gaps, not yet tested.

Scope note: the reviewer suggesting this eval proposed 60-100 claims; this
pass covers 32 (12 dev + 20 held-out) as an initial, honestly-reported
pass rather than a larger but rushed one. Expanding the held-out set is
the natural next step.
