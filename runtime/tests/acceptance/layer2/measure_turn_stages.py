"""Lab latency comparison with fake providers (D050): the deterministic reader first with the LLM reading only when
the goal is still unfilled, against the LLM reading on every routine turn, and with speculative understanding (D051),
which starts the reading on the caller's pause. These are fake-provider timings for
attributing stages, not evidence for the 500 ms or 900 ms gates, which need caller-side hosted runs in staging.

Run from runtime/: uv run --locked python -m tests.acceptance.layer2.measure_turn_stages [--runs 20]
"""

from __future__ import annotations

import argparse
import asyncio
import statistics

from voice_runtime.voice.definition import AgentDefinition, RuntimeRelease, pin_call
from voice_runtime.voice.turn.emergency import EmergencyAudio
from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard
from voice_runtime.voice.turn.playback import PlaybackGate
from voice_runtime.voice.turn.runner import TurnRunner
from voice_runtime.voice.turn.trace import TurnTrace
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession

from .fakes import FakeReader, FakeSTT, FakeSynth, FakeWorder, RecordingSink

ASR, READ, PHRASE, TTS = 0.12, 0.25, 0.15, 0.06  # fake delays, seconds
POLICIES = ("when_unfilled", "always", "speculative")
TURNS = {
    "settled": ("Coimbatore Gandhipuram 3rd street-la streetlight rendu naala eriyala", {}),
    "unsettled": ("romba naala oru problem irukku", {"issue": "streetlight not burning"}),
}
STAGES = ("asr_final", "reading", "llm_first_phrase", "tts_first_audio", "first_audio_out")


async def one(policy: str, kind: str, release: RuntimeRelease, n: int) -> dict[str, float]:
    text, slots = TURNS[kind]
    pin = pin_call(f"m-{policy}-{kind}-{n}", release, lambda: AgentDefinition("civic-ta", "lab"))
    session = GrievanceSession(pin.call_id, store=SQLiteDraftStore(":memory:"), agent_version="lab")
    session.grant_consent("screen")
    sink = RecordingSink()
    trace = TurnTrace(pin, sink.clock)
    runner = TurnRunner(session=session, pin=pin, gate=PlaybackGate(sink), reader=FakeReader([slots], delay_s=READ),
                        worder=FakeWorder([[(PHRASE, "Sollunga.")]]), synth=FakeSynth(first_delay_s=TTS),
                        emergency_audio=EmergencyAudio({}), filing_guard=FilingGuard.from_data(),
                        grounding_guard=GroundingGuard.from_research(), trace=trace, clock=sink.clock,
                        reading="when_unfilled" if policy == "speculative" else policy)
    commit = asyncio.ensure_future(FakeSTT(ASR, clock=sink.clock).commit(text))
    if policy == "speculative":
        await asyncio.sleep(0)
        runner.on_pause(text)  # VAD's pause at the last word
    turn = await commit
    await runner.run_turn(turn)
    at = {e.name: e.at for e in trace.events}
    return {s: (at[s] - turn.last_word_at) * 1000 for s in STAGES if s in at}


async def main(runs: int) -> None:
    release = RuntimeRelease("rel-lab-measure")
    gate = release.deadlines.first_audio_gate_ms
    print(f"fake delays ms: asr {ASR * 1000:.0f}, llm reading {READ * 1000:.0f}, llm first phrase {PHRASE * 1000:.0f}, "
          f"tts first audio {TTS * 1000:.0f}; {runs} runs each; ms after the caller's last word (p50 / max)")
    print(f"{'policy':<14}{'turn':<11}" + "".join(f"{s:>20}" for s in STAGES) + f"{'over gate':>11}")
    for policy in POLICIES:
        for kind in TURNS:
            rows = [await one(policy, kind, release, i) for i in range(runs)]
            cells = []
            for s in STAGES:
                vals = [r[s] for r in rows if s in r]
                cells.append(f"{statistics.median(vals):>11.0f} / {max(vals):>5.0f}" if vals else f"{'-':>20}")
            over = sum(r.get("first_audio_out", 1e9) > gate for r in rows)
            print(f"{policy:<14}{kind:<11}" + "".join(f"{c:>20}" for c in cells) + f"{over:>8}/{runs}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=20)
    asyncio.run(main(parser.parse_args().runs))
