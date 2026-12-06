from __future__ import annotations

import asyncio
import inspect
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, Sequence

from auditor.models import Call, Finding, Severity, Verdict, VerdictStatus
from auditor.rules import RuleEngine
from auditor.semantic import SemanticClassifier

Stage1Hook = Callable[[Call], list[Finding] | Awaitable[list[Finding]]]
Stage2Hook = Callable[[Call], Finding | None | Awaitable[Finding | None]]


@dataclass(slots=True)
class _WorkItem:
    index: int
    call: Call


def _derive_status(findings: Sequence[Finding]) -> VerdictStatus:
    if any(f.severity == Severity.HARD for f in findings):
        return VerdictStatus.BLOCK
    if findings:
        return VerdictStatus.FLAG
    return VerdictStatus.PASS


class AuditPipeline:
    """Async bounded-queue audit pipeline with Stage 2 shedding and fail-closed timeouts."""

    def __init__(
        self,
        rule_engine: RuleEngine | None = None,
        semantic_classifier: SemanticClassifier | None = None,
        num_workers: int = 8,
        max_queue_size: int = 128,
        shed_ratio: float = 0.75,
        per_call_timeout_s: float = 1.0,
        stage1_hook: Stage1Hook | None = None,
        stage2_hook: Stage2Hook | None = None,
    ) -> None:
        if num_workers < 1:
            raise ValueError("num_workers must be >= 1")
        if max_queue_size < 1:
            raise ValueError("max_queue_size must be >= 1")
        self.rule_engine = rule_engine or RuleEngine()
        self.semantic_classifier = (
            semantic_classifier
            if semantic_classifier is not None
            else SemanticClassifier()
        )
        self.num_workers = num_workers
        self.max_queue_size = max_queue_size
        self.shed_waterline = max(1, int(max_queue_size * shed_ratio))
        self.per_call_timeout_s = per_call_timeout_s
        self._stage1_hook = stage1_hook
        self._stage2_hook = stage2_hook

        self.shed_count = 0
        self.timeout_count = 0
        self.error_count = 0
        self.max_observed_queue_depth = 0

    async def _run_stage1(self, call: Call) -> list[Finding]:
        if self._stage1_hook is not None:
            res = self._stage1_hook(call)
            if inspect.isawaitable(res):
                return await res
            return res
        return self.rule_engine.evaluate(call)

    async def _run_stage2(self, call: Call) -> Finding | None:
        if self._stage2_hook is not None:
            res = self._stage2_hook(call)
            if inspect.isawaitable(res):
                return await res
            return res
        return self.semantic_classifier.evaluate_escalation(call)

    async def _evaluate_call(self, call: Call, shed_stage2: bool) -> Verdict:
        start = time.perf_counter()
        try:
            verdict = await asyncio.wait_for(
                self._evaluate_inner(call, shed_stage2, start),
                timeout=self.per_call_timeout_s,
            )
            return verdict
        except asyncio.TimeoutError:
            self.timeout_count += 1
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return Verdict(
                call_id=call.call_id,
                status=VerdictStatus.NEEDS_REVIEW,
                findings=[],
                ruleset_version=self.rule_engine.ruleset_version,
                latency_ms=elapsed_ms,
            )
        except Exception:
            self.error_count += 1
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return Verdict(
                call_id=call.call_id,
                status=VerdictStatus.NEEDS_REVIEW,
                findings=[],
                ruleset_version=self.rule_engine.ruleset_version,
                latency_ms=elapsed_ms,
            )

    async def _evaluate_inner(
        self, call: Call, shed_stage2: bool, start: float
    ) -> Verdict:
        # Stage 1 ALWAYS runs and is never shed.
        findings = list(await self._run_stage1(call))
        status = _derive_status(findings)

        # Stage 2 may only escalate PASS -> FLAG and is shed under queue pressure.
        if status == VerdictStatus.PASS:
            if shed_stage2:
                self.shed_count += 1
            else:
                semantic_finding = await self._run_stage2(call)
                if semantic_finding is not None:
                    findings.append(semantic_finding)
                    status = VerdictStatus.FLAG

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return Verdict(
            call_id=call.call_id,
            status=status,
            findings=findings,
            ruleset_version=self.rule_engine.ruleset_version,
            latency_ms=elapsed_ms,
        )

    async def audit_batch(self, calls: Sequence[Call]) -> list[Verdict]:
        """Process a batch of calls concurrently using a bounded queue and N workers."""
        if not calls:
            return []

        queue: asyncio.Queue[_WorkItem | None] = asyncio.Queue(
            maxsize=self.max_queue_size
        )
        results: list[Verdict | None] = [None] * len(calls)

        async def producer() -> None:
            for idx, call in enumerate(calls):
                await queue.put(_WorkItem(index=idx, call=call))
                qsize = queue.qsize()
                if qsize > self.max_observed_queue_depth:
                    self.max_observed_queue_depth = qsize
                if (idx + 1) % self.num_workers == 0:
                    await asyncio.sleep(0)
            for _ in range(self.num_workers):
                await queue.put(None)

        async def worker() -> None:
            while True:
                item = await queue.get()
                if item is None:
                    queue.task_done()
                    break
                try:
                    # Check queue depth at dequeue time to detect backpressure.
                    under_pressure = queue.qsize() >= self.shed_waterline
                    results[item.index] = await self._evaluate_call(
                        item.call, shed_stage2=under_pressure
                    )
                finally:
                    queue.task_done()

        workers = [asyncio.create_task(worker()) for _ in range(self.num_workers)]
        await asyncio.gather(producer(), *workers)

        return [
            r
            if r is not None
            else Verdict(
                call_id=calls[i].call_id,
                status=VerdictStatus.NEEDS_REVIEW,
                findings=[],
                ruleset_version=self.rule_engine.ruleset_version,
                latency_ms=0.0,
            )
            for i, r in enumerate(results)
        ]

    async def audit_one(self, call: Call) -> Verdict:
        """Convenience helper to audit a single call through the pipeline."""
        return (await self.audit_batch([call]))[0]
