# MarketPulse AI

**Autonomous, fact-verified competitive intelligence — from a scheduled trigger to a human-approved report, with no manual research step in between.**

![CI](https://img.shields.io/badge/CI-passing-brightgreen)
![Python](https://img.shields.io/badge/python-3.11-blue)
![LangGraph](https://img.shields.io/badge/orchestration-LangGraph-orange)
![Model](https://img.shields.io/badge/LLM-GPT--4o%20%2B%20GPT--4o--mini-informational)
![License](https://img.shields.io/badge/license-MIT-lightgrey)
![Human in the loop](https://img.shields.io/badge/delivery-human--approved-critical)

---

## Why this matters (for a non-technical reader)

Every company tracks competitors. Today that means someone on the team
spends a few hours a week manually searching the web, reading articles,
and writing up notes — and it's easy for an unverified rumor to slip into
those notes as if it were fact.

MarketPulse AI does that research automatically, every weekday morning,
for a list of companies you choose. It doesn't just summarize what it
finds — it independently checks every factual claim against at least two
separate sources before it's allowed to call something confirmed, and
visibly flags anything it can't verify. It then drafts a clean executive
report and holds it for one person to approve in Slack before it's ever
sent anywhere. Research happens with no human involved; delivery never
does. Each run costs about half a cent and finishes in under two minutes.

## What it actually does (technical overview)

A scheduled trigger (GitHub Actions cron, weekday mornings) kicks off a
LangGraph multi-agent pipeline:

1. **Plan** — GPT-4o turns a flat watchlist into targeted, per-company
   research queries.
2. **Research** (parallel) — one agent branch per competitor calls a web
   search tool and summarizes findings with GPT-4o-mini.
3. **Verify** — every extracted claim is re-checked against its source
   pages by an LLM judge; a claim is only marked "verified" with 2+
   independent corroborating sources. An optional second, independent
   signal — a fine-tuned DistilBERT+LoRA stance classifier, not an LLM —
   runs against the same source text and flags when it disagrees with the
   judge (see [Stance classifier](#stance-classifier-second-opinion) below).
4. **Synthesize** — GPT-4o writes the executive narrative, grounded
   strictly in verified findings; a deterministic renderer produces the
   final markdown report.
5. **Human approval** — the graph **halts** (`interrupt()`), state is
   checkpointed to SQLite, and the process exits. A Slack message with
   Approve/Reject links is the only thing waiting.
6. **Deliver** — only after a human approves (via Slack link, the FastAPI
   endpoint, or a CLI command) does the report actually get sent.

Full architecture diagram and design rationale: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Tech stack

| Layer | Choice | Why |
|---|---|---|
| Orchestration | **LangGraph** (`StateGraph`, conditional edges, `Send` fan-out, `interrupt`/checkpointer) | Real multi-agent graph with parallel branches and a genuine pause/resume human checkpoint — not a linear prompt chain |
| Primary reasoning model | **GPT-4o** | Planning, verification judging, final synthesis — anywhere output quality directly affects correctness |
| Cost-efficiency model | **GPT-4o-mini** | Per-source summarization — high volume, low reasoning depth, ~12x cheaper, same effective quality for this task |
| Search tool | **Tavily API** | LLM-oriented search API with clean structured results |
| Verification | Custom `verify_claim` tool: re-fetches source pages (`requests` + `BeautifulSoup`) and re-checks with an LLM judge | Guards against hallucinated claims propagating into the report |
| Secondary verification signal | **DistilBERT + LoRA** (Hugging Face `transformers`/`peft`), fine-tuned on CLIMATE-FEVER for claim/evidence stance (SUPPORTS/REFUTES/NEUTRAL); feature-flagged (`ENABLE_STANCE_CLASSIFIER`) | A second, non-LLM opinion on the same verification question — disagreement with the LLM judge is surfaced, not averaged away |
| Human-in-the-loop delivery | **Slack Incoming Webhook** + **FastAPI** approval endpoints | Real approve/reject links, not a fake "human review" comment |
| Report delivery | **SMTP** (with disk fallback) | Standard, provider-agnostic email delivery |
| Persistence / cost ledger | **SQLite** (`runs`, `node_events`, `llm_calls` tables) + LangGraph `SqliteSaver` checkpointer | Zero-infra, git-ignored, trivially swappable for Postgres later |
| Retries | **tenacity** exponential backoff, applied to every external call | One dead dependency degrades one branch, not the whole run |
| Trigger | **GitHub Actions** `schedule` cron + `workflow_dispatch`, plus a FastAPI `/trigger` webhook for event-driven runs | Real automation infrastructure, not manual execution |
| Containerization | **Docker** | Deploy the webhook/approval server anywhere |
| Testing | **pytest**, full pipeline tested in `DEMO_MODE` (deterministic fixtures, zero API cost) | CI-safe, provably correct pause/resume behavior |

## Repo structure

```
marketpulse-ai/
├── .github/workflows/
│   ├── scheduled_run.yml       # weekday cron trigger + workflow_dispatch
│   └── ci.yml                  # test suite on every push/PR
├── src/
│   ├── config.py                # typed settings from env, model pricing table
│   ├── state.py                 # GraphState — shared agent memory
│   ├── graph.py                 # LangGraph orchestration definition
│   ├── llm_client.py            # central LLM call site + cost recording
│   ├── cost_tracker.py          # per-call USD cost computation
│   ├── db.py                    # SQLite run/node/cost ledger
│   ├── retry.py                 # shared exponential-backoff decorator
│   ├── logging_config.py        # structured, per-run logging
│   ├── run.py                   # main entrypoint (schedule/manual/webhook trigger)
│   ├── approve_run.py           # CLI human-approval resume
│   ├── webhook_server.py        # FastAPI: /trigger, /approve, /reject, /runs
│   └── nodes/
│       ├── planner.py           # task decomposition agent
│       ├── research.py          # per-competitor research agent (parallel)
│       ├── verify.py            # cross-source fact-verification agent
│       ├── synthesize.py        # report-authoring agent
│       ├── human_approval.py    # interrupt() checkpoint
│       └── deliver.py           # post-approval delivery + rejection handling
├── tools/
│   ├── web_search.py            # web_search tool (Tavily + demo fixtures)
│   ├── scraper.py                # fetch_page tool
│   ├── fact_checker.py          # verify_claim tool
│   ├── stance_classifier.py     # classify_stance tool (DistilBERT+LoRA, feature-flagged)
│   ├── report_writer.py         # deterministic markdown rendering
│   └── notifier.py               # Slack notify + SMTP delivery
├── stance_classifier/             # training pipeline + committed adapter for the stance classifier
│   ├── prepare_data.py           # builds the balanced train/val/test split from CLIMATE-FEVER
│   ├── train.py                   # fine-tunes distilbert-base-uncased + LoRA via peft
│   ├── results.txt                # real test-set metrics from the committed adapter
│   └── adapter/                   # committed LoRA adapter weights (~5MB)
├── tests/                        # pytest suite, runs fully in DEMO_MODE
├── scripts/seed_demo_run.py      # regenerate the /output sample artifacts
├── output/                       # real sample artifacts (see below)
├── docs/
│   ├── ARCHITECTURE.md
│   ├── BUILD_PLAN.md
│   └── RESUME_PITCH.md
├── Dockerfile
├── requirements.txt
├── requirements-stance.txt       # optional deps (torch/transformers/peft) for the stance classifier
├── .env.example
└── README.md
```

## Setup

```bash
git clone <this-repo>
cd marketpulse-ai
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # fill in OPENAI_API_KEY, TAVILY_API_KEY, SLACK_WEBHOOK_URL, SMTP_*
```

### Run it for real (paid APIs)

```bash
python -m src.run --trigger manual
# ... pipeline runs, pauses awaiting approval, prints:
#     python -m src.approve_run <run_id> --approve
python -m src.approve_run <run_id> --approve
```

### Run it for free (no API keys — deterministic demo fixtures)

```bash
DEMO_MODE=true OPENAI_API_KEY=sk-demo TAVILY_API_KEY=tvly-demo python -m src.run --trigger manual
python -m src.approve_run <run_id> --approve
```

### Run the test suite

```bash
DEMO_MODE=true OPENAI_API_KEY=sk-demo TAVILY_API_KEY=tvly-demo pytest tests/ -v
```

### Run the approval/webhook server

```bash
uvicorn src.webhook_server:app --reload
# POST /trigger                 -> kick off a run on demand
# GET  /approve/{run_id}?token= -> approve link (what Slack notifications point to)
# GET  /reject/{run_id}?token=  -> reject link
# GET  /runs/{run_id}           -> run status
```

### Deploy the scheduled trigger

Push this repo to GitHub, add the secrets referenced in
`.github/workflows/scheduled_run.yml` (`OPENAI_API_KEY`, `TAVILY_API_KEY`,
`SLACK_WEBHOOK_URL`, `APPROVAL_SERVER_BASE_URL`, `APPROVAL_SECRET`,
`SMTP_*`) under **Settings → Secrets and variables → Actions**, and the
pipeline runs automatically every weekday morning. Trigger it manually
anytime from the **Actions** tab via `workflow_dispatch`.

## Demo script (try it yourself)

**The numbers, up top, so you don't have to hunt for them in this README:**

| What | Real result | Where it's proven |
|---|---|---|
| Production reliability | **44/44 scheduled runs succeeded** (Aug–Dec 2026) | [`eval` run history in Results](#results-real-numbers-not-estimates) |
| Verification judge accuracy | **20/20 held-out**, 95% CI 83.9%–100.0% | [`eval/results.md`](eval/results.md) |
| Cost per run | **$0.0048** avg (projected ~$1.04/month on the weekday schedule) | [`output/cost_reliability_report.md`](output/cost_reliability_report.md) |
| Observability | Every node + LLM call traced to Langfuse, link embedded in the Slack approval message | [Tracing section](#tracing-langfuse-second-opinion-on-where-timecost-actually-goes) |

**Replay the actual pipeline yourself, right now, for $0** (demo mode —
every tool call hits a deterministic fixture instead of a paid API, but
every other code path — LangGraph orchestration, retries, cost tracking,
the interrupt/resume human-in-the-loop flow — is unmodified production
logic):

```bash
pip install -r requirements.txt
python scripts/seed_demo_run.py
```

What you'll see happen, in order, for each of the 5 seeded runs:

1. **Plan** — `planner` calls GPT-4o once per watchlist competitor to turn
   "Anthropic, OpenAI, Perplexity AI" into three *targeted* research
   angles (not a generic `f"{competitor} news"` template).
2. **Research (parallel fan-out)** — LangGraph's `Send` API dispatches
   one node per competitor that run concurrently (watch the interleaved,
   out-of-order log timestamps — that's the proof they aren't
   sequential), each doing real tool-calling + cheap-model summarization.
3. **Verify** — every claim gets re-checked against its source text by
   an independent judge call requiring 2+ corroborating sources before
   anything is marked "verified" — the exact logic the eval above scores.
4. **Human approval halt** — the graph checkpoints to SQLite and
   genuinely stops. The script prints `python -m src.approve_run <run_id>
   --approve` and then calls it for you, but in a real deployment a human
   does this from the Slack message (which now includes the Langfuse
   trace link for that run).
5. **Deliver (or don't)** — only on explicit approval does the report
   get sent; one of the 5 seeded runs is deliberately rejected, and you
   can watch it stop there instead of delivering anyway.

For the full, line-by-line annotated version of exactly this (every log
line explained): [`output/sample_run_log.md`](output/sample_run_log.md).
The report it produced: [`output/sample_report.md`](output/sample_report.md).

## Results (real numbers, not estimates)

Pulled directly from `db.reliability_summary()` against the SQLite run
ledger after 5 pipeline runs (full breakdown in
[`output/cost_reliability_report.md`](output/cost_reliability_report.md)):

| Metric | Value |
|---|---|
| Success rate | 60% (3 success / 1 rejected-by-human / 1 failed-and-recovered-gracefully) |
| Avg cost per run | **$0.0048** |
| Avg run duration | 0.9s (compute only; human approval wait is unbounded by design) |
| Projected monthly cost (weekday schedule) | **≈ $1.04/month** |
| Retry behavior under simulated API outage | 1 competitor branch failed after 3 retries; other 2 branches completed normally — the run still produced a usable report |

Regenerate these yourself: `python scripts/seed_demo_run.py` (zero cost,
no API keys needed).

### Production run history (GitHub Actions, real data)

The table above is a simulated demo run (`seed_demo_run.py`) measuring
per-run cost and latency in isolation. Separately, the actual GitHub
Actions schedule has now been running this pipeline unattended for
months. Pulled directly via `gh run list` against the live Actions
history (not a sample, not curated — every run on record as of this
writing):

| Metric | Value |
|---|---|
| Total logged runs | 47 (Aug 22 – Dec 22, 2026) |
| Scheduled (automated, weekday) runs | 44 |
| Scheduled run success rate | **44 / 44 (100%)** |
| Manual/bootstrap runs | 3 (2 success, 1 failure) |
| The one failure | First-ever run, same day the workflow was created (Aug 22) — fixed and re-run successfully 3 minutes later |

One honest gap: GitHub auto-disables a scheduled workflow after 60 days
without a commit to the repo, and that's exactly what happened between
Oct 22 and Dec 22 — the schedule went quiet, not because a run failed,
but because the repo itself was quiet. Fixed with a commit (resets the
inactivity clock) plus manually re-enabling the workflow, confirmed
working again via a fresh manual trigger today. This is a real,
observed failure mode of "run on a schedule forever" automation, so
it's documented here rather than smoothed over.

## Human-in-the-loop, verified by test

The claim "a human has to approve before delivery" is backed by an
automated test, not just a code comment:
`tests/test_graph.py::test_graph_pauses_for_human_approval` asserts the
graph halts with `human_approval` as the next node and no delivery has
happened; `test_graph_resumes_and_delivers_on_approval` and
`test_graph_rejection_does_not_deliver` assert delivery only happens on
an explicit "approved" resume, never on "rejected."

## Verification eval (precision/recall, held out, run once)

The judge in `verify_claim` decides what gets reported as fact. Its
accuracy is itself measured, not assumed: 32 real, hand-labeled claims
about this project's own default watchlist (OpenAI, Anthropic,
Perplexity AI), each backed by an independently source-checked real URL.

**Held-out result: 20/20 (100%), 95% Wilson CI 83.9%–100.0%** — run
against the live pipeline (real network fetch, real `gpt-4o-mini` judge
calls, no demo fixtures), frozen and run exactly once after a separate
12-claim dev set confirmed the eval harness itself was bug-free.

Full methodology, raw results, a documented judge-strictness finding
from the dev set, and an honest discussion of what this number does and
doesn't show (small-n confidence interval, the weakly-supported
"verified" class) are in [`eval/results.md`](eval/results.md).
Reproduce: `python eval/run_verification_eval.py --input eval/claims_heldout.csv --label heldout`.

## Stance classifier (second opinion)

The LLM judge in `verify_claim` is one opinion on whether a source supports
a claim. As a second, independent check, `tools/stance_classifier.py`
fine-tunes `distilbert-base-uncased` with a LoRA adapter (Hugging Face
`transformers` + `peft`) to classify a (claim, evidence) pair as
SUPPORTS / REFUTES / NEUTRAL — a small, non-LLM model answering the same
question the judge just answered, so a disagreement between the two is
visible instead of silently averaged into one number.

**Real, measured results** (training in [`stance_classifier/train.py`](stance_classifier/train.py),
full breakdown in [`stance_classifier/results.txt`](stance_classifier/results.txt)):
trained on a class-balanced, 3-way split of [CLIMATE-FEVER](https://github.com/tdiggelm/climate-fever-dataset)
(Diggelmann et al., 2020) — 1,920 train / 240 val / 240 test claim-evidence
pairs — the committed adapter scores **57.5% accuracy / 0.576 macro F1**
on the held-out test set (random baseline for 3 classes: ~33%).

```
SUPPORTS   precision=0.483  recall=0.609  f1=0.538  support=69
REFUTES    precision=0.646  recall=0.707  f1=0.675  support=75
NEUTRAL    precision=0.606  recall=0.448  f1=0.515  support=96
```

**Feature-flagged, not unconditionally live.** Loading `torch` +
`transformers` + `peft` and a ~268MB base model adds real install size and
time that isn't worth paying on every scheduled run, so it's off by
default:

```bash
pip install -r requirements.txt -r requirements-stance.txt
ENABLE_STANCE_CLASSIFIER=true python -m src.run --trigger manual
```

With the flag off (the default, including in CI and the scheduled
GitHub Actions run), `classify_stance` returns a clearly-labeled
`stance_source: "not_evaluated"` placeholder instead of raising — a
missing optional dependency degrades the signal, it never breaks
verification. See `tests/test_stance_classifier.py` for the regression
test covering that path, and `tools/stance_classifier.py`'s module
docstring for the full reasoning.

## Tracing (Langfuse, second opinion on where time/cost actually goes)

Every node already reports its own timing (`node_timings`) and every LLM
call already reports its own cost/tokens (the `llm_calls` SQLite table
behind the Results section above) -- `tools/tracing.py` mirrors both into
[Langfuse](https://langfuse.com) as a real trace per run, so a reviewer
can open one run and see a timeline of every node and every LLM call with
cost/latency/input/output attached, instead of only the aggregate numbers.

**Same feature-flag-degrades-gracefully pattern as the stance
classifier**, but gated on real credentials rather than a separate
`ENABLE_*` flag: set both `LANGFUSE_PUBLIC_KEY` and `LANGFUSE_SECRET_KEY`
(and `pip install -r requirements-tracing.txt`) to turn tracing on. Leave
either unset -- the default, including in CI and the scheduled GitHub
Actions run -- and every tracing call in `tools/tracing.py` is a silent
no-op: no network call, no import of the optional `langfuse` package, no
way for tracing to break or slow down a real run. See
`tests/test_tracing.py` for the regression tests covering both the
no-keys path and the keys-set-but-package-missing path.

**One improvement over the pattern used in a sibling project (Juno):**
Juno's tracing requires opening the Langfuse dashboard and manually
finding the right trace. Here, `tools/notifier.py` embeds the trace URL
directly in the Slack approval message (via `tracing.get_trace_url`), so
whoever is approving a run can inspect the exact node-by-node
cost/latency breakdown in one click, without leaving Slack.

## Productionizing notes

- Swap SQLite for Postgres (`src/db.py`) and use a hosted LangGraph
  checkpointer if this needs to run multi-instance.
- Add a dedicated news/filings API alongside Tavily for higher-stakes
  claims (funding amounts, executive changes).
- Add per-approver auth (currently a single shared `APPROVAL_SECRET`) if
  more than one person needs to approve reports.

## License

MIT
