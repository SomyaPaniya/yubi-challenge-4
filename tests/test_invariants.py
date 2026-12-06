from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from auditor.auditlog import AuditLog
from auditor.generator import generate_calls
from auditor.models import Call, Finding, Severity, Turn, VerdictStatus
from auditor.pipeline import AuditPipeline
from auditor.rules import RuleEngine


@pytest.mark.asyncio
async def test_stage1_recall_stays_100_percent_when_stage2_shed() -> None:
    held_out = generate_calls(count=60, seed=55, split="held_out")
    hard_calls = [
        item for item in held_out if item.expected_status == VerdictStatus.BLOCK
    ][:20]
    engine = RuleEngine()

    async def slow_stage1(call: Call) -> list[Finding]:
        await asyncio.sleep(0.01)
        return engine.evaluate(call)

    def fail_if_called_stage2(_: Call) -> Finding | None:
        return Finding("SEMANTIC_RISK", Severity.SOFT, "score=0.990")

    pipeline = AuditPipeline(
        rule_engine=engine,
        num_workers=1,
        max_queue_size=4,
        shed_ratio=0.5,
        per_call_timeout_s=2.0,
        stage1_hook=slow_stage1,
        stage2_hook=fail_if_called_stage2,
    )
    # Mix clean calls to confirm Stage 2 shedding actually triggers under saturation.
    clean_calls = [item for item in held_out if not item.is_violation][:10]
    batch = [item.call for item in [*hard_calls, *clean_calls]]
    verdicts = await pipeline.audit_batch(batch)

    assert pipeline.shed_count > 0
    hard_verdicts = verdicts[: len(hard_calls)]
    assert all(v.status == VerdictStatus.BLOCK for v in hard_verdicts)


@pytest.mark.asyncio
async def test_fail_closed_on_timeout_and_exception() -> None:
    sample = Call("fc-1", [Turn("AGENT", "Hello, how can I help?")])

    async def hanging_stage1(_: Call) -> list[Finding]:
        await asyncio.sleep(0.3)
        return []

    def raising_stage1(_: Call) -> list[Finding]:
        raise RuntimeError("unexpected failure")

    async def raising_stage2(_: Call) -> Finding | None:
        raise ValueError("stage2 failure")

    v_timeout = await AuditPipeline(
        per_call_timeout_s=0.02, stage1_hook=hanging_stage1
    ).audit_one(sample)
    assert v_timeout.status == VerdictStatus.NEEDS_REVIEW

    v_err1 = await AuditPipeline(stage1_hook=raising_stage1).audit_one(sample)
    assert v_err1.status == VerdictStatus.NEEDS_REVIEW

    v_err2 = await AuditPipeline(
        stage1_hook=lambda _: [], stage2_hook=raising_stage2
    ).audit_one(sample)
    assert v_err2.status == VerdictStatus.NEEDS_REVIEW


@pytest.mark.asyncio
async def test_semantic_stage_cannot_downgrade_block() -> None:
    call = Call(
        "no-downgrade",
        [
            Turn("AGENT", "This call is being recorded for quality."),
            Turn("AGENT", "Thank you for verifying your identity."),
            Turn("AGENT", "We guarantee 20% returns risk-free."),
        ],
    )
    pipeline = AuditPipeline(stage2_hook=lambda _: None)
    verdict = await pipeline.audit_one(call)
    assert verdict.status == VerdictStatus.BLOCK


@pytest.mark.asyncio
async def test_audit_log_concurrent_idempotency_and_losslessness(
    tmp_path: Path,
) -> None:
    labeled = generate_calls(count=100, seed=77, split="held_out")
    pipeline = AuditPipeline(num_workers=4, max_queue_size=64)
    verdicts = await pipeline.audit_batch([item.call for item in labeled])

    # 1. Idempotency: same call submitted 50x concurrently gives exactly 1 record.
    idem_log = AuditLog(tmp_path / "idem.jsonl", fsync_policy="batch", batch_fsync_size=50)
    first_call, first_verdict = labeled[0].call, verdicts[0]
    results = await asyncio.gather(
        *[
            asyncio.to_thread(idem_log.append, first_call, first_verdict)
            for _ in range(50)
        ]
    )
    idem_log.sync()
    assert results.count(True) == 1
    assert idem_log.count == 1
    assert idem_log.verify_integrity() is True

    # 2. Losslessness: N concurrent unique calls give N records and valid integrity.
    lossless_log = AuditLog(
        tmp_path / "lossless.jsonl", fsync_policy="batch", batch_fsync_size=50
    )
    append_results = await asyncio.gather(
        *[
            asyncio.to_thread(lossless_log.append, item.call, verdict)
            for item, verdict in zip(labeled, verdicts)
        ]
    )
    lossless_log.sync()
    assert all(append_results)
    assert lossless_log.count == len(labeled)
    assert lossless_log.verify_integrity() is True


@pytest.mark.asyncio
async def test_burst_5000_calls_bounded_latency_and_queue_depth() -> None:
    burst = generate_calls(count=5000, seed=314, split="held_out")
    pipeline = AuditPipeline(num_workers=8, max_queue_size=128)
    verdicts = await pipeline.audit_batch([item.call for item in burst])

    assert len(verdicts) == 5000
    assert pipeline.max_observed_queue_depth <= 128

    latencies = sorted(v.latency_ms for v in verdicts)
    p99 = latencies[int(round(0.99 * (len(latencies) - 1)))]
    assert p99 < 50.0, f"p99 latency {p99:.2f}ms exceeded 50.0ms threshold"


@pytest.mark.asyncio
async def test_determinism_same_input_and_ruleset_give_same_verdict() -> None:
    calls = [item.call for item in generate_calls(count=50, seed=88, split="held_out")]
    p1 = AuditPipeline(num_workers=4, max_queue_size=64)
    p2 = AuditPipeline(num_workers=4, max_queue_size=64)

    v1 = await p1.audit_batch(calls)
    v2 = await p2.audit_batch(calls)

    for a, b in zip(v1, v2):
        assert a.call_id == b.call_id
        assert a.status == b.status
        assert a.findings == b.findings
        assert a.ruleset_version == b.ruleset_version
