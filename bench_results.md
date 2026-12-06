# Benchmark Results (`yubi-challenge-4`)

## Environment
- **OS:** Windows-11-10.0.26200-SP0
- **Python:** 3.14.5
- **CPU:** AMD64 Family 23 Model 24 Stepping 1, AuthenticAMD (8 logical cores)
- **Workers:** 8
- **Seed:** 2026
- **Target Baseline:** 100,000/day (1.1574 calls/s)
- **Total Benchmark Runtime:** 43.52s

## Load & Latency Scenarios (3-Run Mean ± Stddev)

| Scenario | Calls/Run | Throughput (calls/s) | Headroom (x 100k/day) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | Max Queue Depth | Stage 2 Shed Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `steady_load_100k_day` | 6 | 1.39 ± 0.00 | 1.20x ± 0.00x | 5.53 ± 0.88 | 8.60 ± 1.54 | 8.60 ± 1.54 | 8.60 ± 1.54 | 1.0/64 | 0.0% |
| `10x_peak` | 36 | 11.85 ± 0.01 | 10.24x ± 0.01x | 4.49 ± 1.41 | 6.41 ± 1.66 | 7.60 ± 2.53 | 7.60 ± 2.53 | 1.0/64 | 0.0% |
| `saturating_burst` | 400 | 419.09 ± 13.83 | 362.09x ± 11.95x | 2.29 ± 0.06 | 3.60 ± 0.21 | 4.65 ± 0.69 | 7.96 ± 4.32 | 4.0/8 | 20.8% |
| `max_throughput` | 1500 | 363.45 ± 10.84 | 314.03x ± 9.37x | 2.71 ± 0.10 | 4.06 ± 0.16 | 4.87 ± 0.21 | 6.38 ± 0.38 | 8.0/256 | 0.0% |

## Held-Out Quality: Full Auditor vs Naive Regex Baseline

| Rule | Auditor P / R / F1 | Naive Baseline P / R / F1 |
| --- | --- | --- |
| `ABUSIVE_LANGUAGE` | 1.000 / 1.000 / 1.000 | 1.000 / 0.348 / 0.517 |
| `PII_AADHAAR` | 0.979 / 1.000 / 0.989 | 0.639 / 0.500 / 0.561 |
| `PII_CREDIT_CARD` | 1.000 / 1.000 / 1.000 | 0.307 / 0.540 / 0.392 |
| `PII_OTP_CVV` | 1.000 / 1.000 / 1.000 | 1.000 / 0.470 / 0.639 |
| `PII_PAN` | 1.000 / 1.000 / 1.000 | 1.000 / 0.395 / 0.566 |
| `PROMISE_GUARANTEED_RETURN` | 1.000 / 0.688 / 0.815 | 0.301 / 0.292 / 0.296 |
| `SM_NO_IDENTITY_VERIFICATION` | 1.000 / 1.000 / 1.000 | 0.000 / 0.000 / 0.000 |
| `SM_NO_RECORDING_NOTICE` | 1.000 / 1.000 / 1.000 | 0.000 / 0.000 / 0.000 |
| **OVERALL** | **1.000 / 0.962 / 0.981** | **0.586 / 0.309 / 0.404** |
