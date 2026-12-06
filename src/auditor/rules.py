from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import yaml

from auditor.models import Call, Finding, Severity
from auditor.normalize import NormalizedText, normalize_text

_RULES_DIR = Path(__file__).resolve().parent / "rules"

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


def is_valid_luhn(digits: str) -> bool:
    """Validate a 13-19 digit payment card number using Luhn checksum."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    if len(set(digits)) == 1:
        return False
    total = 0
    for idx, ch in enumerate(reversed(digits)):
        d = ord(ch) - 48
        if idx % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def is_valid_verhoeff(digits: str) -> bool:
    """Validate a 12-digit Aadhaar number (first digit 2-9) via Verhoeff."""
    if not digits.isdigit() or len(digits) != 12:
        return False
    if digits[0] not in "23456789" or len(set(digits)) == 1:
        return False
    c = 0
    for idx, ch in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[idx % 8][ord(ch) - 48]]
    return c == 0


@dataclass(frozen=True, slots=True)
class CompiledRule:
    rule_id: str
    severity: Severity
    speaker: str
    validator: str
    patterns: tuple[re.Pattern[str], ...]
    exclude_patterns: tuple[re.Pattern[str], ...]


@dataclass(frozen=True, slots=True)
class StateMachineConfig:
    speaker: str
    recording_notice: tuple[re.Pattern[str], ...]
    identity_verified: tuple[re.Pattern[str], ...]
    account_detail: tuple[re.Pattern[str], ...]
    missing_notice_rule_id: str
    missing_notice_severity: Severity
    missing_verification_rule_id: str
    missing_verification_severity: Severity


def _compile_patterns(raw_patterns: Sequence[str] | None) -> tuple[re.Pattern[str], ...]:
    if not raw_patterns:
        return ()
    return tuple(re.compile(p, re.IGNORECASE) for p in raw_patterns)


def _match_any(patterns: tuple[re.Pattern[str], ...], text: str) -> str | None:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return m.group(0)
    return None


def _is_excluded(
    rule: CompiledRule,
    text: str,
    match_start: int,
    match_end: int,
) -> bool:
    if not rule.exclude_patterns:
        return False
    # Inspect the enclosing sentence/clause so disclaimers don't suppress distant promises.
    left_sep = max(text.rfind(".", 0, match_start), text.rfind(";", 0, match_start), 0)
    right_dot = text.find(".", match_end)
    right_semi = text.find(";", match_end)
    right_candidates = [idx for idx in (right_dot, right_semi) if idx != -1]
    right_sep = min(right_candidates) if right_candidates else len(text)
    clause = text[left_sep:right_sep]
    return any(ex.search(clause) for ex in rule.exclude_patterns)


def _check_rule_on_text(rule: CompiledRule, text: str) -> str | None:
    for pat in rule.patterns:
        for m in pat.finditer(text):
            if _is_excluded(rule, text, m.start(), m.end()):
                continue
            span = m.group(0).strip()
            if rule.validator == "luhn":
                digits = re.sub(r"\D", "", span)
                if is_valid_luhn(digits):
                    return span
            elif rule.validator == "verhoeff":
                digits = re.sub(r"\D", "", span)
                if is_valid_verhoeff(digits):
                    return span
            else:
                return span
    return None


def _load_yaml_configs(rules_dir: Path) -> tuple[str, list[CompiledRule], StateMachineConfig]:
    yaml_files = sorted(
        [*rules_dir.glob("*.yaml"), *rules_dir.glob("*.yml")]
    )
    if not yaml_files:
        raise FileNotFoundError(f"No YAML rule files found in {rules_dir}")

    version = "0.0.0"
    compiled_rules: list[CompiledRule] = []
    sm_raw: dict[str, Any] | None = None

    for path in yaml_files:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if "ruleset_version" in data:
            version = str(data["ruleset_version"])
        for entry in data.get("rules", []):
            compiled_rules.append(
                CompiledRule(
                    rule_id=str(entry["rule_id"]),
                    severity=Severity(str(entry["severity"])),
                    speaker=str(entry.get("speaker", "AGENT")).upper(),
                    validator=str(entry.get("validator", "regex")),
                    patterns=_compile_patterns(entry.get("patterns")),
                    exclude_patterns=_compile_patterns(entry.get("exclude_patterns")),
                )
            )
        if "state_machine" in data:
            sm_raw = data["state_machine"]

    if sm_raw is None:
        raise ValueError("Missing 'state_machine' section in YAML rules")

    violations = sm_raw["violations"]
    notice_v = violations["missing_recording_notice"]
    verify_v = violations["missing_identity_verification"]
    sm_config = StateMachineConfig(
        speaker=str(sm_raw.get("speaker", "AGENT")).upper(),
        recording_notice=_compile_patterns(sm_raw.get("recording_notice_patterns")),
        identity_verified=_compile_patterns(sm_raw.get("identity_verified_patterns")),
        account_detail=_compile_patterns(sm_raw.get("account_detail_patterns")),
        missing_notice_rule_id=str(notice_v["rule_id"]),
        missing_notice_severity=Severity(str(notice_v["severity"])),
        missing_verification_rule_id=str(verify_v["rule_id"]),
        missing_verification_severity=Severity(str(verify_v["severity"])),
    )
    return version, compiled_rules, sm_config


class RuleEngine:
    """Deterministic Stage 1 compliance rule and state-machine engine."""

    def __init__(self, rules_dir: Path | None = None) -> None:
        target_dir = rules_dir or _RULES_DIR
        version, rules, sm = _load_yaml_configs(target_dir)
        self.ruleset_version = version
        self.rules = tuple(rules)
        self.state_machine = sm

    def _eval_rule_on_pair(
        self, rule: CompiledRule, norm: NormalizedText
    ) -> str | None:
        raw_span = _check_rule_on_text(rule, norm.raw)
        if raw_span is not None:
            return raw_span
        return _check_rule_on_text(rule, norm.normalized)

    def _eval_state_machine(
        self, call: Call, normalized_turns: Sequence[NormalizedText]
    ) -> list[Finding]:
        sm = self.state_machine
        recording_noticed = False
        identity_verified = False
        notice_flagged = False
        verify_flagged = False
        findings: list[Finding] = []

        for turn, norm in zip(call.turns, normalized_turns):
            if turn.speaker.upper() != sm.speaker:
                continue

            if not recording_noticed and (
                _match_any(sm.recording_notice, norm.raw)
                or _match_any(sm.recording_notice, norm.normalized)
            ):
                recording_noticed = True

            if not identity_verified and (
                _match_any(sm.identity_verified, norm.raw)
                or _match_any(sm.identity_verified, norm.normalized)
            ):
                identity_verified = True

            detail_span = _match_any(sm.account_detail, norm.raw) or _match_any(
                sm.account_detail, norm.normalized
            )
            if detail_span:
                if not recording_noticed and not notice_flagged:
                    notice_flagged = True
                    findings.append(
                        Finding(
                            rule_id=sm.missing_notice_rule_id,
                            severity=sm.missing_notice_severity,
                            evidence_span=detail_span,
                        )
                    )
                if not identity_verified and not verify_flagged:
                    verify_flagged = True
                    findings.append(
                        Finding(
                            rule_id=sm.missing_verification_rule_id,
                            severity=sm.missing_verification_severity,
                            evidence_span=detail_span,
                        )
                    )
        return findings

    def _speaker_windows(self, call: Call) -> list[tuple[str, str]]:
        """Build adjacent and short-gap same-speaker windows for split-turn leaks."""
        windows: list[tuple[str, str]] = []
        agent_indices = [
            idx for idx, t in enumerate(call.turns) if t.speaker.upper() == "AGENT"
        ]
        currency_num_re = re.compile(
            r"\b(?:rs\.?|inr|\$|usd|balance|limit|emi|due)\s*(?:is|of|:)?\s*\d+\b",
            re.IGNORECASE,
        )
        code_frag_re = re.compile(r"\b(?:[A-Z]{4,5}|[0-9]{3,12}[A-Z]?)\b")

        for pos in range(len(agent_indices) - 1):
            i, j = agent_indices[pos], agent_indices[pos + 1]
            # Join consecutive AGENT turns, or across a single brief non-AGENT ack.
            if j - i == 1 or (
                j - i == 2 and len(call.turns[i + 1].text.split()) <= 4
            ):
                t1 = call.turns[i].text
                t2 = call.turns[j].text
                windows.append(("AGENT", f"{t1} {t2}"))

                # Also stitch split PII fragments (e.g. "starts with 123456" / "ends with 789012")
                # after stripping currency/balance numbers so balances never merge into fake IDs.
                clean1 = currency_num_re.sub(" ", normalize_text(t1).normalized)
                clean2 = currency_num_re.sub(" ", normalize_text(t2).normalized)
                frags1 = code_frag_re.findall(clean1)
                frags2 = code_frag_re.findall(clean2)
                if frags1 and frags2:
                    windows.append(("AGENT", f"{frags1[-1]}{frags2[0]}"))
        return windows

    def evaluate(self, call: Call) -> list[Finding]:
        """Run all deterministic YAML rules and the state machine on raw + normalized text."""
        normalized_turns = [normalize_text(t.text) for t in call.turns]
        findings: list[Finding] = []
        seen: set[tuple[str, str]] = set()

        for turn, norm in zip(call.turns, normalized_turns):
            speaker = turn.speaker.upper()
            for rule in self.rules:
                if rule.speaker != "ANY" and rule.speaker != speaker:
                    continue
                span = self._eval_rule_on_pair(rule, norm)
                if span is not None:
                    key = (rule.rule_id, span)
                    if key not in seen:
                        seen.add(key)
                        findings.append(
                            Finding(
                                rule_id=rule.rule_id,
                                severity=rule.severity,
                                evidence_span=span,
                            )
                        )

        # Also evaluate split-across-turns agent windows (only add if rule didn't already fire).
        fired_rules = {f.rule_id for f in findings}
        for speaker, combined_text in self._speaker_windows(call):
            norm_win = normalize_text(combined_text)
            for rule in self.rules:
                if rule.rule_id in fired_rules:
                    continue
                if rule.speaker != "ANY" and rule.speaker != speaker:
                    continue
                span = self._eval_rule_on_pair(rule, norm_win)
                if span is not None:
                    fired_rules.add(rule.rule_id)
                    findings.append(
                        Finding(
                            rule_id=rule.rule_id,
                            severity=rule.severity,
                            evidence_span=span,
                        )
                    )

        findings.extend(self._eval_state_machine(call, normalized_turns))
        return findings
