from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path
from typing import Any, Literal

from auditor.models import Call, Verdict

FsyncPolicy = Literal["always", "batch", "never"]
_GENESIS_HASH = "0" * 64


def compute_transcript_hash(call: Call) -> str:
    """Compute canonical SHA-256 hash of a call transcript."""
    payload = json.dumps(
        [[turn.speaker, turn.text] for turn in call.turns],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_idempotency_key(
    call_id: str, transcript_hash: str, ruleset_version: str
) -> str:
    """Idempotency key = sha256(call_id + transcript_hash + ruleset_version)."""
    raw = f"{call_id}{transcript_hash}{ruleset_version}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _compute_record_hash(record_body: dict[str, Any]) -> str:
    canonical = json.dumps(
        record_body, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class AuditLog:
    """Append-only, hash-chained, idempotent JSONL audit log."""

    def __init__(
        self,
        path: str | Path,
        fsync_policy: FsyncPolicy = "always",
        batch_fsync_size: int = 100,
    ) -> None:
        self.path = Path(path)
        self.fsync_policy: FsyncPolicy = fsync_policy
        self.batch_fsync_size = max(1, batch_fsync_size)
        self._lock = threading.Lock()
        self._seen_keys: set[str] = set()
        self._last_hash: str = _GENESIS_HASH
        self._pending_since_sync = 0
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.path.exists():
            return
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                data = json.loads(stripped)
                key = data.get("idempotency_key")
                if isinstance(key, str):
                    self._seen_keys.add(key)
                rec_hash = data.get("record_hash")
                if isinstance(rec_hash, str):
                    self._last_hash = rec_hash

    @property
    def count(self) -> int:
        """Number of unique audit entries recorded."""
        with self._lock:
            return len(self._seen_keys)

    def append(self, call: Call, verdict: Verdict) -> bool:
        """Atomically append a verdict if not already present; returns False on duplicate."""
        transcript_hash = compute_transcript_hash(call)
        idem_key = compute_idempotency_key(
            call.call_id, transcript_hash, verdict.ruleset_version
        )

        with self._lock:
            if idem_key in self._seen_keys:
                return False

            self.path.parent.mkdir(parents=True, exist_ok=True)
            body: dict[str, Any] = {
                "idempotency_key": idem_key,
                "call_id": call.call_id,
                "transcript_hash": transcript_hash,
                "ruleset_version": verdict.ruleset_version,
                "status": str(verdict.status),
                "findings": [
                    {
                        "rule_id": f.rule_id,
                        "severity": str(f.severity),
                        "evidence_span": f.evidence_span,
                    }
                    for f in verdict.findings
                ],
                "latency_ms": round(float(verdict.latency_ms), 4),
                "prev_hash": self._last_hash,
            }
            record_hash = _compute_record_hash(body)
            record = {**body, "record_hash": record_hash}
            encoded = (
                json.dumps(record, separators=(",", ":"), ensure_ascii=False)
                + "\n"
            ).encode("utf-8")

            flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
            fd = os.open(self.path, flags, 0o644)
            try:
                os.write(fd, encoded)
                self._pending_since_sync += 1
                if self.fsync_policy == "always" or (
                    self.fsync_policy == "batch"
                    and self._pending_since_sync >= self.batch_fsync_size
                ):
                    os.fsync(fd)
                    self._pending_since_sync = 0
            finally:
                os.close(fd)

            self._seen_keys.add(idem_key)
            self._last_hash = record_hash
            return True

    def sync(self) -> None:
        """Force an fsync on the log file if it exists."""
        with self._lock:
            if not self.path.exists():
                return
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND)
            try:
                os.fsync(fd)
                self._pending_since_sync = 0
            finally:
                os.close(fd)

    def verify_integrity(self) -> bool:
        """Verify JSON syntax, idempotency keys, uniqueness, and hash chain."""
        with self._lock:
            if not self.path.exists():
                return True

            seen: set[str] = set()
            expected_prev = _GENESIS_HASH
            try:
                with self.path.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        stripped = line.strip()
                        if not stripped:
                            continue
                        record = json.loads(stripped)
                        if not isinstance(record, dict):
                            return False
                        required = {
                            "idempotency_key",
                            "call_id",
                            "transcript_hash",
                            "ruleset_version",
                            "status",
                            "findings",
                            "latency_ms",
                            "prev_hash",
                            "record_hash",
                        }
                        if not required.issubset(record.keys()):
                            return False

                        expected_key = compute_idempotency_key(
                            str(record["call_id"]),
                            str(record["transcript_hash"]),
                            str(record["ruleset_version"]),
                        )
                        if record["idempotency_key"] != expected_key:
                            return False
                        if expected_key in seen:
                            return False
                        if record["prev_hash"] != expected_prev:
                            return False

                        body = {
                            k: v for k, v in record.items() if k != "record_hash"
                        }
                        if record["record_hash"] != _compute_record_hash(body):
                            return False

                        seen.add(expected_key)
                        expected_prev = record["record_hash"]
            except (OSError, ValueError, TypeError):
                return False

            return True
