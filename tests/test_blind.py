from __future__ import annotations

import pytest

from auditor.generator import generate_calls
from auditor.models import Severity, VerdictStatus
from auditor.pipeline import AuditPipeline
from auditor.rules import RuleEngine


@pytest.mark.asyncio
async def test_blind_split_stage1_only_generalization() -> None:
    blind_calls = generate_calls(count=600, seed=707, split="blind")
    engine = RuleEngine()
    # Stage 2 disabled: measure Stage 1 deterministic generalization only.
    pipeline = AuditPipeline(
        rule_engine=engine,
        num_workers=4,
        max_queue_size=64,
        stage2_hook=lambda _: None,
    )
    verdicts = await pipeline.audit_batch([item.call for item in blind_calls])
    assert len(verdicts) == len(blind_calls)
    assert all(v.status != VerdictStatus.NEEDS_REVIEW for v in verdicts)

    hard_labels = sorted(
        {
            item.label
            for item in blind_calls
            if item.expected_status == VerdictStatus.BLOCK
        }
    )

    per_rule_recall: dict[str, tuple[int, int, float]] = {}
    missed_phrasings: set[tuple[str, str, str]] = set()
    total_hits = 0
    total_hard = 0

    for label in hard_labels:
        subset = [
            (item, verdict)
            for item, verdict in zip(blind_calls, verdicts)
            if item.label == label
        ]
        hits = sum(
            1
            for _, verdict in subset
            if any(
                f.rule_id == label and f.severity == Severity.HARD
                for f in verdict.findings
            )
        )
        total_hits += hits
        total_hard += len(subset)
        per_rule_recall[label] = (hits, len(subset), hits / len(subset))
        for item, verdict in subset:
            if not any(
                f.rule_id == label and f.severity == Severity.HARD
                for f in verdict.findings
            ):
                missed_phrasings.add(
                    (
                        label,
                        item.variant,
                        " | ".join(
                            t.text for t in item.call.turns if t.speaker == "AGENT"
                        ),
                    )
                )

    overall_hard_recall = total_hits / total_hard if total_hard else 0.0

    near_miss_items = [
        (item, verdict)
        for item, verdict in zip(blind_calls, verdicts)
        if not item.is_violation
    ]
    fp = sum(
        1 for _, verdict in near_miss_items if verdict.status != VerdictStatus.PASS
    )
    tp = sum(
        1
        for item, verdict in zip(blind_calls, verdicts)
        if item.expected_status == VerdictStatus.BLOCK
        and verdict.status == VerdictStatus.BLOCK
    )
    precision = tp / (tp + fp) if (tp + fp) else 0.0

    print("\n--- BLIND SPLIT STAGE-1-ONLY DIAGNOSTIC ---")
    for rule_id, (hits, total, rec) in per_rule_recall.items():
        print(f"  {rule_id}: {hits}/{total} (recall={rec:.4f})")
    print(f"  OVERALL HARD RECALL: {total_hits}/{total_hard} ({overall_hard_recall:.4f})")
    print(f"  BENIGN PRECISION: {precision:.4f} (fp={fp})")
    print(f"  DISTINCT MISSED PHRASINGS ({len(missed_phrasings)}):")
    for lbl, var, text in sorted(missed_phrasings):
        print(f"    - [{lbl}/{var}] {text}")

    assert precision >= 0.98, f"Benign precision {precision:.4f} below 0.98"
    assert overall_hard_recall >= 0.80, (
        f"Overall HARD recall {overall_hard_recall:.4f} below 0.80"
    )
