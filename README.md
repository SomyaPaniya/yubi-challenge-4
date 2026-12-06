# yubi-challenge-4

Deterministic-first, fail-closed financial call transcript compliance auditor in Python 3.12.

## Architecture

```text
+-------------+     +---------------------+     +--------------------------+
| Call Stream | --> | Bounded Async Queue | --> | N Async Workers          |
| (JSON/Turns)|     | (maxsize, backpres) |     |  per-call timeout + try  |
+-------------+     +---------------------+     +------------+-------------+
                                                             |
            +------------------------------------------------+
            v
+----------------------------------------+      +--------------------------+
| Stage 1: Deterministic RuleEngine      |      | Stage 2: Semantic Risk   |
| (ALWAYS RUNS - never shed)             | PASS | (Hashed 3-5g LogReg)     |
| - normalize_text(): NFKC, zero-width,  +----->| - Escalate PASS -> FLAG  |
|   homoglyphs, leet, spaced, spoken     |      | - Shed under queue press |
| - YAML rules: Luhn, Verhoeff, PAN,     |      +------------+-------------+
|   OTP/CVV, promises, abuse, state-mach |                   |
+-------------------+--------------------+                   |
                    | HARD/SOFT                              |
                    v                                        v
             +----------------------------------------------------+
             | Verdict (PASS | FLAG | BLOCK | NEEDS_REVIEW)       |
             +-------------------------+--------------------------+
                                       v
             +----------------------------------------------------+
             | AuditLog: Append-only hash-chained JSONL           |
             | sha256(call_id + transcript_hash + ruleset_ver)    |
             +----------------------------------------------------+
```

## Execution Flow

1. **Startup:** `RuleEngine` loads YAML rules from `src/auditor/rules/`; `SemanticClassifier` trains stdlib-only hashed char 3–5 gram logistic regression on seeded `TRAIN` generator calls (`seed=42`).
2. **Ingestion & Backpressure:** `AuditPipeline` enqueues calls into a bounded `asyncio.Queue(maxsize)`. `N` worker coroutines dequeue items and track queue depth.
3. **Stage 1 (Deterministic, Always Runs):** Every turn is normalized (`normalize_text`) and checked on both `raw` and `normalized` text (plus adjacent `AGENT` windows) against Luhn/Verhoeff validators, generalized promise/abuse regexes, and the per-call state machine (recording notice and identity verification before account details).
4. **Stage 2 (Semantic, Sheddable):** Runs only if Stage 1 returned `PASS` and queue depth is below the shed threshold. It can only escalate `PASS` → `FLAG`.
5. **Fail-Closed & Audit Log:** Timeouts or exceptions yield `NEEDS_REVIEW`. `AuditLog.append` atomically writes hash-chained JSONL entries guarded by a lock, configurable `fsync`, and idempotency keys.

## Quickstart (One-Command Run)

```bash
docker build -t yubi4 . && docker run --rm yubi4
```

## Commands

- **Run full test suite locally (35 tests):**
  ```bash
  make test
  ```
- **Run test suite inside the Docker container (matches CI):**
  ```bash
  docker run --rm yubi4 python -m pytest
  ```
- **Run reproducible benchmark suite locally (`bench_results.md` / `bench_results.json`):**
  ```bash
  make bench
  ```
- **Run benchmark inside the Docker container (matches CI):**
  ```bash
  mkdir -p "$PWD/out" && docker run --rm -v "$PWD/out:/app/out" -w /app/out yubi4 python -m auditor.bench
  ```
- **Build & run containerized demo (2,000 held-out calls):**
  ```bash
  make run
  ```

## Linux CI Highlights (`python:3.12-slim`, 4 CPUs, 8 workers, `seed=2026`, `27.299s`)

- **`steady_load_100k_day` (simulated arrivals at 1.16/s, 1,000 calls):** `554.21 ± 2.64 calls/busy s` (`478.84x` headroom), `p50=1.75ms`, `p99=2.55ms`, `0.0%` shed.
- **`10x_peak` (simulated arrivals at 11.57/s, 1,000 calls):** `548.20 ± 2.41 calls/busy s` (`473.65x` headroom), `p50=1.77ms`, `p99=2.56ms`, `0.0%` shed.
- **`saturating_burst` (wall-clock unpaced, 1,000 calls, queue cap 8):** `597.87 ± 3.12 calls/busy s` (`516.56x` headroom), `p50=1.69ms`, `p99=2.55ms`, `16.5%` Stage 2 shed, `100%` Stage 1 recall preserved.
- **`max_throughput` (wall-clock unpaced, 1,500 calls, queue cap 256):** `546.17 ± 2.57 calls/busy s` (`471.89x` headroom vs `100k/day`), `p50=1.79ms`, `p95=2.51ms`, `p99=2.57ms`, `max=3.16ms`.
- **Held-out quality (`1,200` calls):** Auditor `P=1.000 / R=1.000 / F1=1.000` (`PROMISE_GUARANTEED_RETURN` Stage 1 `1.000/1.000/1.000`, `PII_AADHAAR` `0.979/1.000/0.989`) vs naive raw-regex baseline `P=0.565 / R=0.344 / F1=0.428`.
- **Blind generalization (Stage 1 only, 600 calls):** Overall HARD recall `0.8841` (`305/345`), benign near-miss precision `1.0000` (`fp=0`); `PII_CREDIT_CARD` `1.0000`, `PII_AADHAAR` `1.0000`, `PII_PAN` `1.0000`, `PII_OTP_CVV` `1.0000`, `SM_NO_IDENTITY_VERIFICATION` `1.0000`, `PROMISE_GUARANTEED_RETURN` `0.9024` (`37/41`), `ABUSIVE_LANGUAGE` `0.2000` (`9/45`). PII rules generalize at 100%, while abuse wordlist and promise phrasing coverage are known pattern-based weak points covered partly by Stage 2/human review (and at scale by a larger curated lexicon + classifier trained on real transcripts). All synthetic splits measure synthetic-distribution behavior, not real-world recall.

## Key Trade-Offs

- **Stdlib ML vs Transformer Inference:** Hashed char 3–5 gram logistic regression keeps container size minimal and Linux median latency at `1.79ms` without GPU/external weights.
- **Shedding Stage 2 Under Saturation:** Dropping Stage 2 when the bounded queue fills guarantees Stage 1 hard compliance checks never stall, accepting temporary soft-escalation blind spots under load.
- **Inline Workers vs Process Pool:** Running Stage 1/2 inline avoids thread-pool overhead on short calls, but `asyncio.wait_for` cannot interrupt a CPU-bound call mid-execution, Python threads cannot be killed, and one `AuditLog` writer caps throughput at 1M calls/day (remediated via Kafka-style queues, sharded process-pool workers, and partitioned logs).

## Repository Layout

```text
.
├── .github/workflows/ci.yml
├── AI_LOG.md
├── Dockerfile
├── Makefile
├── README.md
├── SUBMISSION.md
├── bench_results.json
├── bench_results.md
├── pyproject.toml
├── requirements.txt
├── src/auditor/
│   ├── __init__.py
│   ├── auditlog.py
│   ├── bench.py
│   ├── demo.py
│   ├── generator.py
│   ├── models.py
│   ├── normalize.py
│   ├── pipeline.py
│   ├── rules.py
│   ├── semantic.py
│   └── rules/
│       └── default.yaml
└── tests/
    ├── test_adversarial.py
    ├── test_bench_smoke.py
    ├── test_blind.py
    ├── test_edge.py
    ├── test_invariants.py
    ├── test_normalize.py
    ├── test_promise_recall.py
    ├── test_rules_unit.py
    ├── test_smoke.py
    └── test_smoke_core.py
```
