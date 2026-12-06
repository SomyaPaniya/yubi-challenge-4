from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal


class Severity(StrEnum):
    HARD = "HARD"
    SOFT = "SOFT"


class VerdictStatus(StrEnum):
    PASS = "PASS"
    FLAG = "FLAG"
    BLOCK = "BLOCK"
    NEEDS_REVIEW = "NEEDS_REVIEW"


SeverityLike = Severity | Literal["HARD", "SOFT"]
StatusLike = VerdictStatus | Literal["PASS", "FLAG", "BLOCK", "NEEDS_REVIEW"]


@dataclass(frozen=True, slots=True)
class Turn:
    """Single conversational utterance attributed to a speaker."""

    speaker: str
    text: str


@dataclass(frozen=True, slots=True)
class Call:
    """Full call transcript composed of ordered speaker turns."""

    call_id: str
    turns: list[Turn] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Finding:
    """Single compliance or risk finding produced by an audit stage."""

    rule_id: str
    severity: SeverityLike
    evidence_span: str


@dataclass(frozen=True, slots=True)
class Verdict:
    """Final per-call audit verdict and metadata."""

    call_id: str
    status: StatusLike
    findings: list[Finding]
    ruleset_version: str
    latency_ms: float
