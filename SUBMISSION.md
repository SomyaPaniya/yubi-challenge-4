# Problem 4: Real-Time Call Transcript Compliance Auditor

- **Candidate Name:** Somya Paniya
- **Institution & Roll ID:** VIT Bhopal | 23BAI10140
- **GitHub Link:** https://github.com/SomyaPaniya/yubi-challenge-4
- **Target Commit Hash:** [FINAL_SHA]

## 1. Problem Definition
Financial support calls must be audited for agent PII leaks (credit cards, Aadhaar, PAN, OTP/CVV), guaranteed-return or risk-free claims, abusive language, and procedural disclosures (recording notice and identity verification before account details). Naive regex scanners miss adversarial obfuscations—homoglyphs, leetspeak, zero-width characters, spaced letters, spoken digits, and split-turn leaks—while false-flagging benign disclaimers and customer-spoken PII.

## 2. Solution Approach with Use Case
We built a deterministic-first, fail-closed compliance auditor (`yubi-challenge-4`) for retail banking and wealth support transcripts. Stage 1 enforces YAML-driven rules and a chronological per-call state machine across raw and normalized text. Stage 2 uses a hashed char n-gram classifier to escalate residual risk without downgrading Stage 1 hits.

## 3. User Interface Design
Operators receive the CLI JSON audit report from `python -m auditor.demo` (counts by status/rule, precision/recall, p50/p95/p99 latency, shedding/timeouts, and `AuditLog` integrity), plus `make bench` producing `bench_results.md` and `bench_results.json`.

## 4. System Architecture & Technical Approach
- **Normalization (`normalize.py`):** NFKC, zero-width stripping, Cyrillic/Greek homoglyph folding, spaced-letter collapsing (preserving `"I"` and `"a"`), context-aware leetspeak folding (preserving PANs and 4+ digit IDs), and spoken digit expansion (`double`/`triple`, contextual `oh`).
- **Stage 1 (`rules.py`, `rules/default.yaml`):** Validates cards (Luhn), Aadhaar (Verhoeff), PAN, OTP/CVV, generalized promise/zero-loss/numeric-commitment rules (clause-scoped disclaimer exclusions), abuse, and state transitions on `AGENT` turns and adjacent `AGENT` windows.
- **Stage 2 (`semantic.py`):** Stdlib hashed char 3–5 gram logistic regression (`16384` buckets) trained at startup on `TRAIN` calls; escalation-only (`PASS` → `FLAG`).
- **Pipeline & Log (`pipeline.py`, `auditlog.py`):** Bounded `asyncio.Queue` with `N` workers sheds Stage 2 under pressure, maps timeouts/exceptions to `NEEDS_REVIEW`, and writes hash-chained JSONL keyed by `sha256(call_id + transcript_hash + ruleset_version)`.

## 5. Invariants, Concurrency & Edge Conditions
Proven across 34 `pytest` tests:
- Stage 1 alone (Stage 2 disabled) achieves `100%` recall on `HARD` promises in `held_out` and `unseen` (`600` calls each) with `>=0.98` precision on benign disclaimers.
- Stage 1 retains `100%` recall on `HARD` violations when queue saturation sheds Stage 2.
- Timeouts/exceptions fail closed to `NEEDS_REVIEW`; Stage 2 never downgrades `BLOCK`.
- `50x` concurrent duplicates emit `1` record; `N` concurrent unique calls emit `N` records passing `verify_integrity()`.
- Deterministic verdicts; 5,000-call burst stays within queue bounds (`<=128`) at `p99 < 50ms`; edge cases pass (empty, 1MB, odd Unicode, 1-turn, late disclosure).

Rules were developed with the held_out split visible; the unseen split was written separately, but all data is synthetic, so the 100% recall figures describe the synthetic distribution and not real call transcripts.

## 6. Empirical Benchmarks (Linux CI Run)
Environment: `Linux-7.0.0-1018-aws-x86_64`, Python `3.12.16`, `4` CPUs, `8` workers, `seed=2026`, `17.738s` runtime, target `100k/day = 1.1574/s` (3 repeats, >=1,000 calls/run):

| Scenario | Arrivals | Calls | Busy Throughput | Headroom | p50/p95/p99/max (ms) | Queue | Shed |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `steady_load_100k_day` | simulated (1.16/s) | 1000 | 846.77±1.19/s | 731.61x | 1.15/1.62/1.66/1.97 | 8.0/64 | 0.0% |
| `10x_peak` | simulated (11.57/s) | 1000 | 835.32±3.60/s | 721.72x | 1.16/1.63/1.68/2.09 | 8.0/64 | 0.0% |
| `saturating_burst` | wall-clock unpaced | 1000 | 916.92±3.75/s | 792.22x | 1.10/1.60/1.64/4.01 | 4.0/8 | 16.5% |
| `max_throughput` | wall-clock unpaced | 1500 | 835.19±1.39/s | 721.61x | 1.17/1.63/1.66/1.72 | 8.0/256 | 0.0% |

Held-out (`1,200` calls): Auditor `P=1.000, R=1.000, F1=1.000` (`PROMISE_GUARANTEED_RETURN` `1.000/1.000/1.000`, `PII_AADHAAR` `0.979/1.000/0.989`) vs naive regex baseline `P=0.565, R=0.344, F1=0.428`.

## 7. Trade-Off Analysis & Scalability Limits
Stdlib n-grams avoid heavy ML runtimes (`p50=1.17ms` on Linux). Limits at **1M calls/day** (`11.57/s` avg, `~116/s` peak): (1) **timeout limit:** Stage 1/2 run inline, so `asyncio.wait_for` cannot interrupt a CPU-bound call, and Python threads cannot be killed; (2) **1M/day bottlenecks:** single-process GIL contention and single-writer `AuditLog` (`threading.Lock`, global hash chain, `os.fsync`). **Remediation:** a Kafka-style queue feeding sharded process-pool workers and a partitioned audit log.

## 8. AI Assistance Audit Log
- **Tools Used:** Antigravity, Claude, and Gemini.
- **Bugs Fixed (`AI_LOG.md`):**
  1. **Leetspeak edge cases (`guar@n733`, `l0$3`, `1234F`, `@$sh0le`):** Punctuation stripping dropped `@`/`$`, `\d{3,}` skipped `733`, and `alpha_count >= 2` skipped `l0$3` → fixed via `_LEET_TOKEN_RE`, `\d{4,}`, and `alpha_count >= 1` with leet symbols (`normalize.py`).
  2. **1MB neutral text false-flag & latency (`11.6s`, `score=0.820`):** Repeated `crc32` hashing and missing clean `"customer support"` `TRAIN` prose → deduplicated n-grams before `crc32`, expanded to `16384` buckets (`l2=1e-3`), and diversified `TRAIN` templates (`semantic.py`, `generator.py`).
  3. **`PII_AADHAAR` card-prefix match (`fp=3`):** `(?!\d)` matched 12-digit prefixes of hyphenated cards → tightened boundaries to `(?<![\d\-])...(?![ \-,]?\d)` (`default.yaml`).
