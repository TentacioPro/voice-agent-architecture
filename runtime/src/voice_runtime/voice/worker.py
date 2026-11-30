"""The one LiveKit worker for every call (D050): the console's hosted calls and Studio's dispatched calls.

At prewarm it loads the runtime release from `VOICE_RELEASE_MANIFEST` and refuses to start if any emergency clip
the locale's rules need is missing or altered. Per call it resolves the published agent definition once (from
the Studio snapshot when the dispatch names a call, otherwise the release's default agent), pins it with the
release, and runs every turn through the `TurnRunner`. Run: `python src/voice_runtime/voice/worker.py start`.
"""

import asyncio
import functools
import json
import logging
import os
import re
import time
from pathlib import Path

import httpx
from aiohttp import ClientSession, ClientTimeout
from livekit.agents import AgentServer, AgentSession, JobContext, JobProcess, cli, room_io

from voice_runtime.voice.agents.flow_agent import FlowAgent, LLMReader, LLMWorder, SessionSink, TTSSynth
from voice_runtime.voice.definition import AgentDefinition, RuntimeRelease, pin_call
from voice_runtime.voice.providers import build_llm, build_stt, build_tts, turn_handling
from voice_runtime.voice.recorder import Recorder, attach
from voice_runtime.voice.turn.emergency import EmergencyAudio, required_clips
from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard
from voice_runtime.voice.turn.playback import PlaybackGate
from voice_runtime.voice.turn.runner import TurnRunner
from voice_runtime.voice.turn.trace import TraceEvent, TurnTrace
from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
from voice_runtime.workflow.civic.session import GrievanceSession, default_locale

logger = logging.getLogger(__name__)
WORKER_NAME = os.environ.get("VOICE_WORKER_NAME") or os.environ.get("STUDIO_AGENT_NAME", "voice-cascade")


class WebTrace:
    def __init__(self, ctx: JobContext):
        match = re.fullmatch(r"web-([a-f0-9]{32})", ctx.room.name)
        self.call_id = match[1] if match else None
        self.started = time.monotonic()
        self.queue = asyncio.Queue(maxsize=48)
        origin = os.getenv("VOICE_WEB_TRACE_URL", "").rstrip("/")
        secret = os.getenv("VOICE_WEB_TRACE_SECRET", "")
        self.sender = None
        if self.call_id and origin and secret:
            endpoint = f"{origin}/internal/calls/{self.call_id}/events"
            self.sender = asyncio.create_task(self.send(endpoint, secret))
        if self.call_id:
            ctx.add_shutdown_callback(self.close)

    def event(self, name, duration=None, turn=None):
        if not self.call_id:
            return
        details = {}
        if duration is not None:
            details["durationMs"] = round(duration * 1000, 1)
        if turn is not None:
            details["turn"] = turn
        event = {"name": name, "elapsedMs": round((time.monotonic() - self.started) * 1000, 1), "details": details}
        logger.info("voice_call_trace call_id=%s %s", self.call_id, event)
        if self.sender and not self.queue.full():
            self.queue.put_nowait(event)

    async def send(self, endpoint, secret):
        async with ClientSession(timeout=ClientTimeout(total=1.5), headers={"Authorization": f"Bearer {secret}"}) as client:
            while (first := await self.queue.get()) is not None:
                batch = [first]
                closing = False
                while len(batch) < 20 and not self.queue.empty():
                    event = self.queue.get_nowait()
                    if event is None:
                        closing = True
                        break
                    batch.append(event)
                try:
                    async with client.post(endpoint, json={"events": batch}) as response:
                        if response.status >= 400:
                            logger.debug("voice trace sink responded %s", response.status)
                except Exception as exc:
                    logger.debug("voice trace sink unavailable: %s", type(exc).__name__)
                if closing:
                    break

    async def close(self):
        self.event("worker_closed")
        if self.sender:
            if self.queue.full():
                self.queue.get_nowait()
            self.queue.put_nowait(None)
            try:
                await asyncio.wait_for(self.sender, 2)
            except TimeoutError:
                pass


def load_release() -> RuntimeRelease:
    path = os.environ.get("VOICE_RELEASE_MANIFEST", "")
    if not path:
        raise RuntimeError("Missing configuration: VOICE_RELEASE_MANIFEST")
    return RuntimeRelease.from_manifest(Path(path))


async def resolve_definition(call_id: str | None, release: RuntimeRelease) -> AgentDefinition:
    """The published definition for this call, read once: Studio's frozen snapshot, or the release's default."""
    api = os.environ.get("STUDIO_API_URL", "").rstrip("/")
    if call_id and api:
        token = os.environ.get("STUDIO_SERVICE_TOKEN", "")
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{api}/internal/calls/{call_id}/snapshot", headers={"Authorization": f"Bearer {token}"})
            r.raise_for_status()
            snap = r.json()
        return AgentDefinition.from_config(str(snap.get("agent_id")), str(snap.get("revision")), snap["config"])
    cfg = dict(release.default_agent)
    return AgentDefinition.from_config(str(cfg.pop("agent_id", "civic")), str(cfg.pop("version", release.id)), cfg)


def trace_sinks(web: WebTrace, recorder: Recorder | None) -> tuple:
    """Stage timings to the console trace (no text), and the full turn record to the Studio recorder."""
    turns: dict[str, int] = {}

    def to_web(e: TraceEvent) -> None:
        n = turns.setdefault(e.turn_id, len(turns) + 1)
        ms = e.details.get("elapsed_ms")
        web.event(e.name, None if ms is None else ms / 1000, n)

    def to_recorder(e: TraceEvent) -> None:
        if recorder is not None:
            recorder.emit("turn_trace", name=e.name, turn_id=e.turn_id, revision=e.revision, release=e.release,
                          agent_version=e.agent_version, at=e.at, **dict(e.details))

    return (to_web, to_recorder)


@functools.cache
def cached_release() -> RuntimeRelease:
    return load_release()


def prewarm(process: JobProcess) -> None:
    """Module-level so the job process can be started by pickling it (forkserver on Linux)."""
    from livekit.plugins import silero

    release = cached_release()
    clips_dir = Path(os.environ.get("VOICE_EMERGENCY_CLIPS_DIR", "emergency_clips"))
    process.userdata["vad"] = silero.VAD.load()
    needed = required_clips(default_locale(), release.languages)
    process.userdata["emergency"] = EmergencyAudio.for_release(release, clips_dir, needed)  # refuses if incomplete
    process.userdata["store"] = SQLiteDraftStore(os.environ.get("VOICE_DRAFT_DB", "drafts.sqlite3"))


async def handle_call(ctx: JobContext) -> None:
    """Module-level, like `prewarm`, so the job process can pickle it."""
    release = cached_release()
    meta = json.loads(ctx.job.metadata or "{}")
    web = WebTrace(ctx)
    call_id = meta.get("call_id") or web.call_id or ctx.room.name
    definition = await resolve_definition(meta.get("call_id"), release)
    pin = pin_call(call_id, release, lambda: definition)
    ctx.log_context_fields = {"call_id": call_id, "voice_release": release.id, "agent_version": definition.version}
    recorder = Recorder(call_id) if os.environ.get("STUDIO_API_URL") else None
    if recorder:
        recorder.start()
    web.event("worker_connecting")

    session = AgentSession(vad=ctx.proc.userdata["vad"], stt=build_stt(definition), tts=build_tts(definition),
                           turn_handling=turn_handling(definition),
                           aec_warmup_duration=float(definition.turn.get("aec_warmup_duration", 1.0)))
    if recorder:  # Studio's conversation, latency and state views read these events
        attach(session, recorder)
        recorder.emit("call_started", providers={"stt": dict(definition.stt), "llm": dict(definition.llm), "tts": dict(definition.tts)})
    sink = SessionSink(session)
    if recorder:  # this agent speaks outside the chat history, so both sides go to Studio from here
        sink.on_spoken = lambda text, cut: recorder.emit("message", role="assistant", text=text, interrupted=cut)

        @session.on("user_input_transcribed")
        def _caller_said(ev) -> None:
            if ev.is_final and ev.transcript.strip():
                recorder.emit("message", role="user", text=ev.transcript)

    gate = PlaybackGate(sink)
    sink.gate = gate
    state = GrievanceSession(call_id, store=ctx.proc.userdata["store"], agent_version=definition.version,
                             language=definition.language)
    runner = TurnRunner(
        session=state, pin=pin, gate=gate, reader=LLMReader(definition.understanding),
        worder=LLMWorder(build_llm(definition.llm)), synth=TTSSynth(session.tts),
        emergency_audio=ctx.proc.userdata["emergency"], filing_guard=FilingGuard.from_data(),
        grounding_guard=GroundingGuard.from_research(),
        trace=TurnTrace(pin, time.monotonic, trace_sinks(web, recorder)),
    )

    async def publish_card(card: dict) -> None:
        try:
            await ctx.room.local_participant.publish_data(json.dumps(card, ensure_ascii=False), reliable=True,
                                                          topic="nk.card")
        except Exception as exc:  # the page may have left; the call goes on
            logger.debug("card publish failed: %s", type(exc).__name__)

    agent = FlowAgent(runner, publish_card=lambda c: asyncio.ensure_future(publish_card(c)))

    @session.on("error")
    def on_error(event) -> None:
        web.event("worker_error")
        logger.warning("model_error call_id=%s release=%s recoverable=%s type=%s", call_id, release.id,
                       event.error.recoverable, type(event.error).__name__)

    async def finish() -> None:
        await agent.aclose()
        if recorder:
            await recorder.aclose()

    async def control(data) -> str:
        return await agent.control(data.payload)

    ctx.add_shutdown_callback(finish)
    await session.start(agent=agent, room=ctx.room, record=False,
                        room_options=room_io.RoomOptions(close_on_disconnect=True))
    ctx.room.local_participant.register_rpc_method("nk.control", control)
    web.event("worker_ready")


def build_server(release: RuntimeRelease) -> AgentServer:
    server = AgentServer(setup_fnc=prewarm)
    server.rtc_session(agent_name=WORKER_NAME)(handle_call)
    return server


if __name__ == "__main__":
    cli.run_app(build_server(load_release()))
