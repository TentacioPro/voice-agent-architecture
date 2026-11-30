"""Read-only lookups run in parallel with per-tool timeouts and dedup by (tool, args); results from an
older turn epoch are dropped.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from voice_runtime.workflow.civic.core.contracts import ResponseSchedule, SideEffectClass, ToolCallSpec

ToolHandler = Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]


@dataclass
class ToolOutcome:
    name: str
    epoch: int
    ok: bool
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    latency_ms: float = 0.0
    coalesced: bool = False
    dropped_stale: bool = False
    progressive_narration_emitted: bool = False
    response_schedule: ResponseSchedule = ResponseSchedule.WHEN_IDLE


class DynamicToolEngine:
    def __init__(self, progress_bridge_threshold_ms: float = 500.0) -> None:
        self.handlers: Dict[str, ToolHandler] = {}
        self.progress_bridge_threshold_ms = progress_bridge_threshold_ms
        self._inflight: Dict[str, asyncio.Task] = {}
        self._prefetch_cache: Dict[str, Tuple[float, Dict[str, Any]]] = {}
        self._prefetch_ttl_s: float = 15.0

    def register(self, name: str, handler: ToolHandler) -> None:
        self.handlers[name] = handler

    async def execute_one(
        self,
        spec: ToolCallSpec,
        is_epoch_current: Callable[[int], bool],
        on_progress_bridge: Optional[Callable[[str], Awaitable[None]]] = None,
        timeout_s: float = 3.0,
    ) -> ToolOutcome:
        t0 = time.monotonic()
        if spec.name not in self.handlers:
            return ToolOutcome(name=spec.name, epoch=spec.epoch, ok=False, error=f"unregistered_tool:{spec.name}")

        key = spec.args_hash()
        # 1. Check speculative prefetch cache for read-only tools
        if spec.side_effect_class == SideEffectClass.READ_ONLY and key in self._prefetch_cache:
            ts, cached = self._prefetch_cache[key]
            if (time.monotonic() - ts) <= self._prefetch_ttl_s:
                if not is_epoch_current(spec.epoch):
                    return ToolOutcome(name=spec.name, epoch=spec.epoch, ok=False, dropped_stale=True)
                return ToolOutcome(
                    name=spec.name,
                    epoch=spec.epoch,
                    ok=True,
                    result=cached,
                    latency_ms=round((time.monotonic() - t0) * 1000.0, 2),
                    coalesced=True,
                    response_schedule=spec.response_schedule,
                )

        # 2. In-flight deduplication/coalescing by (tool_name, args_hash)
        coalesced = False
        if key in self._inflight:
            task = self._inflight[key]
            coalesced = True
        else:
            task = asyncio.create_task(self.handlers[spec.name](spec.arguments))
            self._inflight[key] = task

            def _done(_t: asyncio.Task) -> None:
                self._inflight.pop(key, None)

            task.add_done_callback(_done)

        # 3. Progressive narration ONLY if tool exceeds 500 ms (zero fillers on fast turns)
        narration_emitted = False
        threshold_s = self.progress_bridge_threshold_ms / 1000.0
        try:
            done, _ = await asyncio.wait({task}, timeout=threshold_s)
            if not done:
                if on_progress_bridge and is_epoch_current(spec.epoch):
                    narration_emitted = True
                    await on_progress_bridge(f"Checking {spec.name.replace('_', ' ')} for you now.")
                result = await asyncio.wait_for(asyncio.shield(task), timeout=max(0.1, timeout_s - threshold_s))
            else:
                result = task.result()
        except Exception as exc:
            # Drop stale exceptions if epoch changed while tool was in flight
            if not is_epoch_current(spec.epoch):
                return ToolOutcome(name=spec.name, epoch=spec.epoch, ok=False, dropped_stale=True)
            return ToolOutcome(
                name=spec.name,
                epoch=spec.epoch,
                ok=False,
                error=str(exc),
                latency_ms=round((time.monotonic() - t0) * 1000.0, 2),
                coalesced=coalesced,
                progressive_narration_emitted=narration_emitted,
                response_schedule=spec.response_schedule,
            )

        # Drop stale result if epoch bumped while waiting
        if not is_epoch_current(spec.epoch):
            return ToolOutcome(name=spec.name, epoch=spec.epoch, ok=False, dropped_stale=True)

        return ToolOutcome(
            name=spec.name,
            epoch=spec.epoch,
            ok=True,
            result=result,
            latency_ms=round((time.monotonic() - t0) * 1000.0, 2),
            coalesced=coalesced,
            progressive_narration_emitted=narration_emitted,
            response_schedule=spec.response_schedule,
        )

    async def execute_parallel_readonly(
        self,
        specs: List[ToolCallSpec],
        is_epoch_current: Callable[[int], bool],
        on_progress_bridge: Optional[Callable[[str], Awaitable[None]]] = None,
    ) -> List[ToolOutcome]:
        """Runs multiple read-only tools concurrently and aggregates their outcomes."""
        ro_specs = [s for s in specs if s.side_effect_class == SideEffectClass.READ_ONLY]
        if not ro_specs:
            return []
        tasks = [self.execute_one(s, is_epoch_current, on_progress_bridge) for s in ro_specs]
        return list(await asyncio.gather(*tasks))
