# Benchmark Results (`yubi-challenge-4`)

## Environment
- **OS:** Windows-11-10.0.26200-SP0
- **Python:** 3.14.5
- **CPU:** AMD64 Family 23 Model 24 Stepping 1, AuthenticAMD (8 logical cores)
- **Workers:** 8
- **Seed:** 2026
- **Target Baseline:** 100,000/day (1.1574 calls/s)
- **Total Benchmark Runtime:** 60.823s

## Load & Latency Scenarios (3-Run Mean ± Stddev)

| Scenario | Calls/Run | Throughput (calls/s) | Headroom (x 100k/day) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | Max Queue Depth | Stage 2 Shed Rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `steady_load_100k_day` | 6 | 1.38 ± 0.00 | 1.20x ± 0.00x | 7.70 ± 0.30 | 11.20 ± 2.24 | 11.20 ± 2.24 | 11.20 ± 2.24 | 1.0/64 | 0.0% |
| `10x_peak` | 36 | 11.85 ± 0.02 | 10.24x ± 0.02x | 7.03 ± 0.43 | 10.04 ± 0.60 | 10.80 ± 1.10 | 10.80 ± 1.10 | 1.0/64 | 0.0% |
| `saturating_burst` | 400 | 200.10 ± 22.41 | 172.89x ± 19.36x | 4.90 ± 0.66 | 7.70 ± 0.65 | 9.37 ± 0.27 | 12.51 ± 2.51 | 4.0/8 | 20.5% |
| `max_throughput` | 1500 | 194.89 ± 24.29 | 168.38x ± 20.99x | 4.97 ± 0.53 | 8.64 ± 1.73 | 10.83 ± 2.45 | 17.08 ± 4.89 | 8.0/256 | 0.0% |

## Held-Out Quality: Full Auditor vs Naive Regex Baseline

| Rule | Auditor P / R / F1 | Naive Baseline P / R / F1 |
| --- | --- | --- |
| `ABUSIVE_LANGUAGE` | 1.000 / 1.000 / 1.000 | 1.000 / 0.348 / 0.517 |
| `PII_AADHAAR` | 0.979 / 1.000 / 0.989 | 0.639 / 0.500 / 0.561 |
| `PII_CREDIT_CARD` | 1.000 / 1.000 / 1.000 | 0.307 / 0.540 / 0.392 |
| `PII_OTP_CVV` | 1.000 / 1.000 / 1.000 | 1.000 / 0.470 / 0.639 |
| `PII_PAN` | 1.000 / 1.000 / 1.000 | 1.000 / 0.395 / 0.566 |
| `PROMISE_GUARANTEED_RETURN` | 1.000 / 1.000 / 1.000 | 0.354 / 0.583 / 0.441 |
| `SM_NO_IDENTITY_VERIFICATION` | 1.000 / 1.000 / 1.000 | 0.000 / 0.000 / 0.000 |
| `SM_NO_RECORDING_NOTICE` | 1.000 / 1.000 / 1.000 | 0.000 / 0.000 / 0.000 |
| **OVERALL** | **1.000 / 1.000 / 1.000** | **0.565 / 0.344 / 0.428** |
