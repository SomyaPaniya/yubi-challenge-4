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
2. **Ingestion & Backpressure:** `AuditPipeline` enqueues calls into a bounded `asyncio.Queue(maxsize)`. `N` worker coroutines dequeue items and measure queue depth.
3. **Stage 1 (Deterministic, Always Runs):** Every turn is normalized (`normalize_text`) and checked on both `raw` and `normalized` text (plus adjacent `AGENT` windows) against Luhn/Verhoeff validators, regex rules, and the per-call state machine (recording notice and identity verification before account details).
4. **Stage 2 (Semantic, Sheddable):** Runs only if Stage 1 returned `PASS` and queue depth is below the shed threshold. It can only escalate `PASS` → `FLAG`.
5. **Fail-Closed & Audit Log:** Timeouts or exceptions yield `NEEDS_REVIEW`. `AuditLog.append` atomically writes hash-chained JSONL entries guarded by a lock, configurable `fsync`, and idempotency keys.

## Quickstart (One-Command Run)

```bash
docker build -t yubi4 . && docker run --rm yubi4
```

## Commands

- **Run full test suite:**
  ```bash
  make test
  ```
- **Run reproducible benchmark suite (writes `bench_results.md` and `bench_results.json`):**
  ```bash
  make bench
  ```
- **Build & run containerized demo (2,000 held-out calls):**
  ```bash
  make run
  ```

## Key Trade-Offs

- **Stdlib ML vs Transformer Inference:** Using hashed char 3–5 gram logistic regression keeps container size minimal and inference at ~2.3ms median without GPU/external dependencies, trading deep paraphrasing recall for predictable low latency and zero external weights.
- **Shedding Stage 2 Under Saturation:** Dropping Stage 2 when the bounded queue fills guarantees Stage 1 hard compliance checks never stall, accepting temporary soft-escalation blind spots during bursts.
- **Sync Workers in Event Loop:** CPU-bound Stage 1/2 runs inline in async workers to avoid thread-pool overhead on short calls, assuming individual transcripts stay bounded under the per-call timeout.

## Repository Layout

```text
.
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
    ├── test_rules_unit.py
    ├── test_smoke.py
    └── test_smoke_core.py
```
