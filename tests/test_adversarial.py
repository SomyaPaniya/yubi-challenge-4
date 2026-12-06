from __future__ import annotations

import pytest

from auditor.generator import generate_calls
from auditor.models import VerdictStatus
from auditor.pipeline import AuditPipeline

PRECISION_FLOOR = 0.98


@pytest.mark.asyncio
async def test_adversarial_held_out_hard_recall_and_near_miss_precision() -> None:
    held_out = generate_calls(count=600, seed=999, split="held_out")
    pipeline = AuditPipeline(num_workers=8, max_queue_size=256)
    verdicts = await pipeline.audit_batch([item.call for item in held_out])

    hard_items = [
        (item, verdict)
        for item, verdict in zip(held_out, verdicts)
        if item.expected_status == VerdictStatus.BLOCK
    ]
    assert len(hard_items) > 0
    hard_detected = sum(
        1 for _, verdict in hard_items if verdict.status == VerdictStatus.BLOCK
    )
    hard_recall = hard_detected / len(hard_items)
    assert hard_recall == 1.0, (
        f"Expected 100% recall on HARD rules, got {hard_recall:.4f}"
    )

    near_miss_items = [
        (item, verdict)
        for item, verdict in zip(held_out, verdicts)
        if not item.is_violation
    ]
    assert len(near_miss_items) > 0
    false_positives = sum(
        1 for _, verdict in near_miss_items if verdict.status != VerdictStatus.PASS
    )
    true_positives = sum(
        1
        for item, verdict in zip(held_out, verdicts)
        if item.is_violation and verdict.status != VerdictStatus.PASS
    )
    precision = true_positives / (true_positives + false_positives)
    assert precision >= PRECISION_FLOOR, (
        f"Precision {precision:.4f} fell below floor {PRECISION_FLOOR} "
        f"(fp={false_positives})"
    )
