"""Generic LiveKit Agents worker for every studio agent.

One worker image serves all agents. The studio API mints the caller's token with an explicit
dispatch to `studio-runtime` and the call id as dispatch metadata; the worker fetches that call's
frozen config snapshot and builds the agent by its `architecture`.

Run: python -m voice_runtime.voice.studio_worker start   (or `dev` for hot reload)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os

import httpx
from livekit.agents import AgentServer, JobContext, JobProcess, cli, room_io

from voice_runtime.voice.factory import build_agent, build_llm, provider_summary, turn_handling_from
from voice_runtime.voice.recorder import Recorder, attach

log = logging.getLogger("studio-worker")
AGENT_NAME = os.environ.get("STUDIO_AGENT_NAME", "studio-runtime")


def prewarm(proc: JobProcess) -> None:
    from livekit.plugins import silero

    proc.userdata["vad"] = silero.VAD.load()
    from voice_runtime.workflow.civic.engine import CivicEngine

    proc.userdata["civic_engine"] = CivicEngine()  # loads YAML packs once per process


server = AgentServer(setup_fnc=prewarm, num_idle_processes=int(os.environ.get("STUDIO_IDLE_PROCS", "1")))


async def fetch_snapshot(call_id: str) -> dict:
    api = os.environ.get("STUDIO_API_URL", "http://api:8000").rstrip("/")
    async with httpx.AsyncClient(timeout=5.0) as c:
        r = await c.get(f"{api}/internal/calls/{call_id}/snapshot",
                        headers={"Authorization": f"Bearer {os.environ.get('STUDIO_SERVICE_TOKEN', '')}"})
        r.raise_for_status()
        return r.json()


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: JobContext) -> None:
    from livekit.agents import AgentSession
    from livekit.plugins import sarvam

    meta = json.loads(ctx.job.metadata or "{}")
    call_id = meta["call_id"]
    snap = await fetch_snapshot(call_id)
    cfg = snap["config"]
    ctx.log_context_fields = {"call_id": call_id, "agent": snap.get("agent_id"), "revision": snap.get("revision")}

    rec = Recorder(call_id)
    rec.start()
    rec.emit("call_started", agent_id=snap.get("agent_id"), revision=snap.get("revision"),
             providers=provider_summary(cfg), room=ctx.room.name)

    stt_cfg, tts_cfg = cfg.get("stt", {}), cfg.get("tts", {})
    lang = cfg.get("language", "ta-IN")
    session = AgentSession(
        stt=sarvam.STT(language=stt_cfg.get("language", lang), model=stt_cfg.get("model", "saaras:v3"),
                       mode=stt_cfg.get("mode", "transcribe"), keyterms=stt_cfg.get("keyterms") or None,
                       high_vad_sensitivity=stt_cfg.get("high_vad_sensitivity")),
        tts=sarvam.TTS(target_language_code=tts_cfg.get("language", lang), model=tts_cfg.get("model", "bulbul:v3"),
                       speaker=tts_cfg.get("speaker", "kavitha"), pace=float(tts_cfg.get("pace", 1.0))),
        vad=ctx.proc.userdata["vad"],
        turn_handling=turn_handling_from(cfg, vad_available=True),
        aec_warmup_duration=float(cfg.get("turn", {}).get("aec_warmup_duration", 1.0)),
    )
    attach(session, rec)

    nudges = {"n": 0}

    @session.on("user_state_changed")
    def _away(ev) -> None:
        # LiveKit marks the caller "away" after user_away_timeout (15 s) of silence. Re-prompt once or twice
        # instead of sitting silent (blueprint E: silence and re-prompts), then end politely.
        if ev.new_state != "away":
            return
        nudges["n"] += 1
        p = cfg.get("prompts", {})
        if nudges["n"] <= int(cfg.get("max_nudges", 2)):
            text = p.get("nudge") or cfg.get("nudge") or "கேக்குதா? சொல்லுங்க."
            rec.emit("nudge", n=nudges["n"])
            session.say(text)
        else:
            rec.emit("nudge", n=nudges["n"], ended=True)
            session.say(p.get("goodbye_silent") or "சத்தம் கேட்கவில்லை. மீண்டும் அழையுங்கள். நன்றி.")
            session.shutdown(drain=True)

    agent = build_agent(
        cfg["architecture"], call_id=call_id, cfg=cfg,
        on_decision=lambda d: rec.emit("decision", _decision_summary(d)),
        llm_impl=build_llm(cfg) if cfg["architecture"] == "rag_llm" else None,
        engine=ctx.proc.userdata.get("civic_engine"),
    )

    if hasattr(agent, "card"):
        # Civic agent: the caller's page shows the live draft and can consent, confirm or type (A8, I2).
        async def _publish_card(card: dict) -> None:
            try:
                await ctx.room.local_participant.publish_data(json.dumps(card, ensure_ascii=False), reliable=True, topic="nk.card")
            except Exception as e:  # the page may have left; the call goes on
                log.warning("card publish failed: %s", type(e).__name__)

        agent.on_card = lambda c: asyncio.ensure_future(_publish_card(c))

        async def _control(data) -> str:
            try:
                req = json.loads(data.payload or "{}")
            except ValueError:
                return json.dumps({"ok": False, "error": "bad json"})
            action = req.get("action")
            rec.emit("screen_action", action=action)
            if action == "text":
                text = str(req.get("text") or "").strip()[:500]
                if text:
                    session.interrupt()
                    session.generate_reply(user_input=text)  # same llm_node path as speech
                return json.dumps({"ok": True})
            if action in ("consent", "confirm"):
                d = await (agent.screen_consent() if action == "consent" else agent.screen_confirm())
                if d.get("tts_text"):
                    session.interrupt()
                    session.say(d["tts_text"])
                return json.dumps({"ok": d.get("kind") != "screen_confirm_refused", "kind": d.get("kind")}, ensure_ascii=False)
            if action == "card":
                return json.dumps(agent.card(), ensure_ascii=False)
            return json.dumps({"ok": False, "error": f"unknown action {action}"})

    async def _finish() -> None:
        rec.emit("call_finished")
        await rec.aclose()

    ctx.add_shutdown_callback(_finish)
    await session.start(agent=agent, room=ctx.room,
                        room_options=room_io.RoomOptions(close_on_disconnect=True))
    if hasattr(agent, "card"):
        # the room is connected only after session.start; RPC needs the local participant
        ctx.room.local_participant.register_rpc_method("nk.control", _control)
        agent.on_card(agent.card())


_KEEP = ("kind", "state", "epoch", "case_id", "case_status", "case_status_display", "confirmation_count",
         "missing_slots", "filled_slots", "safety_verdict", "call_ended", "needs_disambiguation",
         "stage_timings_ms", "active_agent_id", "retrieved", "allowed_numbers", "dropped_sentences",
         "tts_text", "draft_revision", "wiped", "sealed_case", "user_text", "source", "reason",
         "was_fallback", "active_goal", "repair", "repeat_avoided", "handoff_available", "understanding")


def _decision_summary(d: dict) -> dict:
    return {k: d.get(k) for k in _KEEP if k in d}


if __name__ == "__main__":
    cli.run_app(server)
