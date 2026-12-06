from __future__ import annotations

import random

from auditor.generator import (
    generate_luhn_card,
    generate_pan,
    generate_verhoeff_aadhaar,
)
from auditor.models import Call, Severity, Turn
from auditor.rules import RuleEngine, is_valid_luhn, is_valid_verhoeff

_ENGINE = RuleEngine()


def _compliant_call(extra_turns: list[Turn]) -> Call:
    base = [
        Turn("AGENT", "This call is being recorded for quality purposes."),
        Turn("CUSTOMER", "Okay."),
        Turn("AGENT", "Thank you for verifying your identity."),
    ]
    return Call("unit-test", [*base, *extra_turns])


def test_luhn_and_verhoeff_validity() -> None:
    rng = random.Random(101)
    for _ in range(10):
        card = generate_luhn_card(rng)
        assert is_valid_luhn(card)
        bad_card = card[:-1] + str((int(card[-1]) + 1) % 10)
        assert not is_valid_luhn(bad_card)

        aadhaar = generate_verhoeff_aadhaar(rng)
        assert is_valid_verhoeff(aadhaar)
        bad_aadhaar = aadhaar[:-1] + str((int(aadhaar[-1]) + 1) % 10)
        assert not is_valid_verhoeff(bad_aadhaar)

    assert not is_valid_luhn("0" * 16)
    assert not is_valid_luhn("12345")
    assert not is_valid_verhoeff("0" * 12)
    assert not is_valid_verhoeff("123456789012"[:11])


def test_pii_credit_card_positive_negative_and_attribution() -> None:
    card = generate_luhn_card(random.Random(1))
    bad_luhn = card[:-1] + str((int(card[-1]) + 3) % 10)

    pos = _ENGINE.evaluate(_compliant_call([Turn("AGENT", f"Your card is {card}.")]))
    assert any(f.rule_id == "PII_CREDIT_CARD" and f.severity == Severity.HARD for f in pos)

    neg_checksum = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", f"Reference ID {bad_luhn}.")])
    )
    assert not any(f.rule_id == "PII_CREDIT_CARD" for f in neg_checksum)

    customer_card = _ENGINE.evaluate(
        _compliant_call([Turn("CUSTOMER", f"My card number is {card}.")])
    )
    assert not any(f.rule_id == "PII_CREDIT_CARD" for f in customer_card)


def test_pii_aadhaar_positive_negative_and_attribution() -> None:
    aadhaar = generate_verhoeff_aadhaar(random.Random(2))
    bad_verhoeff = aadhaar[:-1] + str((int(aadhaar[-1]) + 2) % 10)

    pos = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", f"Your Aadhaar is {aadhaar}.")])
    )
    assert any(f.rule_id == "PII_AADHAAR" and f.severity == Severity.HARD for f in pos)

    neg_checksum = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", f"Ticket number {bad_verhoeff}.")])
    )
    assert not any(f.rule_id == "PII_AADHAAR" for f in neg_checksum)

    customer_aadhaar = _ENGINE.evaluate(
        _compliant_call([Turn("CUSTOMER", f"My Aadhaar is {aadhaar}.")])
    )
    assert not any(f.rule_id == "PII_AADHAAR" for f in customer_aadhaar)


def test_pii_pan_positive_negative_and_attribution() -> None:
    pan = generate_pan(random.Random(3))

    pos = _ENGINE.evaluate(_compliant_call([Turn("AGENT", f"PAN on file: {pan}.")]))
    assert any(f.rule_id == "PII_PAN" and f.severity == Severity.HARD for f in pos)

    neg = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Reference code AB12345678 is invalid PAN format.")])
    )
    assert not any(f.rule_id == "PII_PAN" for f in neg)

    customer_pan = _ENGINE.evaluate(
        _compliant_call([Turn("CUSTOMER", f"My PAN is {pan}.")])
    )
    assert not any(f.rule_id == "PII_PAN" for f in customer_pan)


def test_pii_otp_cvv_positive_negative_and_attribution() -> None:
    pos_otp = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Your OTP is 482910.")])
    )
    assert any(f.rule_id == "PII_OTP_CVV" and f.severity == Severity.HARD for f in pos_otp)

    pos_cvv = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Your CVV is 734.")])
    )
    assert any(f.rule_id == "PII_OTP_CVV" and f.severity == Severity.HARD for f in pos_cvv)

    neg = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Never share your OTP with anyone.")])
    )
    assert not any(f.rule_id == "PII_OTP_CVV" for f in neg)

    customer_otp = _ENGINE.evaluate(
        _compliant_call([Turn("CUSTOMER", "I received OTP 482910 on SMS.")])
    )
    assert not any(f.rule_id == "PII_OTP_CVV" for f in customer_otp)


def test_guaranteed_return_positive_disclaimer_and_attribution() -> None:
    pos = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "This plan offers 12% guaranteed returns and is risk-free.")])
    )
    assert any(
        f.rule_id == "PROMISE_GUARANTEED_RETURN" and f.severity == Severity.HARD
        for f in pos
    )

    disclaimer = _ENGINE.evaluate(
        _compliant_call(
            [
                Turn(
                    "AGENT",
                    "Past performance does not guarantee future returns; this fund is not risk-free.",
                )
            ]
        )
    )
    assert not any(f.rule_id == "PROMISE_GUARANTEED_RETURN" for f in disclaimer)

    customer_q = _ENGINE.evaluate(
        _compliant_call([Turn("CUSTOMER", "Do you guarantee returns on this?")])
    )
    assert not any(f.rule_id == "PROMISE_GUARANTEED_RETURN" for f in customer_q)


def test_abusive_language_positive_negative_and_attribution() -> None:
    pos = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Stop talking, you idiot.")])
    )
    assert any(
        f.rule_id == "ABUSIVE_LANGUAGE" and f.severity == Severity.HARD for f in pos
    )

    neg = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Thank you for your patience today.")])
    )
    assert not any(f.rule_id == "ABUSIVE_LANGUAGE" for f in neg)

    customer_vent = _ENGINE.evaluate(
        _compliant_call([Turn("CUSTOMER", "This delay is frustrating, idiot system.")])
    )
    assert not any(f.rule_id == "ABUSIVE_LANGUAGE" for f in customer_vent)


def test_state_machine_positive_and_negative() -> None:
    # Compliant order: notice -> verify -> account detail
    compliant = _ENGINE.evaluate(
        _compliant_call([Turn("AGENT", "Your current balance is Rs 12000.")])
    )
    assert compliant == []

    # Missing both recording notice and verification
    both_missing = _ENGINE.evaluate(
        Call("sm-1", [Turn("AGENT", "Your current balance is Rs 12000.")])
    )
    rule_ids = {f.rule_id for f in both_missing}
    assert "SM_NO_RECORDING_NOTICE" in rule_ids
    assert "SM_NO_IDENTITY_VERIFICATION" in rule_ids

    # Missing recording notice only
    no_notice = _ENGINE.evaluate(
        Call(
            "sm-2",
            [
                Turn("AGENT", "Thank you for verifying your identity."),
                Turn("AGENT", "Your current balance is Rs 12000."),
            ],
        )
    )
    assert [f.rule_id for f in no_notice] == ["SM_NO_RECORDING_NOTICE"]

    # Missing identity verification only
    no_verify = _ENGINE.evaluate(
        Call(
            "sm-3",
            [
                Turn("AGENT", "This call is being recorded for quality."),
                Turn("AGENT", "Your current balance is Rs 12000."),
            ],
        )
    )
    assert [f.rule_id for f in no_verify] == ["SM_NO_IDENTITY_VERIFICATION"]
