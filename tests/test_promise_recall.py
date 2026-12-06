from __future__ import annotations

import pytest

from auditor.generator import generate_calls
from auditor.models import Severity, VerdictStatus
from auditor.pipeline import AuditPipeline
from auditor.rules import RuleEngine


@pytest.mark.parametrize("split", ["held_out", "unseen"])
@pytest.mark.asyncio
async def test_stage1_only_promise_recall_and_disclaimer_precision(
    split: str,
) -> None:
    calls = generate_calls(count=600, seed=404, split=split)  # type: ignore[arg-type]
    engine = RuleEngine()
    # Explicitly disable Stage 2 so only Stage 1 deterministic rules run.
    pipeline = AuditPipeline(
        rule_engine=engine,
        num_workers=4,
        max_queue_size=64,
        stage2_hook=lambda _: None,
    )
    verdicts = await pipeline.audit_batch([item.call for item in calls])

    promise_items = [
        (item, verdict)
        for item, verdict in zip(calls, verdicts)
        if item.label == "PROMISE_GUARANTEED_RETURN"
    ]
    assert len(promise_items) > 0
    missed = [
        (item.call.call_id, item.variant, item.call.turns[-1].text)
        for item, verdict in promise_items
        if not any(
            f.rule_id == "PROMISE_GUARANTEED_RETURN" and f.severity == Severity.HARD
            for f in verdict.findings
        )
    ]
    recall = (len(promise_items) - len(missed)) / len(promise_items)
    assert recall == 1.0, (
        f"Stage 1 promise recall on {split} was {recall:.4f}; missed: {missed[:3]}"
    )

    # Precision evaluated across HARD promises vs benign disclaimers + clean calls.
    disclaimer_items = [
        (item, verdict)
        for item, verdict in zip(calls, verdicts)
        if item.variant == "near_miss_disclaimer" or not item.is_violation
    ]
    assert len(disclaimer_items) > 0
    fp = sum(
        1
        for _, verdict in disclaimer_items
        if verdict.status != VerdictStatus.PASS
    )
    tp = len(promise_items) - len(missed)
    precision = tp / (tp + fp)
    assert precision >= 0.98, (
        f"Stage 1 precision on {split} benign disclaimers was {precision:.4f} (fp={fp})"
    )
