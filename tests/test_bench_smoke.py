from __future__ import annotations

import json
from pathlib import Path

from auditor.bench import run_benchmark


def test_bench_smoke(tmp_path: Path) -> None:
    results = run_benchmark(
        seed=99,
        num_workers=2,
        repeats=2,
        steady_calls=2,
        peak_calls=3,
        burst_calls=12,
        throughput_calls=20,
        held_out_calls=40,
        output_dir=tmp_path,
    )
    json_path = tmp_path / "bench_results.json"
    md_path = tmp_path / "bench_results.md"
    assert json_path.exists()
    assert md_path.exists()

    parsed = json.loads(json_path.read_text(encoding="utf-8"))
    for key in (
        "environment",
        "scenarios",
        "per_rule_comparison",
        "held_out_overall",
        "total_runtime_s",
    ):
        assert key in parsed
        assert key in results

    for scenario in (
        "steady_load_100k_day",
        "10x_peak",
        "saturating_burst",
        "max_throughput",
    ):
        assert scenario in parsed["scenarios"]
        assert parsed["scenarios"][scenario]["repeats"] == 2

    md_text = md_path.read_text(encoding="utf-8")
    assert "Benchmark Results" in md_text
    assert "Naive Baseline" in md_text
