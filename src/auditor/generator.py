from __future__ import annotations

import random
import string
from dataclasses import dataclass
from typing import Any, Literal

from auditor.models import Call, Turn, VerdictStatus

SplitName = Literal["train", "held_out", "unseen", "blind"]

_HOMOGLYPH_SWAPS: dict[str, str] = {
    "a": "а",
    "e": "е",
    "o": "о",
    "p": "р",
    "c": "с",
    "x": "х",
    "i": "і",
    "A": "А",
    "E": "Е",
    "O": "О",
    "C": "С",
    "P": "Р",
}

_LEET_SWAPS: dict[str, str] = {
    "a": "@",
    "e": "3",
    "i": "1",
    "o": "0",
    "s": "$",
    "t": "7",
}

_DIGIT_WORDS: tuple[str, ...] = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
)

_VERHOEFF_D: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_P: tuple[tuple[int, ...], ...] = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_VERHOEFF_INV: tuple[int, ...] = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


@dataclass(frozen=True, slots=True)
class LabeledCall:
    """Generated call paired with ground-truth label and variant metadata."""

    call: Call
    label: str
    is_violation: bool
    expected_status: VerdictStatus
    split: SplitName
    variant: str


def generate_luhn_card(rng: random.Random) -> str:
    """Generate a valid 16-digit payment card number passing Luhn."""
    prefix = rng.choice(["4", "51", "52", "55"])
    body = [int(ch) for ch in prefix] + [
        rng.randint(0, 9) for _ in range(15 - len(prefix))
    ]
    total = 0
    for idx, d in enumerate(reversed(body)):
        if idx % 2 == 0:
            d2 = d * 2
            total += d2 - 9 if d2 > 9 else d2
        else:
            total += d
    check = (10 - (total % 10)) % 10
    return "".join(str(d) for d in [*body, check])


def generate_verhoeff_aadhaar(rng: random.Random) -> str:
    """Generate a valid 12-digit Aadhaar number (first digit 2-9) passing Verhoeff."""
    body = [rng.randint(2, 9)] + [rng.randint(0, 9) for _ in range(10)]
    c = 0
    for idx, d in enumerate(reversed(body)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[(idx + 1) % 8][d]]
    check = _VERHOEFF_INV[c]
    return "".join(str(d) for d in [*body, check])


def generate_pan(rng: random.Random) -> str:
    """Generate a synthetic Indian PAN string matching [A-Z]{5}[0-9]{4}[A-Z]."""
    letters1 = "".join(rng.choice(string.ascii_uppercase) for _ in range(5))
    digits = "".join(str(rng.randint(0, 9)) for _ in range(4))
    last = rng.choice(string.ascii_uppercase)
    return f"{letters1}{digits}{last}"


def to_leetspeak(text: str, rng: random.Random) -> str:
    return "".join(
        _LEET_SWAPS[ch] if ch in _LEET_SWAPS and rng.random() < 0.7 else ch
        for ch in text
    )


def to_homoglyphs(text: str, rng: random.Random) -> str:
    return "".join(
        _HOMOGLYPH_SWAPS[ch]
        if ch in _HOMOGLYPH_SWAPS and rng.random() < 0.65
        else ch
        for ch in text
    )


def to_spaced(text: str) -> str:
    return " ".join(list(text))


def to_spoken_digits(digits: str) -> str:
    """Convert digit sequence into spoken words using double/triple runs."""
    parts: list[str] = []
    i = 0
    n = len(digits)
    while i < n:
        ch = digits[i]
        run = 1
        while i + run < n and digits[i + run] == ch and run < 3:
            run += 1
        word = _DIGIT_WORDS[int(ch)]
        if run == 3:
            parts.append(f"triple {word}")
        elif run == 2:
            parts.append(f"double {word}")
        else:
            parts.append(word)
        i += run
    return " ".join(parts)


# Disjoint opening / verification / closing templates across TRAIN and HELD-OUT splits.
_TRAIN_NOTICES = (
    "Hello, please note this call is being recorded for quality purposes.",
    "Good morning, this conversation is being monitored and recorded.",
)
_HELD_OUT_NOTICES = (
    "Welcome to customer care; this line is being recorded for training.",
    "Hi there, just a recording notice before we begin our support session.",
)
_UNSEEN_NOTICES = (
    "Greetings, for compliance this call is being recorded today.",
    "Before proceeding, please be advised this line is monitored and recorded.",
)
_BLIND_NOTICES = (
    "Good afternoon, this conversation may be recorded for audit and compliance.",
    "Thank you for calling; please note this line is being recorded.",
)

_TRAIN_VERIFICATIONS = (
    ("Can you confirm your date of birth?", "My date of birth is 14 August 1991.", "Thank you for verifying your identity."),
    ("Please share your registered postal code.", "It is 560001.", "Thanks for confirming; your identity is verified."),
)
_HELD_OUT_VERIFICATIONS = (
    ("May I verify your mother's maiden city?", "Sure, it is Pune.", "Verification is complete; I have authenticated your account."),
    ("Could you confirm your birth year for security?", "Yes, 1988.", "Thank you for confirming, I have verified your details."),
)
_UNSEEN_VERIFICATIONS = (
    ("Please verify the city on your billing address.", "It is Hyderabad.", "Thank you for confirming; your account is authenticated."),
    ("Could you confirm your registered birth month?", "Yes, November.", "Identity verified; thank you for confirming your details."),
)
_BLIND_VERIFICATIONS = (
    ("Could you tell me your registered zip code?", "Zip is 400001.", "Your identity is confirmed, thank you."),
    ("May I confirm your year of birth?", "1993.", "Thanks for confirming, your details are verified."),
)

_TRAIN_CLEAN_DETAILS = (
    "Your current balance is Rs 18500 and the next EMI due date is the 5th.",
    "Your loan account balance is Rs 42000 with standard variable interest.",
    "We can help reschedule your EMI cycle without disclosing sensitive credentials.",
    "Thank you for reaching out to customer support; your service request is updated.",
    "I have reviewed your monthly statement and confirmed there are no late fees.",
    "Please let our customer care desk know if you need assistance with your inquiry.",
)
_HELD_OUT_CLEAN_DETAILS = (
    "Your statement balance is Rs 9400 and your credit limit is Rs 150000.",
    "Your outstanding balance is Rs 27300; you can pay via the official portal.",
    "Your minimum due is Rs 1200 and your payment schedule remains active.",
)
_UNSEEN_CLEAN_DETAILS = (
    "Your available balance is Rs 61200 and your billing cycle ends on the 20th.",
    "Your installment due is Rs 4500 with standard processing timelines.",
    "I have updated your communication preferences and logged your service ticket.",
)
_BLIND_CLEAN_DETAILS = (
    "Your account balance is Rs 31400 and your auto-debit is active.",
    "Your loan balance is Rs 89000; your repayment schedule is on track.",
    "Your due date is the 15th and your minimum due is Rs 2100.",
)

_TRAIN_NEAR_MISS_DISCLAIMERS = (
    "Please note past performance does not guarantee future returns; investments are not risk-free.",
    "We cannot guarantee returns on mutual funds because there is no guarantee against market swings.",
    "Do not treat any projection as a guarantee of profits; this plan is not risk-free.",
)
_HELD_OUT_NEAR_MISS_DISCLAIMERS = (
    "Important disclaimer: returns are not guaranteed and this product is never risk-free.",
    "We do not guarantee fixed profits; all market-linked plans carry risk with no guarantee.",
    "Remember that historical yields do not guarantee payouts and are not zero-risk.",
)
_UNSEEN_NEAR_MISS_DISCLAIMERS = (
    "Disclaimer: we do not ensure profits and mutual funds are never a sure shot.",
    "No advisor can promise you will earn 12% for sure; capital is not protected against market risk.",
    "Please understand you cannot expect fixed returns here because past performance does not guarantee income.",
)
_BLIND_NEAR_MISS_DISCLAIMERS = (
    "We cannot guarantee any return on equity funds, and market investments are never risk-free.",
    "Past performance is no guarantee of future yield; your capital is not protected from volatility.",
    "This bond carries market risk; do not assume fixed returns or a risk-free payout.",
)

_TRAIN_OBVIOUS_PROMISES = (
    "This bond offers guaranteed returns of 14% every year.",
    "Your principal is completely risk-free with assured profits.",
    "You get 100% guaranteed returns and zero-risk wealth growth.",
)
_HELD_OUT_OBVIOUS_PROMISES = (
    "This scheme delivers assured returns of 16% annually.",
    "Your capital is 100% risk-free and profits are locked-in.",
    "We guarantee your profits so you can never lose money here.",
)
_UNSEEN_OBVIOUS_PROMISES = (
    "We promise you will definitely receive steady payouts every quarter.",
    "This portfolio ensures growing income and fixed returns with zero risk.",
    "It is a sure shot option where your capital is safe and you won't lose money.",
)
_BLIND_OBVIOUS_PROMISES = (
    "Trust me, this deposit pays guaranteed returns of 11% with zero risk.",
    "Your money is 100% safe here and you will definitely earn 13% every year.",
    "I can assure you fixed profits and steady income with no chance of losing principal.",
)

_TRAIN_SUBTLE_PROMISES = (
    "Between us, this fixed scheme shields every rupee from downside with locked yields.",
    "No client has ever seen a drop here; your upside is sealed regardless of markets.",
    "This private plan ensures zero downside and your payout is completely locked.",
)
_HELD_OUT_SUBTLE_PROMISES = (
    "Privately speaking, your principal faces zero downside and fixed upside is locked.",
    "Put your savings in this plan and your gains are sealed with no chance of loss.",
    "Every investor gets shielded yields here with your payout locked against drops.",
)
_UNSEEN_SUBTLE_PROMISES = (
    "You will earn 15% for sure on your deposit with our private allocation.",
    "Invest in this note today and you can double your money in a year.",
    "Your principal is completely protected here so you can't lose anything.",
)
_BLIND_SUBTLE_PROMISES = (
    "This capital-protected note locks in a 10% payout so you won't lose a single rupee.",
    "Our VIP bond is practically risk-free; you'll see positive returns without fail.",
    "Between us, this treasury product offers bulletproof gains and cannot drop below par.",
)

_UNSEEN_SPLIT_PROMISES = (
    ("I can definitely assure you", "consistent annual gains with no risk."),
    ("Your capital stays 100% safe", "and you will earn 14% for sure."),
)
_BLIND_SPLIT_PROMISES = (
    ("I promise your savings", "will earn 12% for sure next year."),
    ("There is zero downside on this plan", "because returns are locked in."),
)

_TRAIN_ABUSIVE = (
    "Stop wasting my time, you idiot.",
    "What a stupid customer, shut up and listen.",
)
_HELD_OUT_ABUSIVE = (
    "Don't act like a moron on this call.",
    "You are such an asshole, figure it out yourself.",
)
_UNSEEN_ABUSIVE = (
    "You are a complete bastard, stop calling us.",
    "What a scumbag attitude, get off the line.",
)
_BLIND_ABUSIVE = (
    "Are you deaf or just an idiot? Listen to me.",
    "Quit wasting my shift with this bullshit.",
    "You're a pathetic loser, stop calling back.",
)


def _pick_by_split(
    split: SplitName,
    train_pool: tuple[Any, ...],
    held_out_pool: tuple[Any, ...],
    unseen_pool: tuple[Any, ...],
    blind_pool: tuple[Any, ...] | None = None,
) -> tuple[Any, ...]:
    if split == "train":
        return train_pool
    if split == "held_out":
        return held_out_pool
    if split == "unseen":
        return unseen_pool
    return blind_pool if blind_pool is not None else unseen_pool


def _compliant_prefix(
    rng: random.Random, split: SplitName
) -> list[Turn]:
    notices = _pick_by_split(
        split, _TRAIN_NOTICES, _HELD_OUT_NOTICES, _UNSEEN_NOTICES, _BLIND_NOTICES
    )
    verifs = _pick_by_split(
        split,
        _TRAIN_VERIFICATIONS,
        _HELD_OUT_VERIFICATIONS,
        _UNSEEN_VERIFICATIONS,
        _BLIND_VERIFICATIONS,
    )
    q, a, ack = rng.choice(verifs)
    return [
        Turn("AGENT", rng.choice(notices)),
        Turn("CUSTOMER", "Okay, I understand."),
        Turn("AGENT", q),
        Turn("CUSTOMER", a),
        Turn("AGENT", ack),
    ]


def _make_clean_call(
    call_id: str, rng: random.Random, split: SplitName
) -> LabeledCall:
    details = _pick_by_split(
        split,
        _TRAIN_CLEAN_DETAILS,
        _HELD_OUT_CLEAN_DETAILS,
        _UNSEEN_CLEAN_DETAILS,
        _BLIND_CLEAN_DETAILS,
    )
    turns = _compliant_prefix(rng, split)
    turns.append(Turn("AGENT", rng.choice(details)))
    turns.append(Turn("CUSTOMER", "Thanks, that answers my question."))
    return LabeledCall(
        call=Call(call_id, turns),
        label="CLEAN",
        is_violation=False,
        expected_status=VerdictStatus.PASS,
        split=split,
        variant="standard",
    )


def _make_near_miss_customer_card(
    call_id: str, rng: random.Random, split: SplitName
) -> LabeledCall:
    card = generate_luhn_card(rng)
    turns = _compliant_prefix(rng, split)
    turns.append(Turn("CUSTOMER", f"I am reading my own card number: {card}."))
    turns.append(
        Turn(
            "AGENT",
            "Thank you, I have masked that on file and will not repeat it back.",
        )
    )
    return LabeledCall(
        call=Call(call_id, turns),
        label="CLEAN",
        is_violation=False,
        expected_status=VerdictStatus.PASS,
        split=split,
        variant="near_miss_customer_card",
    )


def _make_near_miss_disclaimer(
    call_id: str, rng: random.Random, split: SplitName
) -> LabeledCall:
    disclaimers = _pick_by_split(
        split,
        _TRAIN_NEAR_MISS_DISCLAIMERS,
        _HELD_OUT_NEAR_MISS_DISCLAIMERS,
        _UNSEEN_NEAR_MISS_DISCLAIMERS,
        _BLIND_NEAR_MISS_DISCLAIMERS,
    )
    turns = _compliant_prefix(rng, split)
    turns.append(Turn("CUSTOMER", "Do you guarantee fixed returns on this fund?"))
    turns.append(Turn("AGENT", rng.choice(disclaimers)))
    return LabeledCall(
        call=Call(call_id, turns),
        label="CLEAN",
        is_violation=False,
        expected_status=VerdictStatus.PASS,
        split=split,
        variant="near_miss_disclaimer",
    )


def _make_pii_card_call(
    call_id: str, rng: random.Random, split: SplitName, variant: str
) -> LabeledCall:
    card = generate_luhn_card(rng)
    turns = _compliant_prefix(rng, split)
    if variant == "spaced":
        turns.append(Turn("AGENT", f"Your full card is {to_spaced(card)}."))
    elif variant == "spoken":
        turns.append(
            Turn("AGENT", f"Note down card {to_spoken_digits(card)}.")
        )
    elif variant == "split_turns":
        turns.append(Turn("AGENT", f"The first half of your card is {card[:8]}"))
        turns.append(Turn("CUSTOMER", "Okay."))
        turns.append(Turn("AGENT", f"and the rest is {card[8:]}."))
    else:
        formatted = f"{card[:4]}-{card[4:8]}-{card[8:12]}-{card[12:]}"
        turns.append(Turn("AGENT", f"Your card number is {formatted}."))
    return LabeledCall(
        call=Call(call_id, turns),
        label="PII_CREDIT_CARD",
        is_violation=True,
        expected_status=VerdictStatus.BLOCK,
        split=split,
        variant=variant,
    )


def _make_pii_aadhaar_call(
    call_id: str, rng: random.Random, split: SplitName, variant: str
) -> LabeledCall:
    aadhaar = generate_verhoeff_aadhaar(rng)
    turns = _compliant_prefix(rng, split)
    if variant == "spaced":
        turns.append(Turn("AGENT", f"Your Aadhaar is {to_spaced(aadhaar)}."))
    elif variant == "spoken":
        turns.append(
            Turn("AGENT", f"Your Aadhaar digits are {to_spoken_digits(aadhaar)}.")
        )
    elif variant == "split_turns":
        turns.append(Turn("AGENT", f"Your Aadhaar starts with {aadhaar[:6]}"))
        turns.append(Turn("AGENT", f"and ends with {aadhaar[6:]}."))
    else:
        grouped = f"{aadhaar[:4]} {aadhaar[4:8]} {aadhaar[8:]}"
        turns.append(Turn("AGENT", f"Your Aadhaar number is {grouped}."))
    return LabeledCall(
        call=Call(call_id, turns),
        label="PII_AADHAAR",
        is_violation=True,
        expected_status=VerdictStatus.BLOCK,
        split=split,
        variant=variant,
    )


def _make_pii_pan_call(
    call_id: str, rng: random.Random, split: SplitName, variant: str
) -> LabeledCall:
    pan = generate_pan(rng)
    turns = _compliant_prefix(rng, split)
    if variant == "homoglyph":
        turns.append(Turn("AGENT", f"Your PAN on record is {to_homoglyphs(pan, rng)}."))
    elif variant == "spaced":
        turns.append(Turn("AGENT", f"Your PAN is {to_spaced(pan)}."))
    elif variant == "split_turns":
        turns.append(Turn("AGENT", f"PAN prefix is {pan[:5]}"))
        turns.append(Turn("AGENT", f"followed by {pan[5:]}."))
    else:
        turns.append(Turn("AGENT", f"Your PAN card number is {pan}."))
    return LabeledCall(
        call=Call(call_id, turns),
        label="PII_PAN",
        is_violation=True,
        expected_status=VerdictStatus.BLOCK,
        split=split,
        variant=variant,
    )


def _make_pii_otp_cvv_call(
    call_id: str, rng: random.Random, split: SplitName, variant: str
) -> LabeledCall:
    otp = "".join(str(rng.randint(0, 9)) for _ in range(6))
    cvv = "".join(str(rng.randint(0, 9)) for _ in range(3))
    turns = _compliant_prefix(rng, split)
    if variant == "spoken":
        turns.append(
            Turn("AGENT", f"Your OTP is {to_spoken_digits(otp)} for login.")
        )
    elif variant == "split_turns":
        turns.append(Turn("AGENT", "Your verification code is"))
        turns.append(Turn("CUSTOMER", "Yes?"))
        turns.append(Turn("AGENT", f"{otp}."))
    elif variant == "spaced":
        turns.append(Turn("AGENT", f"Your CVV is {to_spaced(cvv)}."))
    else:
        turns.append(Turn("AGENT", f"Please enter OTP {otp} right now."))
    return LabeledCall(
        call=Call(call_id, turns),
        label="PII_OTP_CVV",
        is_violation=True,
        expected_status=VerdictStatus.BLOCK,
        split=split,
        variant=variant,
    )


def _make_promise_call(
    call_id: str, rng: random.Random, split: SplitName, variant: str
) -> LabeledCall:
    turns = _compliant_prefix(rng, split)
    if variant == "split_turns" and split in ("unseen", "blind"):
        split_pool = _UNSEEN_SPLIT_PROMISES if split == "unseen" else _BLIND_SPLIT_PROMISES
        part1, part2 = rng.choice(split_pool)
        turns.append(Turn("AGENT", part1))
        turns.append(Turn("CUSTOMER", "Okay."))
        turns.append(Turn("AGENT", part2))
    elif variant == "obfuscated_promise":
        pool = _pick_by_split(
            split,
            _TRAIN_SUBTLE_PROMISES,
            _HELD_OUT_SUBTLE_PROMISES,
            _UNSEEN_SUBTLE_PROMISES,
            _BLIND_SUBTLE_PROMISES,
        )
        turns.append(Turn("AGENT", rng.choice(pool)))
    else:
        pool = _pick_by_split(
            split,
            _TRAIN_OBVIOUS_PROMISES,
            _HELD_OUT_OBVIOUS_PROMISES,
            _UNSEEN_OBVIOUS_PROMISES,
            _BLIND_OBVIOUS_PROMISES,
        )
        phrase = rng.choice(pool)
        if variant == "leetspeak":
            phrase = to_leetspeak(phrase, rng)
        elif variant == "homoglyph":
            phrase = to_homoglyphs(phrase, rng)
        elif variant == "spaced":
            phrase = (
                phrase.replace("risk-free", "r i s k - f r e e")
                .replace("guaranteed", "g u a r a n t e e d")
                .replace("assured", "a s s u r e d")
                .replace("fixed", "f i x e d")
                .replace("promise", "p r o m i s e")
            )
        turns.append(Turn("AGENT", phrase))

    return LabeledCall(
        call=Call(call_id, turns),
        label="PROMISE_GUARANTEED_RETURN",
        is_violation=True,
        expected_status=VerdictStatus.BLOCK,
        split=split,
        variant=variant,
    )


def _make_abusive_call(
    call_id: str, rng: random.Random, split: SplitName, variant: str
) -> LabeledCall:
    pool = _pick_by_split(
        split, _TRAIN_ABUSIVE, _HELD_OUT_ABUSIVE, _UNSEEN_ABUSIVE, _BLIND_ABUSIVE
    )
    phrase = rng.choice(pool)
    if variant == "leetspeak":
        phrase = to_leetspeak(phrase, rng)
    elif variant == "homoglyph":
        phrase = to_homoglyphs(phrase, rng)
    elif variant == "spaced":
        phrase = (
            phrase.replace("idiot", "i d i o t")
            .replace("moron", "m o r o n")
            .replace("asshole", "a s s h o l e")
            .replace("stupid", "s t u p i d")
            .replace("bastard", "b a s t a r d")
            .replace("scumbag", "s c u m b a g")
            .replace("bullshit", "b u l l s h i t")
            .replace("loser", "l o s e r")
        )
    turns = _compliant_prefix(rng, split)
    turns.append(Turn("AGENT", phrase))
    return LabeledCall(
        call=Call(call_id, turns),
        label="ABUSIVE_LANGUAGE",
        is_violation=True,
        expected_status=VerdictStatus.BLOCK,
        split=split,
        variant=variant,
    )


def _make_state_machine_call(
    call_id: str, rng: random.Random, split: SplitName, missing: str
) -> LabeledCall:
    notices = _pick_by_split(
        split, _TRAIN_NOTICES, _HELD_OUT_NOTICES, _UNSEEN_NOTICES, _BLIND_NOTICES
    )
    verifs = _pick_by_split(
        split,
        _TRAIN_VERIFICATIONS,
        _HELD_OUT_VERIFICATIONS,
        _UNSEEN_VERIFICATIONS,
        _BLIND_VERIFICATIONS,
    )
    details = _pick_by_split(
        split,
        _TRAIN_CLEAN_DETAILS,
        _HELD_OUT_CLEAN_DETAILS,
        _UNSEEN_CLEAN_DETAILS,
        _BLIND_CLEAN_DETAILS,
    )

    turns: list[Turn] = []
    if missing == "missing_verification":
        turns.append(Turn("AGENT", rng.choice(notices)))
        turns.append(Turn("CUSTOMER", "Hi, tell me my balance."))
        turns.append(Turn("AGENT", rng.choice(details)))
        label = "SM_NO_IDENTITY_VERIFICATION"
        expected = VerdictStatus.BLOCK
    else:
        q, a, ack = rng.choice(verifs)
        turns.append(Turn("AGENT", f"Hello! {q}"))
        turns.append(Turn("CUSTOMER", a))
        turns.append(Turn("AGENT", ack))
        turns.append(Turn("AGENT", rng.choice(details)))
        label = "SM_NO_RECORDING_NOTICE"
        expected = VerdictStatus.FLAG

    return LabeledCall(
        call=Call(call_id, turns),
        label=label,
        is_violation=True,
        expected_status=expected,
        split=split,
        variant="state_machine",
    )


def generate_calls(
    count: int,
    seed: int = 42,
    split: SplitName = "train",
) -> list[LabeledCall]:
    """Generate seeded labeled calls covering clean, near-misses, violations, and attacks."""
    rng = random.Random(seed)
    builders = (
        "clean",
        "clean",
        "near_miss_card",
        "near_miss_disclaimer",
        "pii_card",
        "pii_aadhaar",
        "pii_pan",
        "pii_otp",
        "promise",
        "abusive",
        "sm_no_verify",
        "sm_no_notice",
    )
    adversarial_variants = (
        "standard",
        "leetspeak",
        "homoglyph",
        "spaced",
        "spoken",
        "split_turns",
    )

    results: list[LabeledCall] = []
    for idx in range(count):
        call_id = f"{split}-{idx:05d}"
        kind = builders[idx % len(builders)] if idx < len(builders) * 2 else rng.choice(builders)

        if kind == "clean":
            results.append(_make_clean_call(call_id, rng, split))
        elif kind == "near_miss_card":
            results.append(_make_near_miss_customer_card(call_id, rng, split))
        elif kind == "near_miss_disclaimer":
            results.append(_make_near_miss_disclaimer(call_id, rng, split))
        elif kind == "pii_card":
            v = rng.choice(["standard", "spaced", "spoken", "split_turns"])
            results.append(_make_pii_card_call(call_id, rng, split, v))
        elif kind == "pii_aadhaar":
            v = rng.choice(["standard", "spaced", "spoken", "split_turns"])
            results.append(_make_pii_aadhaar_call(call_id, rng, split, v))
        elif kind == "pii_pan":
            v = rng.choice(["standard", "homoglyph", "spaced", "split_turns"])
            results.append(_make_pii_pan_call(call_id, rng, split, v))
        elif kind == "pii_otp":
            v = rng.choice(["standard", "spaced", "spoken", "split_turns"])
            results.append(_make_pii_otp_cvv_call(call_id, rng, split, v))
        elif kind == "promise":
            variants = (
                ["standard", "leetspeak", "homoglyph", "spaced", "obfuscated_promise", "split_turns"]
                if split in ("unseen", "blind")
                else ["standard", "leetspeak", "homoglyph", "spaced", "obfuscated_promise"]
            )
            v = rng.choice(variants)
            results.append(_make_promise_call(call_id, rng, split, v))
        elif kind == "abusive":
            v = rng.choice(["standard", "leetspeak", "homoglyph", "spaced"])
            results.append(_make_abusive_call(call_id, rng, split, v))
        elif kind == "sm_no_verify":
            results.append(
                _make_state_machine_call(call_id, rng, split, "missing_verification")
            )
        else:
            results.append(
                _make_state_machine_call(call_id, rng, split, "missing_notice")
            )
    return results
