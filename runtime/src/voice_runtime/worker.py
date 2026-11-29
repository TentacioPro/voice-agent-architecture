import asyncio
import logging
import os
import re
import time
from dataclasses import dataclass

from aiohttp import ClientSession, ClientTimeout
from livekit.agents import Agent, AgentServer, AgentSession, JobContext, JobProcess, cli
from livekit.plugins import cartesia, deepgram, openai, silero

logger = logging.getLogger(__name__)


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


@dataclass(frozen=True)
class Release:
    id: str
    stt_model: str
    stt_language: str
    llm_model: str
    tts_model: str
    tts_voice: str
    tts_language: str

    @classmethod
    def from_environment(cls) -> "Release":
        keys = (
            "VOICE_RELEASE_ID", "VOICE_STT_MODEL", "VOICE_STT_LANGUAGE",
            "VOICE_LLM_MODEL", "VOICE_TTS_MODEL", "VOICE_TTS_VOICE",
            "VOICE_TTS_LANGUAGE", "LIVEKIT_URL", "LIVEKIT_API_KEY",
            "LIVEKIT_API_SECRET", "DEEPGRAM_API_KEY", "OPENAI_API_KEY",
            "CARTESIA_API_KEY",
        )
        settings = {key: os.environ.get(key, "").strip() for key in keys}
        missing = [key for key, value in settings.items() if not value]
        if missing:
            raise RuntimeError("Missing configuration: " + ", ".join(missing))
        return cls(*(settings[key] for key in keys[:7]))


def new_session(release: Release, vad: silero.VAD) -> AgentSession:
    return AgentSession(
        vad=vad,
        turn_handling={"turn_detection": "vad"},
        stt=deepgram.STT(model=release.stt_model, language=release.stt_language),
        llm=openai.LLM(model=release.llm_model),
        tts=cartesia.TTS(
            model=release.tts_model,
            voice=release.tts_voice,
            language=release.tts_language,
        ),
    )


def build_server(release: Release) -> AgentServer:
    def prewarm(process: JobProcess) -> None:
        process.userdata["vad"] = silero.VAD.load()

    server = AgentServer(setup_fnc=prewarm)

    @server.rtc_session(agent_name=os.environ.get("VOICE_WORKER_NAME", "voice-cascade"))
    async def handle_call(ctx: JobContext) -> None:
        ctx.log_context_fields = {"voice_release": release.id}
        session = new_session(release, ctx.proc.userdata["vad"])
        trace = WebTrace(ctx)
        trace.event("worker_connecting")
        turn = 0

        @session.on("conversation_item_added")
        def on_turn(event) -> None:
            nonlocal turn
            item = event.item
            if item.type != "message":
                return
            if item.role == "user":
                turn += 1
            for field, name in (
                ("transcription_delay", "asr_final"), ("end_of_turn_delay", "turn_committed"),
                ("llm_node_ttft", "llm_first_token"), ("llm_node_ttfs", "llm_first_phrase"),
                ("tts_node_ttfb", "tts_first_audio"), ("e2e_latency", "agent_response"),
            ):
                value = item.metrics.get(field)
                if isinstance(value, (int, float)):
                    trace.event(name, value, turn)

        @session.on("error")
        def on_error(event) -> None:
            trace.event("worker_error")
            logger.warning(
                "model_error room=%s release=%s recoverable=%s type=%s",
                ctx.room.name, release.id, event.error.recoverable,
                type(event.error).__name__,
            )

        await session.start(
            room=ctx.room,
            agent=Agent(instructions=(
                "You are an automated voice assistant. Keep turns concise and follow "
                "the caller's language. Do not claim to have performed actions."
            )),
            record=False,
        )
        await ctx.connect()
        trace.event("worker_ready")

    return server


if __name__ == "__main__":
    cli.run_app(build_server(Release.from_environment()))
