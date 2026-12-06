# Problem 4: Real-Time Call Transcript Compliance Auditor

- **Candidate Name:** Somya Paniya
- **Institution & Roll ID:** VIT Bhopal | 23BAI10140
- **GitHub Link:** https://github.com/SomyaPaniya/yubi-challenge-4
- **Target Commit Hash:** [FINAL_SHA]

## 1. Problem Definition
Financial support calls must be audited for agent PII leaks (credit cards, Aadhaar, PAN, OTP/CVV), guaranteed-return or risk-free claims, abusive language, and procedural disclosures (recording notice and identity verification before account details). Naive regex scanners miss adversarial obfuscations—homoglyphs, leetspeak, zero-width characters, spaced letters, spoken digits, and split-turn leaks—while false-flagging benign disclaimers and customer-spoken PII.

## 2. Solution Approach with Use Case
We built a deterministic-first, fail-closed compliance auditor (`yubi-challenge-4`) for retail banking and wealth support transcripts. Stage 1 enforces YAML-driven rules and a chronological per-call state machine across both raw and adversarially normalized text. Stage 2 applies a lightweight hashed character n-gram classifier to escalate subtle residual risk without ever downgrading Stage 1 hits.

## 3. User Interface Design
The primary interface is the structured CLI JSON report from `python -m auditor.demo` (call counts by `VerdictStatus` and `rule_id`, held-out precision/recall, `p50`/`p95`/`p99` latency, shedding/timeout counts, and `AuditLog` integrity), paired with `make bench` producing `bench_results.md` and `bench_results.json`.

## 4. System Architecture & Technical Approach
- **Normalization (`normalize.py`):** Applies NFKC, strips zero-width characters, folds Cyrillic/Greek homoglyphs, collapses spaced letters (preserving `"I"` and article `"a"`), folds context-aware leetspeak (preserving 4+ digit IDs and PANs), and converts spoken digit words (`double`/`triple`, contextual `oh`).
- **Stage 1 (`rules.py`, `rules/default.yaml`):** Validates credit cards (Luhn), Aadhaar (Verhoeff), PAN, OTP/CVV, generalized promise/zero-loss/numeric-commitment rules (with clause-level disclaimer exclusions), abusive terms, and state transitions on `AGENT` turns and adjacent `AGENT` windows.
- **Stage 2 (`semantic.py`):** Stdlib-only hashed char 3–5 gram logistic regression (`16384` buckets) trained at startup on seeded `TRAIN` calls; escalation-only (`PASS` → `FLAG`).
- **Pipeline & Log (`pipeline.py`, `auditlog.py`):** Bounded `asyncio.Queue` with `N` workers sheds Stage 2 under saturation, maps timeouts/exceptions to `NEEDS_REVIEW`, and writes hash-chained JSONL keyed by `sha256(call_id + transcript_hash + ruleset_version)`.

## 5. Invariants, Concurrency & Edge Conditions
Proven across 33 `pytest` tests (`test_promise_recall.py`, `test_adversarial.py`, `test_invariants.py`, `test_edge.py`, `test_rules_unit.py`):
- Stage 1 alone (Stage 2 disabled) achieves `100%` recall on `HARD` promises in both `held_out` and independent `unseen` splits, and `>= 0.98` precision on benign disclaimers.
- Stage 1 retains `100%` recall on `HARD` violations when queue saturation sheds Stage 2.
- Timeouts/exceptions fail closed to `NEEDS_REVIEW`; Stage 2 cannot downgrade `BLOCK` or `FLAG`.
- Concurrent `50x` duplicates emit `1` log record; `N` concurrent unique calls emit `N` records passing `verify_integrity()`.
- Deterministic verdicts; 5,000-call burst stays within queue bounds (`<= 128`) at `p99 < 50ms`.
- Edge cases pass: empty call, 1MB transcript, odd Unicode/RTL/emojis, 1-turn call, and late disclosure after account info.

## 6. Empirical Benchmarks (Linux CI Run)
Measured in GitHub Actions (`Linux-7.0.0-1020-azure-x86_64`, Python `3.12.16`, 4 cores, 8 workers, `seed=2026`, `35.5s` total; baseline `100k/day = 1.1574 calls/s`):
- **`steady_load_100k_day` (simulated arrivals at 1.16/s):** `1.39 ± 0.00 calls/s` (`1.20x` headroom), `p50=2.41ms`, `p99=2.88ms`, queue `1.0/64`, `0.0%` shed.
- **`10x_peak` (simulated arrivals at 11.57/s):** `11.89 ± 0.00 calls/s` (`10.27x` headroom), `p50=2.20ms`, `p99=2.84ms`, queue `1.0/64`, `0.0%` shed.
- **`saturating_burst` (unpaced burst):** `604.18 ± 1.63 calls/s` (`522.01x` headroom), `p50=1.66ms`, `p99=2.57ms`, queue `4.0/8`, `20.5%` Stage 2 shed.
- **`max_throughput` (unpaced burst):** `543.98 ± 2.72 calls/s` (`470.00x` headroom), `p50=1.78ms`, `p95=2.53ms`, `p99=2.60ms`, `max=2.90ms`, queue `8.0/256`.
- **Held-out (`1,200` calls):** Auditor `P=1.000, R=1.000, F1=1.000` (`PROMISE_GUARANTEED_RETURN` `1.000/1.000/1.000`; `PII_AADHAAR` `0.979/1.000/0.989`) vs naive raw-regex baseline `P=0.565, R=0.344, F1=0.428`.

## 7. Trade-Off Analysis & Scalability Limits
Stdlib hashed n-grams avoid GPU/ML runtime weight and hold Linux `p50` under `2ms`. Two limits emerge at **1M calls/day** (`11.57/s` average, `~116/s` peak): (1) **timeout limit:** Python threads cannot be forcibly killed and inline sync Stage 1/2 work only yields at `await` boundaries, so `asyncio.wait_for` cannot interrupt a stuck CPU-bound transcript mid-call; (2) **single-writer audit log bottleneck:** one `threading.Lock`, global hash chain, and `os.fsync` serialize all writes to one JSONL file. **Remediation:** place a Kafka-style durable queue before horizontally sharded workers running a `ProcessPoolExecutor` (enabling true worker killing and multi-core scaling) writing to a partitioned audit log.

## 8. AI Assistance Audit Log
- **Tools Used:** Antigravity, Claude, and Gemini.
- **Instructive Bugs Diagnosed & Fixed (`AI_LOG.md`):**
  1. **Leetspeak edge cases (`guar@n733`, `l0$3`, `1234F`, `@$sh0le`):** Outer punctuation stripped `@`/`$`, `\d{3,}` exempted `733`, and `alpha_count >= 2` skipped `l0$3` → fixed via `_LEET_TOKEN_RE`, `\d{4,}`, and `alpha_count >= 1` with leet symbols (`normalize.py`).
  2. **1MB neutral text false-flag & latency (`11.6s`, `score=0.820`):** Hashing ran 3.2M times before dedup and `TRAIN` lacked `"customer support"` clean templates → deduplicated n-grams before `crc32`, scaled to `16384` buckets (`l2=1e-3`), and diversified `TRAIN` clean prose (`semantic.py`, `generator.py`).
  3. **`PII_AADHAAR` matching credit-card prefixes (`fp=3`):** `(?!\d)` matched 12-digit prefixes of hyphenated 16-digit cards → tightened lookahead/lookbehind to `(?<![\d\-])...(?![ \-,]?\d)` (`default.yaml`).
