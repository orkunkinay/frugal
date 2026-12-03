# Frugal

**Make coding agents financially aware.**

[Project website](https://orkunkinay.github.io/frugal/) · [Website preview and publishing guide](docs/website.md)

Frugal is an open-source Agent Skill for financially aware software engineering. It helps an agent map code to billable resources, estimate what changes as traffic grows, test explicit financial limits, and reserve budget before expensive work runs. The analysis runs with Python's standard library and works offline.

| | What you get |
| --- | --- |
| **Understand** | Source-located cost signals, provider clues, entrypoints, imports, and candidate meters. |
| **Predict** | Explicit resource equations, dated pricing, scenario and sensitivity analysis, cycle forecasts, and trade-off comparisons. |
| **Prevent** | Versioned policies for money, bytes, requests, cache effectiveness, and regression thresholds. |
| **Control** | Standalone Python guardrail generation with weighted reservations, fallback actions, and a local or shared database ledger. |

## Install

Frugal supports Codex, Claude Code, and Agent Skills-compatible clients. You need Python **3.11+**. Git is used for installation from a clone and diff analysis.

For a checkout already on disk, run this from its root. It links this copy under the canonical skill name. Run it again after choosing a different checkout only after removing the old link.

```sh
python3 scripts/install.py --agent codex
python3 scripts/install.py --agent claude-code
```

Use `--project /path/to/project` for a project-local install. Update a linked install by updating the reviewed checkout. Remove it with the same command plus `--remove`. A restart or new session may be needed for skill discovery.

Once the repository revision is available to you on GitHub, the [Skills CLI](https://github.com/vercel-labs/skills) also supports repo-qualified installation:

```sh
npx skills add orkunkinay/frugal --skill frugal -a codex claude-code
```

Several unrelated projects publish under the name Frugal, including another `frugal` skill. Use `orkunkinay/frugal` or a reviewed local checkout. See the [research notes](docs/research.md) for known overlaps.

## Try it

Ask Codex **“Use $frugal to audit this repository for infrastructure costs.”** In Claude Code, invoke **`/frugal`** with the same task. Ask about a concrete change, like whether to replace polling with a cached snapshot under a monthly budget. Automatic activation depends on the client.

The tools also run on their own:

```sh
python3 scripts/frugal.py scan /path/to/project
python3 scripts/frugal.py scan /path/to/project --base main --json
python3 scripts/frugal.py trace /path/to/project app/api/catalog/route.ts
python3 scripts/frugal.py impact /path/to/project --base main
python3 scripts/frugal.py estimate examples/workload.json --as-of 2026-11-30
python3 scripts/frugal.py check examples/frugal.json examples/workload.json --kind projected --as-of 2026-11-30
python3 scripts/frugal.py forecast examples/series.json --as-of 2026-11-30
python3 scripts/frugal.py replay-cache examples/cache-trace.json
python3 scripts/frugal.py replay-revalidation examples/http-revalidation.json
python3 scripts/frugal.py frontier examples/frontier.json
```

The example models a Cloudflare Worker that receives 15 million requests. Cache misses execute the Worker, while hits still count toward its request meter. The central scenario models $6.50 for the declared scope. The example policy uses a $12 budget with $2 reserved, a cost per session limit, and a minimum cache fraction. Use a historical `--as-of` for reproducible samples. Omit it for a live policy run to check freshness against today's date.

## How it fits together

```mermaid
flowchart LR
    Repo[Repository and Git diff] --> Scan[Static discovery]
    Scan --> Graph[Evidence graph and findings]
    Graph --> Model[Per-path workload equations]
    Usage[Provider exports or local counters] --> Model
    Usage --> Forecast[Billing-cycle forecast]
    Book[Dated prices and local overrides] --> Model
    Book --> Forecast
    Model --> Check[Financial policy gate]
    Usage --> Check
    Configuration[Operation budgets and fallback rules] --> Guard[Generated application guard]
    Guard --> Ledger[(SQLite or existing PostgreSQL)]
    Guard --> Action[Execute, serve cached data, or defer]
```

A cost estimate answers a conditional question such as `requests × miss fraction × origin bytes`. The scan locates plausible contributors. Measurements establish execution and attribution. The price book applies rates to aggregate usage within a declared billing account. Every step retains its evidence or assumptions.

## What has been verified

Run `python3 -m unittest discover -s tests -v` and `python3 benchmarks/run.py`. Reference results:

- Nine labeled findings across two small repositories were detected with zero false positives in those fixtures. This suite gives a regression signal for the implemented rules.
- The warm-cache equation matched its synthetic replay. Reusing that estimate for a cold-key spike underestimated bytes by about 96%.
- A 12-thread SQLite run admitted 100 of 250 attempts under a 1,000-unit reservation budget with zero recorded overshoot. A separate local PostgreSQL run exercised the shared ledger across three governor instances.
- Ambleout's three listing routes accounted for 93.6% of outbound origin bytes in a live Vercel query. In the archived local replay, a 561-request human workload went from 480 to 9 simulated origin invocations and from 28.70 MB to 0.63 MB of origin transfer. Production savings remain unmeasured in this study.

Use `compare-workloads` for a projected comparison that matches demand and includes shifted costs. Use `marginal-price` to bound how much one operation could add to a bill given current usage and pricing tiers. [Comparison inputs](references/compare-workloads.md#compare-projected-workloads-at-matched-demand) · [Marginal pricing](references/model.md#price-the-next-operation)

See [benchmark methods and results](benchmarks/README.md) and the [Ambleout case study](docs/ambleout.md). The comparative Codex and Claude Code trials are prepared and unrun.

## How Frugal improves

The local improvement loop stores conditional lessons, rejected hypotheses, pinned benchmarks and a prioritised queue. Start with `python3 scripts/rsi.py plan`. For a narrow change you can use `scan <repo> --base <ref> --focus --brief 3` to read changed files and emit a compact report. [Improvement history and resumption](docs/rsi.md)

## Documentation

| Topic | Guide |
| --- | --- |
| Setup and activation | [Skill entrypoint](SKILL.md) · [Troubleshooting](docs/status.md#troubleshooting) |
| Provider data and catalog coverage | [Providers](references/providers.md) |
| Equations, pricing, and forecasts | [Model inputs](references/model.md) |
| Cost comparisons and delivery replays | [Compare workloads](references/compare-workloads.md) · [Replay delivery](references/delivery-replays.md) |
| Financial regression tests and CI | [Policy and baselines](references/policy.md) |
| Reservations, queues, and rollback | [Runtime integration](references/runtime.md) |
| Design and differentiation | [Research](docs/research.md) |
| Capability status | [Supported and experimental features](docs/status.md) |
| Access boundaries and contributions | [Contributing and security](CONTRIBUTING.md) |

MIT license. [LICENSE](LICENSE)
