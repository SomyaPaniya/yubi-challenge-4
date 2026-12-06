from __future__ import annotations

import asyncio
import json
import os
import platform
import re
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from auditor.generator import LabeledCall, generate_calls
from auditor.models import Call, VerdictStatus
from auditor.pipeline import AuditPipeline
from auditor.rules import RuleEngine
from auditor.semantic import SemanticClassifier

TARGET_DAILY_CALLS = 100_000
TARGET_CPS = TARGET_DAILY_CALLS / 86_400.0  # ~1.1574 calls/sec
DEFAULT_SEED = 2026


@dataclass(frozen=True, slots=True)
class RunMeasurement:
    calls: int
    arrival_mode: str
    target_arrival_rate_cps: float | None
    simulated_span_s: float | None
    elapsed_s: float
    throughput_cps: float
    headroom_x: float
    p50_ms: float
    p95_ms: float
    p99_ms: float
    max_ms: float
    max_queue_depth: int
    queue_capacity: int
    shed_count: int
    shed_rate: float


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(
        len(sorted_vals) - 1,
        max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))),
    )
    return sorted_vals[idx]


def _mean_std(values: list[float]) -> dict[str, float]:
    if not values:
        return {"mean": 0.0, "stddev": 0.0}
    mean_v = statistics.mean(values)
    std_v = statistics.stdev(values) if len(values) > 1 else 0.0
    return {"mean": round(mean_v, 4), "stddev": round(std_v, 4)}


async def _run_simulated_arrival_scenario(
    pipeline: AuditPipeline,
    calls: list[Call],
    rate_cps: float,
) -> tuple[list[float], float, float]:
    """Assign simulated arrival timestamps at rate_cps, process without sleeping, return latencies + busy_s + span_s."""
    arrival_timestamps_s = [idx / rate_cps for idx in range(len(calls))]
    simulated_span_s = arrival_timestamps_s[-1] if arrival_timestamps_s else 0.0
    start = time.perf_counter()
    verdicts = await pipeline.audit_batch(calls)
    busy_s = time.perf_counter() - start
    return [v.latency_ms for v in verdicts], busy_s, simulated_span_s


async def _run_burst_scenario(
    pipeline: AuditPipeline,
    calls: list[Call],
) -> tuple[list[float], float]:
    start = time.perf_counter()
    verdicts = await pipeline.audit_batch(calls)
    elapsed_s = time.perf_counter() - start
    return [v.latency_ms for v in verdicts], elapsed_s


def _measure_single_run(
    name: str,
    calls: list[Call],
    engine: RuleEngine,
    classifier: SemanticClassifier,
    num_workers: int,
    max_queue_size: int,
    shed_ratio: float = 0.75,
    rate_cps: float | None = None,
) -> RunMeasurement:
    pipeline = AuditPipeline(
        rule_engine=engine,
        semantic_classifier=classifier,
        num_workers=num_workers,
        max_queue_size=max_queue_size,
        shed_ratio=shed_ratio,
        per_call_timeout_s=5.0,
    )
    if rate_cps is not None:
        arrival_mode = "simulated arrivals"
        latencies, elapsed_s, simulated_span_s = asyncio.run(
            _run_simulated_arrival_scenario(pipeline, calls, rate_cps)
        )
        target_rate: float | None = round(rate_cps, 4)
        span_s: float | None = round(simulated_span_s, 2)
    else:
        arrival_mode = "wall-clock unpaced"
        latencies, elapsed_s = asyncio.run(_run_burst_scenario(pipeline, calls))
        target_rate = None
        span_s = None

    sorted_lat = sorted(latencies)
    throughput = len(calls) / elapsed_s if elapsed_s > 0 else 0.0
    headroom = throughput / TARGET_CPS
    shed_rate = pipeline.shed_count / len(calls) if calls else 0.0

    return RunMeasurement(
        calls=len(calls),
        arrival_mode=arrival_mode,
        target_arrival_rate_cps=target_rate,
        simulated_span_s=span_s,
        elapsed_s=elapsed_s,
        throughput_cps=throughput,
        headroom_x=headroom,
        p50_ms=_percentile(sorted_lat, 50.0),
        p95_ms=_percentile(sorted_lat, 95.0),
        p99_ms=_percentile(sorted_lat, 99.0),
        max_ms=sorted_lat[-1] if sorted_lat else 0.0,
        max_queue_depth=pipeline.max_observed_queue_depth,
        queue_capacity=max_queue_size,
        shed_count=pipeline.shed_count,
        shed_rate=shed_rate,
    )


def _aggregate_runs(runs: list[RunMeasurement]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "arrival_mode": runs[0].arrival_mode if runs else "wall-clock unpaced",
        "repeats": len(runs),
        "calls_per_run": runs[0].calls if runs else 0,
        "queue_capacity": runs[0].queue_capacity if runs else 0,
        "throughput_cps": _mean_std([r.throughput_cps for r in runs]),
        "headroom_vs_100k_day_x": _mean_std([r.headroom_x for r in runs]),
        "elapsed_s": _mean_std([r.elapsed_s for r in runs]),
        "latency_ms": {
            "p50": _mean_std([r.p50_ms for r in runs]),
            "p95": _mean_std([r.p95_ms for r in runs]),
            "p99": _mean_std([r.p99_ms for r in runs]),
            "max": _mean_std([r.max_ms for r in runs]),
        },
        "max_queue_depth": _mean_std([float(r.max_queue_depth) for r in runs]),
        "stage2_shed_rate": _mean_std([r.shed_rate for r in runs]),
    }
    if runs and runs[0].target_arrival_rate_cps is not None:
        out["target_arrival_rate_cps"] = runs[0].target_arrival_rate_cps
        out["simulated_span_s"] = runs[0].simulated_span_s
    return out


def _prf(tp: int, fp: int, fn: int) -> dict[str, float | int]:
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
    }


def _evaluate_naive_baseline(
    engine: RuleEngine,
    labeled: list[LabeledCall],
) -> tuple[dict[str, dict[str, float | int]], dict[str, float | int]]:
    """Naive baseline: single regex pass on raw text, no normalization, no validators."""
    raw_rules: list[tuple[str, list[re.Pattern[str]]]] = [
        (rule.rule_id, list(rule.patterns)) for rule in engine.rules
    ]
    rule_ids = sorted(
        {
            *[r.rule_id for r in engine.rules],
            engine.state_machine.missing_notice_rule_id,
            engine.state_machine.missing_verification_rule_id,
        }
    )
    stats: dict[str, list[int]] = {rid: [0, 0, 0] for rid in rule_ids}
    overall_tp = overall_fp = overall_fn = 0

    for item in labeled:
        raw_transcript = " ".join(t.text for t in item.call.turns)
        predicted_rules: set[str] = set()
        for rid, patterns in raw_rules:
            if any(p.search(raw_transcript) for p in patterns):
                predicted_rules.add(rid)

        for rid in rule_ids:
            actual = item.label == rid
            pred = rid in predicted_rules
            if pred and actual:
                stats[rid][0] += 1
            elif pred and not actual:
                stats[rid][1] += 1
            elif not pred and actual:
                stats[rid][2] += 1

        pred_any = bool(predicted_rules)
        if pred_any and item.is_violation:
            overall_tp += 1
        elif pred_any and not item.is_violation:
            overall_fp += 1
        elif not pred_any and item.is_violation:
            overall_fn += 1

    per_rule = {rid: _prf(*vals) for rid, vals in stats.items()}
    return per_rule, _prf(overall_tp, overall_fp, overall_fn)


def _evaluate_auditor_per_rule(
    engine: RuleEngine,
    classifier: SemanticClassifier,
    labeled: list[LabeledCall],
    num_workers: int,
) -> tuple[dict[str, dict[str, float | int]], dict[str, float | int]]:
    pipeline = AuditPipeline(
        rule_engine=engine,
        semantic_classifier=classifier,
        num_workers=num_workers,
        max_queue_size=max(256, len(labeled)),
    )
    verdicts = asyncio.run(pipeline.audit_batch([item.call for item in labeled]))

    rule_ids = sorted(
        {
            *[r.rule_id for r in engine.rules],
            engine.state_machine.missing_notice_rule_id,
            engine.state_machine.missing_verification_rule_id,
        }
    )
    stats: dict[str, list[int]] = {rid: [0, 0, 0] for rid in rule_ids}
    overall_tp = overall_fp = overall_fn = 0

    for item, verdict in zip(labeled, verdicts):
        fired = {f.rule_id for f in verdict.findings}
        for rid in rule_ids:
            actual = item.label == rid
            pred = rid in fired
            if pred and actual:
                stats[rid][0] += 1
            elif pred and not actual:
                stats[rid][1] += 1
            elif not pred and actual:
                stats[rid][2] += 1

        pred_any = str(verdict.status) != VerdictStatus.PASS
        if pred_any and item.is_violation:
            overall_tp += 1
        elif pred_any and not item.is_violation:
            overall_fp += 1
        elif not pred_any and item.is_violation:
            overall_fn += 1

    per_rule = {rid: _prf(*vals) for rid, vals in stats.items()}
    return per_rule, _prf(overall_tp, overall_fp, overall_fn)


def _render_markdown(results: dict[str, Any]) -> str:
    env = results["environment"]
    lines = [
        "# Benchmark Results (`yubi-challenge-4`)",
        "",
        "## Environment",
        f"- **OS:** {env['os']}",
        f"- **Python:** {env['python']}",
        f"- **CPU:** {env['cpu_processor']} ({env['cpu_count']} logical cores)",
        f"- **Workers:** {env['worker_count']}",
        f"- **Seed:** {env['seed']}",
        f"- **Target Baseline:** {TARGET_DAILY_CALLS:,}/day ({TARGET_CPS:.4f} calls/s)",
        f"- **Total Benchmark Runtime:** {results['total_runtime_s']}s",
        "",
        "## Load & Latency Scenarios (3-Run Mean ± Stddev)",
        "",
        "| Scenario | Arrival Mode | Calls/Run | Throughput (calls/busy s) | Headroom (x 100k/day) | p50 (ms) | p95 (ms) | p99 (ms) | max (ms) | Max Queue Depth | Stage 2 Shed Rate |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for name, data in results["scenarios"].items():
        lat = data["latency_ms"]
        tp = data["throughput_cps"]
        hr = data["headroom_vs_100k_day_x"]
        qd = data["max_queue_depth"]
        sr = data["stage2_shed_rate"]
        lines.append(
            f"| `{name}` | {data['arrival_mode']} | {data['calls_per_run']} | "
            f"{tp['mean']:.2f} ± {tp['stddev']:.2f} | "
            f"{hr['mean']:.2f}x ± {hr['stddev']:.2f}x | "
            f"{lat['p50']['mean']:.2f} ± {lat['p50']['stddev']:.2f} | "
            f"{lat['p95']['mean']:.2f} ± {lat['p95']['stddev']:.2f} | "
            f"{lat['p99']['mean']:.2f} ± {lat['p99']['stddev']:.2f} | "
            f"{lat['max']['mean']:.2f} ± {lat['max']['stddev']:.2f} | "
            f"{qd['mean']:.1f}/{data['queue_capacity']} | "
            f"{sr['mean'] * 100:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## Held-Out Quality: Full Auditor vs Naive Regex Baseline",
            "",
            "| Rule | Auditor P / R / F1 | Naive Baseline P / R / F1 |",
            "| --- | --- | --- |",
        ]
    )
    aud_rules = results["per_rule_comparison"]["auditor"]
    naive_rules = results["per_rule_comparison"]["naive_baseline"]
    for rid in sorted(aud_rules.keys()):
        a = aud_rules[rid]
        n = naive_rules[rid]
        lines.append(
            f"| `{rid}` | {a['precision']:.3f} / {a['recall']:.3f} / {a['f1']:.3f} | "
            f"{n['precision']:.3f} / {n['recall']:.3f} / {n['f1']:.3f} |"
        )

    ao = results["held_out_overall"]["auditor"]
    no = results["held_out_overall"]["naive_baseline"]
    lines.append(
        f"| **OVERALL** | **{ao['precision']:.3f} / {ao['recall']:.3f} / {ao['f1']:.3f}** | "
        f"**{no['precision']:.3f} / {no['recall']:.3f} / {no['f1']:.3f}** |"
    )
    lines.append("")
    return "\n".join(lines)


def run_benchmark(
    seed: int = DEFAULT_SEED,
    num_workers: int = 8,
    repeats: int = 3,
    steady_calls: int = 1000,
    peak_calls: int = 1000,
    burst_calls: int = 1000,
    throughput_calls: int = 1500,
    held_out_calls: int = 1200,
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Run all benchmark scenarios, held-out comparison, and write MD/JSON artifacts."""
    wall_start = time.perf_counter()
    target_dir = output_dir or Path(".")
    engine = RuleEngine()
    classifier = SemanticClassifier(train_seed=42)

    steady_pool = [
        item.call
        for item in generate_calls(count=steady_calls, seed=seed + 1, split="held_out")
    ]
    peak_pool = [
        item.call
        for item in generate_calls(count=peak_calls, seed=seed + 2, split="held_out")
    ]
    burst_pool = [
        item.call
        for item in generate_calls(count=burst_calls, seed=seed + 3, split="held_out")
    ]
    tp_pool = [
        item.call
        for item in generate_calls(
            count=throughput_calls, seed=seed + 4, split="held_out"
        )
    ]

    scenarios: dict[str, dict[str, Any]] = {}

    scenarios["steady_load_100k_day"] = _aggregate_runs(
        [
            _measure_single_run(
                "steady_load",
                steady_pool,
                engine,
                classifier,
                num_workers=num_workers,
                max_queue_size=64,
                rate_cps=TARGET_CPS,
            )
            for _ in range(repeats)
        ]
    )

    scenarios["10x_peak"] = _aggregate_runs(
        [
            _measure_single_run(
                "10x_peak",
                peak_pool,
                engine,
                classifier,
                num_workers=num_workers,
                max_queue_size=64,
                rate_cps=TARGET_CPS * 10.0,
            )
            for _ in range(repeats)
        ]
    )

    scenarios["saturating_burst"] = _aggregate_runs(
        [
            _measure_single_run(
                "saturating_burst",
                burst_pool,
                engine,
                classifier,
                num_workers=4,
                max_queue_size=8,
                shed_ratio=0.25,
                rate_cps=None,
            )
            for _ in range(repeats)
        ]
    )

    scenarios["max_throughput"] = _aggregate_runs(
        [
            _measure_single_run(
                "max_throughput",
                tp_pool,
                engine,
                classifier,
                num_workers=num_workers,
                max_queue_size=256,
                shed_ratio=0.95,
                rate_cps=None,
            )
            for _ in range(repeats)
        ]
    )

    held_out = generate_calls(count=held_out_calls, seed=seed + 5, split="held_out")
    auditor_rules, auditor_overall = _evaluate_auditor_per_rule(
        engine, classifier, held_out, num_workers=num_workers
    )
    naive_rules, naive_overall = _evaluate_naive_baseline(engine, held_out)

    total_runtime_s = round(time.perf_counter() - wall_start, 3)

    results: dict[str, Any] = {
        "environment": {
            "os": platform.platform(),
            "python": platform.python_version(),
            "cpu_processor": platform.processor() or platform.machine(),
            "cpu_count": os.cpu_count() or 1,
            "worker_count": num_workers,
            "seed": seed,
            "ruleset_version": engine.ruleset_version,
        },
        "target_100k_day_cps": round(TARGET_CPS, 4),
        "total_runtime_s": total_runtime_s,
        "scenarios": scenarios,
        "per_rule_comparison": {
            "auditor": auditor_rules,
            "naive_baseline": naive_rules,
        },
        "held_out_overall": {
            "auditor": auditor_overall,
            "naive_baseline": naive_overall,
        },
    }

    target_dir.mkdir(parents=True, exist_ok=True)
    json_path = target_dir / "bench_results.json"
    md_path = target_dir / "bench_results.md"
    json_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(_render_markdown(results), encoding="utf-8")
    return results


def main() -> None:
    results = run_benchmark()
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
