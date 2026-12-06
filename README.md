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

- **Run full test suite locally (33 tests):**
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

## Linux CI Highlights (`python:3.12-slim`)

- **Max throughput (unpaced burst):** `543.98 ± 2.72 calls/s` (`470.00x` headroom vs `100k/day = 1.1574/s`), `p50=1.78ms`, `p95=2.53ms`, `p99=2.60ms`, `max=2.90ms`.
- **Saturating burst (queue capacity 8):** `604.18 ± 1.63 calls/s`, `20.5%` Stage 2 shed rate, `100%` Stage 1 recall preserved.
- **Held-out quality (`1,200` calls):** Auditor `P=1.000 / R=1.000 / F1=1.000` (`PROMISE_GUARANTEED_RETURN` Stage 1 `1.000/1.000/1.000`) vs naive raw-regex baseline `P=0.565 / R=0.344 / F1=0.428`.

## Key Trade-Offs

- **Stdlib ML vs Transformer Inference:** Hashed char 3–5 gram logistic regression keeps container size minimal and Linux median latency at `1.78ms` without GPU/external weights.
- **Shedding Stage 2 Under Saturation:** Dropping Stage 2 when the bounded queue fills guarantees Stage 1 hard compliance checks never stall, accepting temporary soft-escalation blind spots under load.
- **Inline Workers vs Process Pool:** Running Stage 1/2 inline avoids thread-pool overhead on short calls, but threads cannot be forcibly killed on timeout and one JSONL `AuditLog` writer caps throughput at high scale (mitigated at 1M/day via Kafka-style queues, sharded `ProcessPoolExecutor` workers, and partitioned logs).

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
    ├── test_edge.py
    ├── test_invariants.py
    ├── test_normalize.py
    ├── test_promise_recall.py
    ├── test_rules_unit.py
    ├── test_smoke.py
    └── test_smoke_core.py
```
