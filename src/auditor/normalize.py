from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

# Zero-width and invisible formatting codepoints commonly used to evade regexes.
_ZERO_WIDTH_RE = re.compile(
    "[\u00ad\u034f\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]"
)

# Cyrillic and Greek visual homoglyphs folded to ASCII Latin equivalents.
_HOMOGLYPH_MAP: dict[int, str] = str.maketrans(
    {
        # Cyrillic uppercase
        "А": "A",
        "В": "B",
        "С": "C",
        "Е": "E",
        "Ё": "E",
        "Н": "H",
        "І": "I",
        "Ї": "I",
        "Ј": "J",
        "К": "K",
        "М": "M",
        "О": "O",
        "Р": "P",
        "Ѕ": "S",
        "Т": "T",
        "Х": "X",
        "У": "Y",
        "Ү": "Y",
        "Ԛ": "Q",
        "Ԝ": "W",
        # Cyrillic lowercase
        "а": "a",
        "в": "b",
        "с": "c",
        "е": "e",
        "ё": "e",
        "н": "h",
        "і": "i",
        "ї": "i",
        "ј": "j",
        "к": "k",
        "м": "m",
        "о": "o",
        "р": "p",
        "ѕ": "s",
        "т": "t",
        "х": "x",
        "у": "y",
        "ү": "y",
        "ԁ": "d",
        "ԛ": "q",
        "ԝ": "w",
        "ӏ": "l",
        # Greek uppercase
        "Α": "A",
        "Β": "B",
        "Ε": "E",
        "Ζ": "Z",
        "Η": "H",
        "Ι": "I",
        "Κ": "K",
        "Μ": "M",
        "Ν": "N",
        "Ο": "O",
        "Ρ": "P",
        "Τ": "T",
        "Υ": "Y",
        "Χ": "X",
        # Greek lowercase
        "α": "a",
        "β": "b",
        "ε": "e",
        "ι": "i",
        "κ": "k",
        "ν": "v",
        "ο": "o",
        "ρ": "p",
        "τ": "t",
        "υ": "u",
        "χ": "x",
        "ς": "c",
    }
)

# Collapse 3+ single characters separated by spaces or dot/underscore/hyphen obfuscators.
_SPACED_ALNUM_RE = re.compile(
    r"(?<![A-Za-z0-9@$!])([A-Za-z0-9@$!])(?:\s+[A-Za-z0-9@$!]){2,}(?![A-Za-z0-9@$!])"
)
_ARTICLE_PREFIX_RE = re.compile(
    r"\b(?:like|is|was|as|be|being|am|are|such|what|not|just|with|for|of|in|on|to|get|have|has|got|make)$",
    re.IGNORECASE,
)
_PUNCT_SPACED_LETTERS_RE = re.compile(
    r"(?<![A-Za-z])([A-Za-z])(?:[._\-][A-Za-z]){2,}(?![A-Za-z])"
)

_PAN_SHAPE_RE = re.compile(r"^[A-Za-z]{5}[0-9]{4}[A-Za-z]$")
_MULTI_DIGIT_CODE_RE = re.compile(r"\d{4,}")
_TOKEN_RE = re.compile(r"\S+")

_LEET_CHAR_MAP: dict[str, str] = {
    "0": "o",
    "1": "i",
    "3": "e",
    "4": "a",
    "5": "s",
    "7": "t",
    "8": "b",
    "@": "a",
    "$": "s",
    "!": "i",
    "+": "t",
}

_DIGIT_WORDS: dict[str, str] = {
    "zero": "0",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8",
    "nine": "9",
}
_MULTIPLIER_WORDS: dict[str, int] = {
    "double": 2,
    "triple": 3,
}
_WORD_PUNCT_RE = re.compile(r"^([^A-Za-z0-9]*)([A-Za-z0-9]+)([^A-Za-z0-9]*)$")
_LEET_TOKEN_RE = re.compile(r"^([^A-Za-z0-9@$]*)(.+?)([^A-Za-z0-9@$]*)$")
_MULTI_SPACE_RE = re.compile(r"\s+")


class NormalizedText(NamedTuple):
    """Pair of original raw text and adversarially normalized text."""

    raw: str
    normalized: str


def strip_zero_width(text: str) -> str:
    """Remove zero-width and invisible formatting characters."""
    return _ZERO_WIDTH_RE.sub("", text)


def fold_homoglyphs(text: str) -> str:
    """Map Cyrillic and Greek lookalike characters to ASCII Latin."""
    return text.translate(_HOMOGLYPH_MAP)


def _collapse_spaced_match(match: re.Match[str]) -> str:
    tokens = match.group(0).split()
    prefix = match.string[: match.start()].rstrip()
    # Keep standalone pronoun "I" separate from lowercase spaced letters.
    if tokens[0] == "I" and len(tokens) >= 4 and tokens[1].islower():
        return f"I {''.join(tokens[1:])}"
    # Keep indefinite article "a" separate when preceded by article-taking context.
    if (
        tokens[0] == "a"
        and len(tokens) >= 4
        and _ARTICLE_PREFIX_RE.search(prefix)
    ):
        return f"a {''.join(tokens[1:])}"
    return "".join(tokens)


def collapse_spaced_letters(text: str) -> str:
    """Collapse obfuscated single-character runs like 'g u a r a n t e e'."""
    collapsed = _PUNCT_SPACED_LETTERS_RE.sub(
        lambda m: re.sub(r"[._\-]", "", m.group(0)), text
    )
    return _SPACED_ALNUM_RE.sub(_collapse_spaced_match, collapsed)


def _fold_leet_token(token: str) -> str:
    # Preserve genuine PAN-shaped tokens like ABCDE1234F.
    core_match = _LEET_TOKEN_RE.match(token)
    if core_match:
        lead, core, trail = core_match.groups()
        if _PAN_SHAPE_RE.fullmatch(core) or _MULTI_DIGIT_CODE_RE.search(core):
            return token
    else:
        lead, core, trail = "", token, ""

    alpha_count = sum(1 for ch in core if ch.isalpha())
    has_leet_symbol = any(ch in "@$!" for ch in core)
    if alpha_count < 2 and not (alpha_count >= 1 and has_leet_symbol):
        return token

    folded = "".join(_LEET_CHAR_MAP.get(ch, ch) for ch in core)
    return f"{lead}{folded}{trail}"


def fold_leetspeak(text: str) -> str:
    """Fold leetspeak digits/symbols inside alphabetic tokens."""
    return _TOKEN_RE.sub(lambda m: _fold_leet_token(m.group(0)), text)


def _split_token(token: str) -> tuple[str, str, str]:
    match = _WORD_PUNCT_RE.match(token)
    if not match:
        return "", token, ""
    return match.groups()


def _resolve_spoken_digit(
    core_lower: str,
    prev_was_digit: bool,
    next_is_digit_signal: bool,
) -> str | None:
    if core_lower in _DIGIT_WORDS:
        return _DIGIT_WORDS[core_lower]
    if core_lower == "oh" and (prev_was_digit or next_is_digit_signal):
        return "0"
    if len(core_lower) == 1 and core_lower.isdigit():
        return core_lower
    return None


def _is_digit_signal(token: str) -> bool:
    _, core, _ = _split_token(token)
    low = core.lower()
    return low in _DIGIT_WORDS or low in _MULTIPLIER_WORDS or core.isdigit()


def convert_spoken_digits(text: str) -> str:
    """Convert spoken digit words (including double/triple) to digits."""
    tokens = text.split()
    out: list[str] = []
    # Track whether each emitted item is a pure digit chunk derived from spoken words.
    is_spoken_digit_chunk: list[bool] = []
    i = 0
    n = len(tokens)

    while i < n:
        lead, core, trail = _split_token(tokens[i])
        low = core.lower()

        if low in _MULTIPLIER_WORDS and i + 1 < n:
            mult = _MULTIPLIER_WORDS[low]
            n_lead, n_core, n_trail = _split_token(tokens[i + 1])
            n_low = n_core.lower()
            digit = _DIGIT_WORDS.get(n_low)
            if digit is None and n_low == "oh":
                digit = "0"
            elif digit is None and len(n_core) == 1 and n_core.isdigit():
                digit = n_core

            if digit is not None:
                expanded = digit * mult
                if (
                    out
                    and is_spoken_digit_chunk[-1]
                    and not lead
                    and not n_lead
                ):
                    out[-1] = f"{out[-1]}{expanded}{n_trail}"
                    if n_trail:
                        is_spoken_digit_chunk[-1] = False
                else:
                    out.append(f"{lead}{expanded}{n_trail}")
                    is_spoken_digit_chunk.append(not n_trail)
                i += 2
                continue

        prev_was_digit = bool(is_spoken_digit_chunk and is_spoken_digit_chunk[-1])
        next_is_signal = i + 1 < n and _is_digit_signal(tokens[i + 1])
        digit = _resolve_spoken_digit(low, prev_was_digit, next_is_signal)

        if digit is not None and low in (*_DIGIT_WORDS.keys(), "oh"):
            if out and is_spoken_digit_chunk[-1] and not lead:
                out[-1] = f"{out[-1]}{digit}{trail}"
                if trail:
                    is_spoken_digit_chunk[-1] = False
            else:
                out.append(f"{lead}{digit}{trail}")
                is_spoken_digit_chunk.append(not trail)
            i += 1
            continue

        out.append(tokens[i])
        is_spoken_digit_chunk.append(False)
        i += 1

    return " ".join(out)


def normalize_text(text: str) -> NormalizedText:
    """Apply full adversarial normalization and return raw + normalized text."""
    s = unicodedata.normalize("NFKC", text)
    s = strip_zero_width(s)
    s = fold_homoglyphs(s)
    s = collapse_spaced_letters(s)
    s = fold_leetspeak(s)
    s = convert_spoken_digits(s)
    s = _MULTI_SPACE_RE.sub(" ", s).strip()
    return NormalizedText(raw=text, normalized=s)
