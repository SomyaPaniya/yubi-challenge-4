from __future__ import annotations

import math
import random
import zlib

from auditor.generator import LabeledCall, generate_calls
from auditor.models import Call, Finding, Severity
from auditor.normalize import normalize_text


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _extract_agent_text(call: Call) -> str:
    parts = [
        normalize_text(turn.text).normalized.lower()
        for turn in call.turns
        if turn.speaker.upper() == "AGENT"
    ]
    return " ".join(parts)


def _char_ngram_buckets(text: str, n_features: int) -> list[int]:
    """Extract unique hashed character 3-5 gram bucket indices."""
    padded = f" {text} "
    length = len(padded)
    grams: set[str] = set()
    for n in (3, 4, 5):
        if length >= n:
            grams.update(padded[i : i + n] for i in range(length - n + 1))
    crc32 = zlib.crc32
    return list({crc32(g.encode("utf-8")) % n_features for g in grams})


class SemanticClassifier:
    """Stage 2 stdlib-only hashed char n-gram (3-5) logistic regression."""

    def __init__(
        self,
        n_features: int = 16384,
        threshold: float = 0.60,
        train_seed: int = 42,
        train_size: int = 480,
    ) -> None:
        self.n_features = n_features
        self.threshold = threshold
        self.weights: list[float] = [0.0] * n_features
        self.bias: float = 0.0
        self.train_on_generator(seed=train_seed, count=train_size)

    def train_on_generator(self, seed: int = 42, count: int = 480) -> None:
        """Train classifier at startup on seeded TRAIN generator output."""
        labeled = generate_calls(count=count, seed=seed, split="train")
        self.fit(labeled)

    def fit(
        self,
        samples: list[LabeledCall],
        epochs: int = 30,
        lr: float = 0.4,
        l2: float = 1e-3,
        seed: int = 42,
    ) -> None:
        """Fit binary logistic regression via SGD on hashed n-gram features."""
        encoded: list[tuple[list[int], float]] = []
        for item in samples:
            # Focus Stage 2 on linguistic risk (clean/near-miss vs promise/abuse/obfuscated).
            # Exclude numeric PII and state-machine templates whose boilerplate overlaps clean calls.
            if item.label in (
                "SM_NO_IDENTITY_VERIFICATION",
                "SM_NO_RECORDING_NOTICE",
                "PII_CREDIT_CARD",
                "PII_AADHAAR",
                "PII_PAN",
                "PII_OTP_CVV",
            ):
                continue
            text = _extract_agent_text(item.call)
            buckets = _char_ngram_buckets(text, self.n_features)
            target = 1.0 if item.is_violation else 0.0
            encoded.append((buckets, target))

        rng = random.Random(seed)
        self.weights = [0.0] * self.n_features
        self.bias = 0.0

        for _ in range(epochs):
            rng.shuffle(encoded)
            for buckets, target in encoded:
                if not buckets:
                    continue
                inv_norm = 1.0 / math.sqrt(len(buckets))
                logit = self.bias + sum(self.weights[b] for b in buckets) * inv_norm
                pred = _sigmoid(logit)
                err = pred - target

                self.bias -= lr * err
                step = lr * err * inv_norm
                for b in buckets:
                    self.weights[b] = self.weights[b] * (1.0 - lr * l2) - step

    def predict_proba(self, call: Call) -> float:
        """Return violation probability in [0, 1] for a call."""
        text = _extract_agent_text(call)
        buckets = _char_ngram_buckets(text, self.n_features)
        if not buckets:
            return 0.0
        inv_norm = 1.0 / math.sqrt(len(buckets))
        logit = self.bias + sum(self.weights[b] for b in buckets) * inv_norm
        return _sigmoid(logit)

    def evaluate_escalation(self, call: Call) -> Finding | None:
        """Return a SOFT finding only when semantic score exceeds threshold."""
        score = self.predict_proba(call)
        if score >= self.threshold:
            return Finding(
                rule_id="SEMANTIC_RISK",
                severity=Severity.SOFT,
                evidence_span=f"score={score:.3f}",
            )
        return None
