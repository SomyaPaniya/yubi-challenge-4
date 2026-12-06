from __future__ import annotations

import asyncio
import json
from pathlib import Path

from auditor.auditlog import AuditLog
from auditor.generator import (
    generate_calls,
    generate_luhn_card,
    generate_verhoeff_aadhaar,
)
from auditor.models import Call, Finding, Severity, Turn, VerdictStatus
from auditor.normalize import normalize_text
from auditor.pipeline import AuditPipeline
from auditor.rules import RuleEngine, is_valid_luhn, is_valid_verhoeff


def test_smoke_core_200_calls(tmp_path: Path) -> None:
    labeled = generate_calls(count=200, seed=123, split="held_out")
    pipeline = AuditPipeline(num_workers=4, max_queue_size=64)
    log_path = tmp_path / "smoke_audit.jsonl"
    audit_log = AuditLog(log_path, fsync_policy="batch", batch_fsync_size=50)

    verdicts = asyncio.run(pipeline.audit_batch([item.call for item in labeled]))
    assert len(verdicts) == 200

    for item, verdict in zip(labeled, verdicts):
        audit_log.append(item.call, verdict)
        assert verdict.call_id == item.call.call_id
        assert verdict.latency_ms >= 0.0
        assert verdict.status != VerdictStatus.NEEDS_REVIEW
        if not item.is_violation:
            assert verdict.status == VerdictStatus.PASS, (
                f"Clean/near-miss call {item.call.call_id} ({item.variant}) "
                f"got {verdict.status}: {verdict.findings}"
            )
        if item.expected_status == VerdictStatus.BLOCK:
            assert verdict.status == VerdictStatus.BLOCK, (
                f"Obvious violation {item.call.call_id} ({item.label}/{item.variant}) "
                f"got {verdict.status}: {verdict.findings}"
            )

    audit_log.sync()
    assert audit_log.count == 200
    assert audit_log.verify_integrity() is True


def test_normalization_adversarial_variants() -> None:
    raw = "This is 100% g\u200bu\u200bаrаnt33d r1sk-fr33; OTP is double four one triple zero."
    res = normalize_text(raw)
    assert res.raw == raw
    assert "guaranteed" in res.normalized
    assert "risk-free" in res.normalized
    assert "441000" in res.normalized

    spaced = normalize_text("Y o u r  c a r d  is A B C D E 1 2 3 4 F")
    assert "ABCDE1234F" in spaced.normalized


def test_luhn_and_verhoeff_validators() -> None:
    import random

    rng = random.Random(7)
    card = generate_luhn_card(rng)
    assert is_valid_luhn(card)
    flipped_card = card[:-1] + str((int(card[-1]) + 1) % 10)
    assert not is_valid_luhn(flipped_card)

    aadhaar = generate_verhoeff_aadhaar(rng)
    assert is_valid_verhoeff(aadhaar)
    flipped_aadhaar = aadhaar[:-1] + str((int(aadhaar[-1]) + 1) % 10)
    assert not is_valid_verhoeff(flipped_aadhaar)


def test_pipeline_sheds_stage2_only_and_fails_closed(tmp_path: Path) -> None:
    async def slow_stage1(call: Call) -> list[Finding]:
        await asyncio.sleep(0.05)
        return RuleEngine().evaluate(call)

    async def failing_stage2(_: Call) -> Finding | None:
        raise AssertionError("Stage 2 must be shed when queue is pressured")

    calls = [
        Call(
            f"p-{i}",
            [
                Turn("AGENT", "This call is being recorded for quality."),
                Turn("AGENT", "Thank you for verifying your identity."),
                Turn("AGENT", "You get guaranteed returns here."),
            ],
        )
        for i in range(6)
    ]
    pressured = AuditPipeline(
        num_workers=1,
        max_queue_size=4,
        shed_ratio=0.5,
        per_call_timeout_s=1.0,
        stage1_hook=slow_stage1,
        stage2_hook=failing_stage2,
    )
    verdicts = asyncio.run(pressured.audit_batch(calls))
    assert all(v.status == VerdictStatus.BLOCK for v in verdicts)

    # Timeout and exception both fail closed to NEEDS_REVIEW.
    async def hang(_: Call) -> list[Finding]:
        await asyncio.sleep(0.5)
        return []

    def boom(_: Call) -> list[Finding]:
        raise RuntimeError("boom")

    timeout_pipe = AuditPipeline(per_call_timeout_s=0.02, stage1_hook=hang)
    v_timeout = asyncio.run(timeout_pipe.audit_one(calls[0]))
    assert v_timeout.status == VerdictStatus.NEEDS_REVIEW

    err_pipe = AuditPipeline(stage1_hook=boom)
    v_err = asyncio.run(err_pipe.audit_one(calls[0]))
    assert v_err.status == VerdictStatus.NEEDS_REVIEW

    # Stage 2 cannot downgrade Stage 1.
    def soft_stage1(_: Call) -> list[Finding]:
        return [Finding("SM_NO_RECORDING_NOTICE", Severity.SOFT, "balance is")]

    def none_stage2(_: Call) -> Finding | None:
        return None

    no_downgrade = AuditPipeline(stage1_hook=soft_stage1, stage2_hook=none_stage2)
    v_flag = asyncio.run(no_downgrade.audit_one(calls[0]))
    assert v_flag.status == VerdictStatus.FLAG

    # Audit log idempotency and tamper detection.
    log_file = tmp_path / "idem.jsonl"
    log = AuditLog(log_file, fsync_policy="always")
    assert log.append(calls[0], v_flag) is True
    assert log.append(calls[0], v_flag) is False
    assert log.count == 1
    assert log.verify_integrity() is True

    lines = log_file.read_text(encoding="utf-8").splitlines()
    tampered = json.loads(lines[0])
    tampered["status"] = "PASS"
    log_file.write_text(json.dumps(tampered) + "\n", encoding="utf-8")
    assert log.verify_integrity() is False
