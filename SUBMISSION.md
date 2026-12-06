# Problem 4: Real-Time Call Transcript Compliance Auditor

- **Candidate Name:** Somya Paniya
- **Institution & Roll ID:** VIT Bhopal | 23BAI10140
- **GitHub Link:** https://github.com/SomyaPaniya/yubi-challenge-4
- **Target Commit Hash:** 4343ff2d3ce8faeaad8a90e6d18b4c3763455731

Code is identical to this commit; the final commit only records this hash.

## 1. Problem Definition
Financial support calls must be audited for agent PII leaks (credit cards, Aadhaar, PAN, OTP/CVV), guaranteed-return/risk-free claims, abuse, and disclosures (recording notice and identity verification before account details). Naive regexes miss adversarial obfuscations (homoglyphs, leetspeak, zero-width, spaced letters, spoken digits, split turns) and false-flag disclaimers or customer PII.

## 2. Solution Approach with Use Case
Deterministic-first, fail-closed compliance auditor (`yubi-challenge-4`) for banking transcripts. Stage 1 enforces YAML rules and a state machine on raw and normalized text; Stage 2 runs a hashed n-gram classifier to escalate residual risk without downgrading Stage 1.

## 3. User Interface Design
`python -m auditor.demo` emits a CLI JSON report (status/rule counts, precision/recall, p50/p95/p99 latency, shedding/timeouts, `AuditLog` integrity); `make bench` outputs `bench_results.md` and `bench_results.json`.

## 4. System Architecture & Technical Approach
- **Normalization (`normalize.py`):** NFKC, zero-width stripping, Cyrillic/Greek homoglyph folding, spaced-letter collapsing (preserving `"I"`/`"a"`), context-aware leetspeak folding (preserving PANs/4+ digit IDs), spoken digit conversion (`double`/`triple`, `oh`).
- **Stage 1 (`rules.py`, `default.yaml`):** Luhn cards, Verhoeff Aadhaar, PAN, OTP/CVV, generalized promise/zero-loss/numeric-commitment rules (clause-scoped exclusions), abuse, `AGENT` state transitions.
- **Stage 2 (`semantic.py`):** Stdlib hashed char 3–5 gram logistic regression (`16384` buckets) trained on `TRAIN`; escalation-only (`PASS` → `FLAG`).
- **Pipeline & Log (`pipeline.py`, `auditlog.py`):** Bounded `asyncio.Queue`, `N` workers, Stage 2 shedding under pressure, fail-closed `NEEDS_REVIEW` on timeouts/errors, hash-chained JSONL keyed by `sha256(call_id + transcript_hash + ruleset_version)`.

## 5. Invariants, Concurrency & Edge Conditions
Proven across 35 `pytest` tests:
- Stage 1 alone (Stage 2 disabled) hits `100%` recall on `HARD` promises in `held_out` and `unseen` (`600` calls each) with `>=0.98` precision on disclaimers, and retains `100%` Stage 1 recall when saturation sheds Stage 2.
- Timeouts/exceptions fail closed to `NEEDS_REVIEW`; Stage 2 never downgrades `BLOCK`.
- `50x` concurrent duplicates emit `1` record; `N` concurrent unique calls emit `N` records passing `verify_integrity()`.
- Deterministic verdicts; 5,000-call burst stays within queue bounds (`<=128`) at `p99 < 50ms`; edge cases pass (empty, 1MB, odd Unicode, 1-turn, late disclosure).

**Blind generalization:** On an independent `blind` split of 600 synthetic calls with Stage 1 only (Stage 2 disabled), overall HARD recall was `0.8841` (`305/345`) and benign near-miss precision was `1.0000` (`fp=0`). Per-rule recall: `PII_CREDIT_CARD` `1.0000`, `PII_AADHAAR` `1.0000`, `PII_PAN` `1.0000`, `PII_OTP_CVV` `1.0000`, `SM_NO_IDENTITY_VERIFICATION` `1.0000`, `PROMISE_GUARANTEED_RETURN` `0.9024` (`37/41`), `ABUSIVE_LANGUAGE` `0.2000` (`9/45`). PII rules generalize at 100%, while the abuse wordlist and promise phrase coverage are known weak points because Stage 1 is pattern-based and new insults or promise phrasings can slip past. Stage 2 and human review cover part of this gap; the fix at scale is a larger curated lexicon plus a learned classifier trained on real transcripts. Rules were developed with `held_out` visible and all data is synthetic, so `held_out`/`unseen` 100% figures describe the synthetic distribution, not real-world recall.

## 6. Empirical Benchmarks (Linux CI Run)
Environment: `Linux-7.0.0-1020-azure-x86_64`, Python `3.12.16`, `4` CPUs, `8` workers, `seed=2026`, `27.299s` runtime, target `100k/day = 1.1574/s` (3 repeats, >=1,000 calls/run):

| Scenario | Arrivals | Calls | Busy Throughput | Headroom | p50/p95/p99/max (ms) | Queue | Shed |
| --- | --- | ---: | ---: | ---: | --- | ---: | ---: |
| `steady_load_100k_day` | simulated (1.16/s) | 1000 | 554.21±2.64/s | 478.84x | 1.75/2.49/2.55/2.88 | 8.0/64 | 0.0% |
| `10x_peak` | simulated (11.57/s) | 1000 | 548.20±2.41/s | 473.65x | 1.77/2.50/2.56/2.76 | 8.0/64 | 0.0% |
| `saturating_burst` | wall-clock unpaced | 1000 | 597.87±3.12/s | 516.56x | 1.69/2.46/2.55/5.08 | 4.0/8 | 16.5% |
| `max_throughput` | wall-clock unpaced | 1500 | 546.17±2.57/s | 471.89x | 1.79/2.51/2.57/3.16 | 8.0/256 | 0.0% |

Held-out (`1,200` calls): Auditor `P=1.000, R=1.000, F1=1.000` (`PROMISE_GUARANTEED_RETURN` `1.000/1.000/1.000`, `PII_AADHAAR` `0.979/1.000/0.989`) vs naive regex baseline `P=0.565, R=0.344, F1=0.428`.

## 7. Trade-Off Analysis & Scalability Limits
Stdlib n-grams avoid heavy ML runtimes (`p50=1.79ms` on Linux). Limits at **1M calls/day** (`11.57/s` avg, `~116/s` peak): (1) **timeout limit:** Stage 1/2 run inline, so `asyncio.wait_for` cannot interrupt a CPU-bound call, and Python threads cannot be killed; (2) **1M/day bottlenecks:** single-process GIL contention and single-writer `AuditLog` (`threading.Lock`, hash chain, `os.fsync`). **Remediation:** Kafka-style queue, sharded process-pool workers, partitioned audit log.

## 8. AI Assistance Audit Log
- **Tools Used:** Antigravity, Claude, and Gemini.
- **Bugs Fixed (`AI_LOG.md`):**
  1. **Leetspeak edge cases (`guar@n733`, `l0$3`, `1234F`, `@$sh0le`):** Fixed via `_LEET_TOKEN_RE`, `\d{4,}`, and `alpha_count >= 1` with leet symbols (`normalize.py`).
  2. **1MB neutral false-flag & latency (`11.6s`, `score=0.820`):** Deduplicated n-grams before `crc32`, expanded to `16384` buckets (`l2=1e-3`), diversified `TRAIN` clean prose (`semantic.py`, `generator.py`).
  3. **`PII_AADHAAR` card-prefix match (`fp=3`):** Tightened boundaries to `(?<![\d\-])...(?![ \-,]?\d)` (`default.yaml`).
