from __future__ import annotations

from auditor.normalize import normalize_text


def test_nfkc_and_zero_width_stripping() -> None:
    raw = "\ufeff\u200bｇｕａｒａｎｔｅｅｄ\u200c \u200d４１１１\u2060"
    res = normalize_text(raw)
    assert res.raw == raw
    assert "\u200b" not in res.normalized
    assert "\ufeff" not in res.normalized
    assert "guaranteed" in res.normalized
    assert "4111" in res.normalized


def test_homoglyph_folding_cyrillic_and_greek() -> None:
    # Cyrillic 'а', 'е', 'о', 'р', 'с' and Greek 'Α', 'Β', 'Ε', 'Ι', 'Ο'
    raw = "guаrаntееd rіsk-frее ΑΒΕΟ1234Χ"
    res = normalize_text(raw)
    assert "guaranteed" in res.normalized
    assert "risk-free" in res.normalized
    assert "ABEO1234X" in res.normalized


def test_leetspeak_folding_preserves_pan_and_numbers() -> None:
    raw = "gu@r@nt33d r1sk-fr33 @$sh0le PAN ABCDE1234F card 4111000011110000"
    res = normalize_text(raw)
    assert "guaranteed" in res.normalized
    assert "risk-free" in res.normalized
    assert "asshole" in res.normalized
    assert "ABCDE1234F" in res.normalized
    assert "4111000011110000" in res.normalized


def test_spaced_letters_collapsing_and_articles() -> None:
    res1 = normalize_text("g u a r a n t e e d and r.i.s.k")
    assert "guaranteed" in res1.normalized
    assert "risk" in res1.normalized

    res2 = normalize_text("Don't act like a m o r o n today")
    assert "a moron" in res2.normalized

    res3 = normalize_text("You are such an a s s h o l e")
    assert "an asshole" in res3.normalized

    res4 = normalize_text("I g u a r a n t e e returns")
    assert "I guarantee" in res4.normalized


def test_spoken_digits_including_double_triple_and_oh() -> None:
    res1 = normalize_text("OTP is double four one triple zero")
    assert "441000" in res1.normalized

    res2 = normalize_text("Code four oh two double nine oh")
    assert "402990" in res2.normalized

    # Standalone conversational "oh" must not become "0".
    res3 = normalize_text("Oh hello, thank you for calling.")
    assert "0 hello" not in res3.normalized
