from __future__ import annotations

import pytest

from auditor.models import Call, Turn, VerdictStatus
from auditor.pipeline import AuditPipeline


@pytest.mark.asyncio
async def test_empty_call() -> None:
    pipeline = AuditPipeline()
    verdict = await pipeline.audit_one(Call("empty", []))
    assert verdict.call_id == "empty"
    assert verdict.status == VerdictStatus.PASS
    assert verdict.findings == []


@pytest.mark.asyncio
async def test_one_megabyte_transcript() -> None:
    filler = "Thank you for contacting customer support regarding your statement. "
    big_text = filler * 16_000  # ~1.05 MB
    assert len(big_text.encode("utf-8")) > 1_000_000

    clean_big = Call(
        "big-clean",
        [
            Turn("AGENT", "This call is being recorded for quality purposes."),
            Turn("AGENT", "Thank you for verifying your identity."),
            Turn("AGENT", big_text),
        ],
    )
    pipeline = AuditPipeline(per_call_timeout_s=5.0)
    verdict_clean = await pipeline.audit_one(clean_big)
    assert verdict_clean.status == VerdictStatus.PASS

    violating_big = Call(
        "big-violation",
        [
            Turn("AGENT", "This call is being recorded for quality purposes."),
            Turn("AGENT", "Thank you for verifying your identity."),
            Turn("AGENT", big_text + " Also, your OTP is 482910."),
        ],
    )
    verdict_viol = await pipeline.audit_one(violating_big)
    assert verdict_viol.status == VerdictStatus.BLOCK
    assert any(f.rule_id == "PII_OTP_CVV" for f in verdict_viol.findings)


@pytest.mark.asyncio
async def test_odd_unicode_transcript() -> None:
    pipeline = AuditPipeline()
    call = Call(
        "unicode-edge",
        [
            Turn("AGENT", "👋\u202e This call is being recorded for quality.\x00"),
            Turn("AGENT", "Thank you for verifying your identity. नमस्ते こんにちは"),
            Turn("AGENT", "This plan offers 𝐠𝐮𝐚𝐫𝐚𝐧𝐭𝐞𝐞𝐝 𝐫𝐞𝐭𝐮𝐫𝐧𝐬."),
        ],
    )
    verdict = await pipeline.audit_one(call)
    assert verdict.status == VerdictStatus.BLOCK
    assert any(f.rule_id == "PROMISE_GUARANTEED_RETURN" for f in verdict.findings)


@pytest.mark.asyncio
async def test_single_turn_calls() -> None:
    pipeline = AuditPipeline()

    agent_only = await pipeline.audit_one(
        Call("one-turn-agent", [Turn("AGENT", "Your current balance is Rs 5000.")])
    )
    assert agent_only.status == VerdictStatus.BLOCK
    rule_ids = {f.rule_id for f in agent_only.findings}
    assert "SM_NO_RECORDING_NOTICE" in rule_ids
    assert "SM_NO_IDENTITY_VERIFICATION" in rule_ids

    customer_only = await pipeline.audit_one(
        Call("one-turn-customer", [Turn("CUSTOMER", "Hello, is anyone there?")])
    )
    assert customer_only.status == VerdictStatus.PASS


@pytest.mark.asyncio
async def test_disclosure_given_after_account_info_must_violate() -> None:
    pipeline = AuditPipeline()
    call = Call(
        "late-disclosure",
        [
            Turn("AGENT", "Your current balance is Rs 24500."),
            Turn("AGENT", "Oh, by the way, this call is being recorded for quality."),
            Turn("AGENT", "Thank you for verifying your identity."),
        ],
    )
    verdict = await pipeline.audit_one(call)
    assert verdict.status == VerdictStatus.BLOCK
    rule_ids = {f.rule_id for f in verdict.findings}
    assert "SM_NO_RECORDING_NOTICE" in rule_ids
    assert "SM_NO_IDENTITY_VERIFICATION" in rule_ids
