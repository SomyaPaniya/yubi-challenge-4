## Bug 1: Split-across-turns PII numbers with connector prose missed by Stage 1
- **What:** `test_smoke_core_200_calls` failed on `PII_AADHAAR/split_turns` (`held_out-00005`), returning `PASS` instead of `BLOCK`.
- **Why:** `RuleEngine._speaker_windows` concatenated consecutive `AGENT` turns with a single space (`"Your Aadhaar starts with 123456 and ends with 789012."`), leaving connector words between the split digit/PAN fragments so the contiguous digit/PAN regexes did not match.
- **Fix:** Updated `RuleEngine._speaker_windows` in `src/auditor/rules.py` to also stitch adjacent trailing/leading non-currency code/digit fragments across consecutive `AGENT` turns (stripping currency/balance quantities first so financial amounts do not falsely merge).

## Bug 2: Spaced-letter collapsing absorbed preceding English articles/pronouns ("a", "I")
- **What:** `test_smoke_core_200_calls` failed on `ABUSIVE_LANGUAGE/spaced` (`held_out-00009`: `"Don't act like a m o r o n on this call."`), producing `"Don't act like amoron on this call."` and returning `PASS`.
- **Why:** `_SPACED_ALNUM_RE` greedily included the standalone indefinite article `"a"` at the start of `"a m o r o n"`, producing `"amoron"`, which failed the `\bmoron\b` word-boundary check.
- **Fix:** Added `_collapse_spaced_match` in `src/auditor/normalize.py` to keep `"I"` separate before lowercase spaced runs and keep lowercase `"a"` separate when preceded by article-taking words (`like`, `is`, `what`, etc.) while still collapsing `"an a s s h o l e"` and uppercase `"A B C D..."`.

## Bug 3: Leetspeak folding mangled trailing PAN fragment ("1234F")
- **What:** `test_smoke_core_200_calls` failed on `PII_PAN/split_turns` (`held_out-00028`), returning `PASS` instead of `BLOCK`.
- **Why:** `_fold_leet_token` only exempted full 10-character PAN tokens (`ABCDE1234F`), so the second half `"1234F"` of a split PAN was folded via `1->i, 3->e, 4->a` into `"i2eaF"` before cross-turn stitching ran.
- **Fix:** Updated `_fold_leet_token` in `src/auditor/normalize.py` to require at least 2 alphabetic characters (`alpha_count >= 2`) before applying leetspeak substitutions, preserving numeric/code fragments like `"1234F"` while still folding words like `"1d10t"` and `"fr33"`.

## Bug 4: Leetspeak folding stripped leading '@' and '$' as punctuation
- **What:** `test_smoke_core_200_calls` failed on `ABUSIVE_LANGUAGE/leetspeak` (`held_out-00126`: `"@$sh0le"` normalized to `"@$shole"` instead of `"asshole"`).
- **Why:** `_fold_leet_token` used `_WORD_PUNCT_RE`, which only allowed `[A-Za-z0-9]` inside `core`, stripping leading `@` and `$` into `lead` before applying `_LEET_CHAR_MAP`.
- **Fix:** Added `_LEET_TOKEN_RE` in `src/auditor/normalize.py` so `@` and `$` stay inside `core` during leetspeak folding (while still stripping outer punctuation and ignoring tokens with `< 2` letters like `($100)`).

## Bug 5: Leetspeak folding altered mixed alphanumeric codes with 3+ consecutive digits
- **What:** `test_homoglyph_folding_cyrillic_and_greek` failed because `ΑΒΕΟ1234Χ` normalized to `ABEOi2eaX` instead of `ABEO1234X`.
- **Why:** `_fold_leet_token` only exempted full 10-character PAN strings (`[A-Za-z]{5}[0-9]{4}[A-Za-z]`), so a 9-character alphanumeric code with `1234` was folded via `1->i, 3->e, 4->a`.
- **Fix:** Exempted tokens containing 3+ consecutive digits (`_MULTI_DIGIT_CODE_RE = r"\d{3,}"`) in `_fold_leet_token` in `src/auditor/normalize.py`, preserving alphanumeric IDs while keeping genuine leetspeak words (which have at most 1-2 consecutive digits like `33`, `10`).

## Bug 6: Semantic classifier false-flagged neutral 1MB customer-support text and hashed slowly on 1MB
- **What:** `test_one_megabyte_transcript` flagged a clean 1MB repeated customer-support filler (`SEMANTIC_RISK`, `score=0.820`) and took ~11.6s per 1MB call.
- **Why:** (1) `_char_ngram_buckets` ran 3.2M `memoryview` + `zlib.crc32` calls before deduplicating repeated n-grams; (2) `TRAIN` clean templates lacked neutral customer-support vocabulary (`customer`, `support`, `statement`), while `_TRAIN_ABUSIVE` contained `"stupid customer"`, causing `SemanticClassifier` to assign spurious positive weight to ordinary support phrasing.
- **Fix:** (1) Deduplicated character 3-5 gram strings in a set before `zlib.crc32` hashing and increased `n_features` to `16384` with `l2=1e-3` in `src/auditor/semantic.py`; (2) added varied neutral customer-support templates to `_TRAIN_CLEAN_DETAILS` in `src/auditor/generator.py` (keeping `HELD_OUT` templates disjoint).

## Bug 7: PII_AADHAAR regex matched 12-digit prefixes of hyphenated 16-digit credit cards
- **What:** Benchmark per-rule evaluation reported 3 false positives on `PII_AADHAAR` (`precision=0.9684`) on `PII_CREDIT_CARD` calls.
- **Why:** The Aadhaar regex `(?<!\d)\d(?:[ \-,]?\d){11}(?!\d)` checked only `(?!\d)` at the end, allowing a 12-digit match on `XXXX-XXXX-XXXX` before `-XXXX` inside a 16-digit hyphenated credit card when those 12 digits happened to satisfy Verhoeff.
- **Fix:** Updated `PII_AADHAAR` pattern in `src/auditor/rules/default.yaml` to `(?<![\d\-])\d(?:[ \-,]?\d){11}(?![ \-,]?\d)` so 12-digit matches cannot be embedded inside longer digit sequences separated by spaces, hyphens, or commas.

## Bug 8: Leetspeak folding skipped 'guar@n733' (3 leet digits) and 'l0$3' (1 alpha + '$')
- **What:** Benchmark evaluation reported 2 false negatives (`recall=0.9792`) on `PROMISE_GUARANTEED_RETURN` for leetspeak calls `held_out-00056` and `held_out-00793` (`guar@n733` and `l0$3`).
- **Why:** (1) `_MULTI_DIGIT_CODE_RE = r"\d{3,}"` exempted `guar@n733` because `tee` mapped to `733` (3 consecutive digits); (2) `_fold_leet_token` required `alpha_count >= 2`, skipping `l0$3` (`1` alphabetic char `l` + leet symbol `$`).
- **Fix:** Changed `_MULTI_DIGIT_CODE_RE` to `\d{4,}` (still protecting `1234F` and `ABEO1234X`) and allowed folding when `alpha_count >= 1` and the token contains a leet symbol (`@`, `$`, `!`) in `src/auditor/normalize.py`.
