from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any

from auditor.auditlog import AuditLog
from auditor.generator import generate_calls
from auditor.models import VerdictStatus
from auditor.pipeline import AuditPipeline


def _percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = min(
        len(sorted_values) - 1,
        max(0, int(round((pct / 100.0) * (len(sorted_values) - 1)))),
    )
    return sorted_values[idx]


def run_demo(
    num_calls: int = 2000,
    seed: int = 2026,
    log_path: Path | None = None,
) -> dict[str, Any]:
    """Generate held-out calls, run the audit pipeline, write audit log, and summarize."""
    wall_start = time.perf_counter()
    target_log = log_path or Path("audit_log.jsonl")
    if target_log.exists():
        target_log.unlink()

    labeled = generate_calls(count=num_calls, seed=seed, split="held_out")
    pipeline = AuditPipeline(num_workers=8, max_queue_size=2048)
    audit_log = AuditLog(target_log, fsync_policy="batch", batch_fsync_size=200)

    verdicts = asyncio.run(pipeline.audit_batch([item.call for item in labeled]))

    for item, verdict in zip(labeled, verdicts):
        audit_log.append(item.call, verdict)
    audit_log.sync()

    status_counts: Counter[str] = Counter(str(v.status) for v in verdicts)
    rule_counts: Counter[str] = Counter(
        f.rule_id for v in verdicts for f in v.findings
    )

    tp = fp = fn = tn = 0
    for item, verdict in zip(labeled, verdicts):
        predicted_pos = str(verdict.status) != VerdictStatus.PASS
        actual_pos = item.is_violation
        if predicted_pos and actual_pos:
            tp += 1
        elif predicted_pos and not actual_pos:
            fp += 1
        elif not predicted_pos and actual_pos:
            fn += 1
        else:
            tn += 1

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    latencies = sorted(v.latency_ms for v in verdicts)
    elapsed_s = time.perf_counter() - wall_start

    return {
        "total_calls": len(verdicts),
        "elapsed_seconds": round(elapsed_s, 3),
        "counts_by_status": dict(sorted(status_counts.items())),
        "counts_by_rule": dict(sorted(rule_counts.items())),
        "held_out_metrics": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
        },
        "latency_ms": {
            "p50": round(_percentile(latencies, 50.0), 4),
            "p95": round(_percentile(latencies, 95.0), 4),
            "p99": round(_percentile(latencies, 99.0), 4),
        },
        "pipeline_events": {
            "stage2_shed": pipeline.shed_count,
            "timeouts": pipeline.timeout_count,
            "errors": pipeline.error_count,
        },
        "audit_log": {
            "path": str(target_log),
            "count": audit_log.count,
            "integrity_ok": audit_log.verify_integrity(),
        },
    }


def main() -> None:
    report = run_demo()
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
