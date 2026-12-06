# Problem 4: Real-Time Call Transcript Compliance Auditor

- **Candidate Name:** `[CANDIDATE_NAME]`
- **Institution & Roll ID:** `[INSTITUTION] | [ROLL_ID]`
- **GitHub Link:** `[GITHUB_REPO_URL]`
- **Target Commit Hash:** `[TARGET_COMMIT_HASH]`

## 1. Problem Definition
Financial customer-support calls must be audited for agent PII leaks (credit cards, Aadhaar, PAN, OTP/CVV), guaranteed-return or risk-free claims, abusive language, and procedural disclosures (recording notice and identity verification prior to sharing account details). Naive regex scanners miss adversarial obfuscations—homoglyphs, leetspeak, zero-width characters, spaced letters, spoken numbers, and split-turn leaks—while flagging benign disclaimers and customer-spoken PII.

## 2. Solution Approach with Use Case
We built a two-stage, fail-closed compliance auditor (`yubi-challenge-4`) tailored to retail banking and wealth support transcripts. Stage 1 enforces deterministic YAML-driven rules and a per-call state machine across both raw and adversarially normalized text. Stage 2 applies a lightweight hashed character n-gram classifier to catch subtle linguistic risk that evades static patterns without ever downgrading Stage 1 hits.

## 3. User Interface Design
The primary operator interface is the structured CLI audit report emitted by `python -m auditor.demo` (JSON summary of call volume, elapsed time, counts by `VerdictStatus` and `rule_id`, held-out precision/recall, `p50`/`p95`/`p99` latency, shedding/timeout counters, and `AuditLog` integrity) alongside `make bench` producing `bench_results.md` and `bench_results.json` for regression tracking.

## 4. System Architecture & Technical Approach
- **Normalization (`normalize.py`):** Applies NFKC, strips zero-width characters, folds Cyrillic/Greek homoglyphs, collapses spaced-out letters (preserving `"I"` and article `"a"`), folds context-aware leetspeak (preserving PANs and multi-digit IDs), and converts spoken digit words (`double`/`triple`, contextual `oh`) to digits.
- **Stage 1 (`rules.py`, `rules/default.yaml`):** Validates cards with Luhn, Aadhaar with Verhoeff, PAN via regex, OTP/CVV, guaranteed-return promises (with clause-level disclaimer exclusions), abusive terms, and chronological state transitions on `AGENT` turns and adjacent `AGENT` windows.
- **Stage 2 (`semantic.py`):** Stdlib-only hashed char 3–5 gram logistic regression (`16384` buckets) trained at startup on seeded `TRAIN` generator output. Escalation-only (`PASS` → `FLAG`).
- **Pipeline & Log (`pipeline.py`, `auditlog.py`):** Bounded `asyncio.Queue` with `N` workers sheds Stage 2 under pressure, times out slow calls to `NEEDS_REVIEW`, and persists hash-chained JSONL records keyed by `sha256(call_id + transcript_hash + ruleset_version)`.

## 5. Invariants, Concurrency & Edge Conditions
Verified by 31 automated `pytest` tests (`tests/test_invariants.py`, `tests/test_edge.py`, `tests/test_adversarial.py`, `tests/test_rules_unit.py`):
- Stage 1 retains 100% recall on `HARD` violations even when queue saturation sheds Stage 2.
- Timeouts and exceptions fail closed to `NEEDS_REVIEW`.
- Stage 2 cannot downgrade `BLOCK` or `FLAG`.
- Concurrent duplicate writes (`50x`) produce 1 log entry; `N` unique concurrent writes produce `N` verified entries.
- Deterministic outputs across repeated runs; 5,000-call burst sustains `p99 < 50ms` within queue bounds.
- Edge cases tested: empty calls, 1MB transcripts, odd Unicode/RTL/emojis, 1-turn calls, and disclosures given *after* account details.

## 6. Empirical Benchmarks
Measured via `make bench` (`bench_results.json`, `seed=2026`, 8 workers, Windows 11, Python 3.14.5, 8 logical cores; total runtime `43.52s`, baseline `100k/day = 1.1574 calls/s`):
- **`steady_load_100k_day`:** `1.39 ± 0.00 calls/s` (`1.20x` headroom), `p50=5.53ms`, `p99=8.60ms`, queue `1.0/64`, `0.0%` shed.
- **`10x_peak`:** `11.85 ± 0.01 calls/s` (`10.24x` headroom), `p50=4.49ms`, `p99=7.60ms`, queue `1.0/64`, `0.0%` shed.
- **`saturating_burst`:** `419.09 ± 13.83 calls/s` (`362.09x` headroom), `p50=2.29ms`, `p99=4.65ms`, queue `4.0/8`, `20.75%` Stage 2 shed.
- **`max_throughput`:** `363.46 ± 10.84 calls/s` (`314.03x` headroom), `p50=2.71ms`, `p95=4.06ms`, `p99=4.87ms`, `max=6.38ms`, queue `8.0/256`.
- **Held-out (1,200 calls):** Auditor `P=1.000, R=0.962, F1=0.981` vs naive raw-regex baseline `P=0.586, R=0.309, F1=0.404`.

## 7. Trade-Off Analysis & Scalability Limits
Using stdlib hashed n-grams avoids heavy ML runtimes and keeps median latency under 3ms, while shedding Stage 2 protects Stage 1 SLA under spikes. At **1M calls/day** (`11.57 calls/s` average, `~116/s` at 10x peak), a single Python process remains under capacity on short calls (~363/s measured), but bottlenecks on: (1) GIL-bound CPU bursts from very long (1MB+) transcripts and (2) single-file `os.fsync` contention on `audit_log.jsonl`. Remediation: shard transcripts across multi-process workers (`ProcessPoolExecutor` or stateless pods behind Kafka) and batch-commit audit records to partitioned object/WAL storage.

## 8. AI Assistance Audit Log
- **Tools Used:** Antigravity AI coding assistant (scaffolding, module implementation, test authoring, and bug diagnosis).
- **Bugs Caught & Fixed (from `AI_LOG.md`):**
  1. Split-turn Aadhaar/PAN with connector prose missed by space-joining → added non-currency cross-turn fragment stitching (`rules.py`).
  2. Spaced-letter collapsing absorbed `"a"`/`"I"` (`"a moron"` → `"amoron"`) → preserved article/pronoun boundaries (`normalize.py`).
  3. Leetspeak mangled split PAN suffix `"1234F"` and stripped leading `@`/`$` (`"@$sh0le"`) → required `alpha_count >= 2`, added `_LEET_TOKEN_RE`, and exempted `\d{3,}` codes (`normalize.py`).
  4. 1MB neutral support text took 11.6s and false-flagged (`score=0.820`) → deduplicated n-gram strings before `crc32`, expanded to `16384` buckets, and diversified clean `TRAIN` support phrasing (`semantic.py`, `generator.py`).
  5. `PII_AADHAAR` matched 12-digit prefixes of hyphenated credit cards → tightened boundary lookahead/lookbehind (`default.yaml`).
