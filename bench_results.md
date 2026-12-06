# Benchmark Results (`yubi-challenge-4`)

## Environment
- **OS:** Windows-11-10.0.26200-SP0
- **Python:** 3.14.5
- **CPU:** AMD64 Family 23 Model 24 Stepping 1, AuthenticAMD (8 logical cores)
- **Workers:** 8
- **Seed:** 2026
- **Target Baseline:** 100,000/day (1.1574 calls/s)
- **Total Benchmark Runtime:** 66.807s

## Load & Latency Scenarios (3-Run Mean ± Stddev)

| Scenario | Arrival Mode | Calls/Run | Throughput (calls/busy s) | Headroom (x 100k/day) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | Max Queue Depth | Stage 2 Shed Rate |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `steady_load_100k_day` | simulated arrivals | 1000 | 234.55 ± 8.27 | 202.65x ± 7.14x | 4.16 ± 0.11 | 6.46 ± 0.48 | 7.72 ± 1.22 | 12.00 ± 0.42 | 8.0/64 | 0.0% |
| `10x_peak` | simulated arrivals | 1000 | 227.80 ± 4.62 | 196.82x ± 4.00x | 4.27 ± 0.03 | 6.63 ± 0.22 | 8.67 ± 1.18 | 27.93 ± 25.78 | 8.0/64 | 0.0% |
| `saturating_burst` | wall-clock unpaced | 1000 | 226.90 ± 5.16 | 196.04x ± 4.46x | 4.13 ± 0.12 | 7.37 ± 0.36 | 9.55 ± 0.87 | 13.26 ± 3.21 | 4.0/8 | 16.5% |
| `max_throughput` | wall-clock unpaced | 1500 | 228.90 ± 8.26 | 197.77x ± 7.14x | 4.24 ± 0.22 | 6.83 ± 0.17 | 9.00 ± 0.14 | 12.90 ± 2.44 | 8.0/256 | 0.0% |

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
