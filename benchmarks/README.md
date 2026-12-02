# Benchmark methods and results

## One-command offline suite

Run `python3 benchmarks/run.py` from the root. It uses only the standard library, synthetic or sanitized recorded inputs, and a temporary ledger. [Recorded results](results.json) include timing as observed on the development machine. Re-running changes timing fields. The recorded outputs and assertions are deterministic for inputs, code and evaluation date.

| Test | Method | Reference observation |
| --- | --- | --- |
| Detector | Compare labeled path/rule pairs across a Vercel/Next.js fixture and a separate Cloudflare/Python fixture with negative examples. Five scans of each. | 9 true positives, 0 false positives, 0 false negatives within these fixtures. Tiny sample and rules informed fixture design. |
| Financial scaling | Compare response hashes and counted origin reads and bytes for the same requested IDs. Fit the equation on warm traffic, then apply it unchanged to a disjoint cold-key mix. | Exact for the in-sample warm replay. Underestimated cold bytes by ~96%. See the storm scenario to bound cold-miss behavior. |
| Runtime ceiling | Three SQLite trials, 250 attempts and 12 threads, each action reserving 10 units of a 1,000-unit envelope. | 100 admitted, 150 deferred, zero reserved units above the ceiling. Median recorded batch time about 303 ms including contention and durability. |
| Ambleout | Re-gate archived measured HTTP replays with a simulated CDN. Import separate live Vercel aggregates as evidence. | All four baseline workloads fail and all four current workloads pass. [Case study](../docs/ambleout.md) |

Synthetic source fixtures cover polling, excessive selection, forced rendering, image work, unbounded calls, AI calls, loop queries and cache bypass. They use no live traffic. The trial has no invoice or deployment ground truth. The warm result is a calibration check. The cold stress scenario also uses the warm payload average, so changed payload distributions can still move the estimate.

## Shared PostgreSQL ledger

With local `initdb` and `pg_ctl` on PATH and Psycopg 3 installed in a test environment, run `python3 benchmarks/check_postgres.py`. This starts a throwaway local cluster on a private Unix socket and closes it after the run. [Recorded PostgreSQL result](postgres-results.json) uses PostgreSQL 14.20 because it was available locally. Production deployments should use a supported version. Three independent governor instances sharing the cluster exercised concurrent reservation, replay rejection, and settlement releasing headroom. Regional network overhead and failover require separate tests.

Add `--batch` to test groups of five on the same PostgreSQL scenario. The recorded run also admitted 10 of 50 before settlement and reserved zero units above the cap. [Grouped PostgreSQL result](postgres-batch-results.json)

Add `--settle-batch` to check concurrent settlements, identical receipt retries, a conflicting group's rollback and freeze on a recorded overrun. This also runs entirely on the throwaway PostgreSQL cluster. [Settlement result](postgres-settlement-results.json)

Run `python3 benchmarks/rsi_ledger_lifecycle.py --anchor 2f5403e --baseline 6687a82` to compare complete admission and settlement work for 48 jobs. The paired test uses both SQLite and PostgreSQL, with fresh and repeated work, single requests and groups of 16. It counts actual statements inside each ledger transaction and reports local medians separately. Psycopg 3 and PostgreSQL's `psql` are needed for the PostgreSQL part. [Lifecycle result](../rsi/evidence/batched-ledger-lifecycle-overhead.json)

Run with `--batch --in-flight` to exercise an in-flight cap across three workers. The recorded run admitted seven before settlement from 50 attempts against a budget that could cover ten. [In-flight result](postgres-in-flight-results.json)

## Matched coding-agent trials

```sh
python3 benchmarks/trials.py prepare /path/to/new-isolated-trial-directory --repetitions 5
```

Run the same `TASK.md` in each generated workspace, in the randomized order in `order.json`. Use a fresh session, identical model/version, identical permissions, no global Frugal installation and no account or infrastructure credentials. Isolate each run, and keep paid agent execution opt-in. The harness prepares workspaces and invokes no agents. Run only candidates you have reviewed or isolated.

- **A** has the task and application.
- **B** also has the skill instructions and references, with executable tools and price book withheld.
- **C** includes the complete skill and local tools.

Add `--prior <local-git-ref>` to include **D** with a conventional static checklist and **E** with a pinned previous version of Frugal. The prepared order records the commit for E. Align the runtime and model across arms. The harness measures code execution and output, and it does not estimate token use from bytes.

Use `python3 benchmarks/trials.py measure /path/to/a/workspace` in the chosen clean execution environment. It compares functional output and data mutations to the reference, counts origin bytes and calls on warm, high-cardinality, and mutation-heavy traces, and records median local latency across three repetitions. Keep treatment hidden from reviewers when scoring. Record model, tool and skill activation, tokens, time, exit status, output diffs and errors before inspecting outcomes. Capture token counts from the client and retain failures and missing measurements. Report distributions and paired differences by repetition. The measure command executes the candidate's Python, so run it under your ordinary untrusted-code controls.

Comparative agent outcomes, skill activation rates, invoice accuracy, hosted load-test results and client token overhead remain unmeasured. No paid trials were run. A comparison against Infracost is only meaningful on common IaC inputs with explicit usage assumptions. The current fixtures isolate application-level resources that can change while Terraform plans stay identical.


## Improvement experiments

The independent [scan and forecast runner](rsi.py) and [compact-report runner](rsi_context.py) compare a named candidate against a frozen evaluation. [The history](../docs/rsi.md) lists runnable commands, local overhead and rejected work.

For new paired experiments, [the shared runner](frozen.py) takes the measurement and comparison functions. Freeze the protocol, harness and any supplemental fixtures before measuring. Use `--anchor <ref> --baseline-only` to collect baseline rows and commit them under `rsi/evidence/<suite>-baseline.json`. Candidate runs take `--anchor <ref> --baseline <ref>` and read that report from the specified Git revision. Register the runner and its two shared modules as frozen inputs in the verifier along with experiment-specific dependencies.
