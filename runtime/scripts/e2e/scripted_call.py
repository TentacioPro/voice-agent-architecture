"""Run scripted voice calls end to end against a running demo stack and report how the agent behaved.

Each caller line is spoken with Sarvam TTS into a real LiveKit room, so the call goes through the real worker,
speech-to-text, turn runner, Layer 3 session, LLM and text-to-speech. The report is the call's own transcript and
trace from the Studio API, plus the scenario's expectations. Nothing here touches production data.

Run from runtime/: uv run --locked python scripts/e2e/scripted_call.py tests/e2e/scenarios/streetlight_split.json
Needs SARVAM_API_KEY in the environment (or the repository root .env) and the demo stack from docker-compose.yml.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

import aiohttp
import numpy as np
from livekit import rtc
from livekit.plugins import sarvam

RATE = 24000
FRAME = RATE // 50  # 20 ms
ROOT = Path(__file__).resolve().parents[2]
CACHE = ROOT / "artifacts" / "e2e" / "tts-cache"
OUT = ROOT / "artifacts" / "e2e" / "runs"


def load_env() -> None:
    env = ROOT.parent / ".env"
    if "SARVAM_API_KEY" not in os.environ and env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("SARVAM_API_KEY="):
                os.environ["SARVAM_API_KEY"] = line.split("=", 1)[1].strip()


async def caller_audio(http: aiohttp.ClientSession, text: str, lang: str) -> np.ndarray:
    """The caller's line as 24 kHz mono int16, cached by text so reruns cost nothing."""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{hashlib.sha256(f'{lang}|{text}'.encode()).hexdigest()[:20]}.npy"
    if path.exists():
        return np.load(path)
    tts = sarvam.TTS(target_language_code=lang, model="bulbul:v3", speaker="shubh", speech_sample_rate=RATE,
                     http_session=http)
    parts = [np.frombuffer(bytes(ev.frame.data), dtype=np.int16) async for ev in tts.synthesize(text)]
    pcm = np.concatenate(parts) if parts else np.zeros(0, dtype=np.int16)
    np.save(path, pcm)
    return pcm


class Caller:
    """A caller that keeps sending audio (silence between lines, like a real microphone) and hears the agent."""

    def __init__(self, room: rtc.Room) -> None:
        self.room = room
        self.source = rtc.AudioSource(RATE, 1)
        self.queue: asyncio.Queue[np.ndarray] = asyncio.Queue()
        self.last_agent_sound = 0.0
        self.agent_started = asyncio.Event()

    async def start(self) -> None:
        track = rtc.LocalAudioTrack.create_audio_track("microphone", self.source)
        opts = rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        await self.room.local_participant.publish_track(track, opts)
        asyncio.create_task(self._pump())
        self.room.on("track_subscribed", lambda t, *_: asyncio.create_task(self._listen(t))
                     if t.kind == rtc.TrackKind.KIND_AUDIO else None)

    async def _pump(self) -> None:
        silence, pending = np.zeros(FRAME, dtype=np.int16), np.zeros(0, dtype=np.int16)
        nxt = time.perf_counter()
        while True:
            if not len(pending) and not self.queue.empty():
                pending = self.queue.get_nowait()
            chunk, pending = (pending[:FRAME], pending[FRAME:]) if len(pending) else (silence, pending)
            if len(chunk) < FRAME:
                chunk = np.pad(chunk, (0, FRAME - len(chunk)))
            await self.source.capture_frame(rtc.AudioFrame(chunk.tobytes(), RATE, 1, FRAME))
            nxt += 0.02
            await asyncio.sleep(max(0.0, nxt - time.perf_counter()))

    async def _listen(self, track: rtc.Track) -> None:
        async for ev in rtc.AudioStream(track, sample_rate=RATE, num_channels=1):
            samples = np.frombuffer(bytes(ev.frame.data), dtype=np.int16).astype(np.float32)
            if samples.size and np.sqrt(np.mean(samples**2)) > 300:
                self.last_agent_sound = time.perf_counter()
                self.agent_started.set()

    async def say(self, pcm: np.ndarray) -> None:
        await self.queue.put(pcm)
        await asyncio.sleep(len(pcm) / RATE)

    async def wait_reply(self, start_timeout: float, quiet: float = 2.2) -> bool:
        """True once the agent spoke and then stayed quiet; False when it never started."""
        self.agent_started.clear()
        try:
            await asyncio.wait_for(self.agent_started.wait(), start_timeout)
        except TimeoutError:
            return False
        while time.perf_counter() - self.last_agent_sound < quiet:
            await asyncio.sleep(0.1)
        return True


async def run(scenario_path: Path, base: str) -> dict:
    sc = json.loads(scenario_path.read_text(encoding="utf-8"))
    async with aiohttp.ClientSession() as http:
        pw = os.environ.get("STUDIO_ADMIN_PASSWORD", "nammakural")
        async with http.post(f"{base}/v1/login", json={"username": "admin", "password": pw}) as r:
            admin = (await r.json())["token"]
        auth = {"Authorization": f"Bearer {admin}"}
        async with http.post(f"{base}/v1/calls", json={"agent_id": sc.get("agent", "civic-grievance"), "test": False},
                             headers=auth) as r:
            call = await r.json()
        if "token" not in call:
            raise SystemExit(f"call not created: {call}")
        lines = [await caller_audio(http, s["say"], sc.get("lang", "ta-IN")) if "say" in s else None for s in sc["steps"]]

        room = rtc.Room()
        await room.connect(call["livekit_url"], call["token"])
        caller = Caller(room)
        await caller.start()
        heard = [await caller.wait_reply(25)]  # the greeting
        for step, pcm in zip(sc["steps"], lines, strict=True):
            if pcm is not None:
                await caller.say(pcm)
            if step.get("then_pause"):
                await asyncio.sleep(step["then_pause"])
                continue
            heard.append(await caller.wait_reply(step.get("reply_within", 12)))
        await asyncio.sleep(2)
        await room.disconnect()
        await asyncio.sleep(3)

        async with http.get(f"{base}/v1/calls/{call['call_id']}/turns", headers=auth) as r:
            turns = (await r.json())["items"]
        async with http.get(f"{base}/v1/calls/{call['call_id']}/events", headers=auth) as r:
            events = (await r.json())["items"]
    return {"scenario": sc, "call_id": call["call_id"], "heard": heard, "turns": turns, "events": events}


def report(res: dict) -> tuple[str, list[str]]:
    sc, turns, events = res["scenario"], res["turns"], res["events"]
    trace = [e["data"] for e in events if e["kind"] == "turn_trace"]
    first_audio = [round(t["elapsed_ms"]) for t in trace if t.get("name") == "first_audio_out" and "elapsed_ms" in t]
    fallbacks = sum(1 for t in trace if t.get("name") == "fallback")
    llm_replies = sum(1 for t in trace if t.get("name") == "turn_summary" and t.get("reply") == "llm")
    agent = [t["agent_text"] for t in turns if t.get("agent_text")]
    joined = " ".join(agent)
    problems = []
    # A caller row with no reply is fine when the caller kept talking (the next row is theirs: one merged turn).
    silent = [t["n"] for i, t in enumerate(turns) if t.get("user_text") and not t.get("agent_text")
              and not (i + 1 < len(turns) and turns[i + 1].get("user_text"))]
    if silent:
        problems.append(f"caller turns with no agent reply: {silent}")
    repeats = [a for a, b in zip(agent, agent[1:], strict=False) if a == b]
    if repeats:
        problems.append(f"agent repeated itself word for word {len(repeats)} time(s)")
    exp = sc.get("expect", {})
    for word in exp.get("agent_mentions", []):
        if word.lower() not in joined.lower():
            problems.append(f"agent never mentioned {word!r}")
    if exp.get("draft_saved") and "DRAFT-" not in joined:
        problems.append("no draft number was spoken")
    if exp.get("draft_saved") is False and "DRAFT-" in joined:
        problems.append("a draft was saved but should not have been")
    for word in exp.get("agent_never", []):
        if word.lower() in joined.lower():
            problems.append(f"agent said {word!r}")
    lines = [f"# {sc['name']}  ({res['call_id']})", "", sc.get("why", ""), ""]
    for t in turns:
        if t.get("user_text"):
            lines.append(f"- **Caller (heard as):** {t['user_text']}")
        if t.get("agent_text"):
            lines.append(f"- **Agent:** {t['agent_text']}")
    lines += ["", f"First audio per turn (ms): {first_audio}", f"Deadline fallbacks: {fallbacks}, LLM-worded replies: "
              f"{llm_replies}", f"Agent replies heard after each step: {res['heard']}", "",
              "**Problems:** " + ("none" if not problems else "; ".join(problems))]
    return "\n".join(lines), problems


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("scenarios", nargs="+", type=Path)
    ap.add_argument("--base", default="http://localhost:8000")
    args = ap.parse_args()
    load_env()
    OUT.mkdir(parents=True, exist_ok=True)
    failed = 0
    for path in args.scenarios:
        res = asyncio.run(run(path, args.base))
        text, problems = report(res)
        failed += bool(problems)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        (OUT / f"{stamp}-{path.stem}.md").write_text(text, encoding="utf-8")
        (OUT / f"{stamp}-{path.stem}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        print(text, "\n")
    print(f"{len(args.scenarios) - failed} of {len(args.scenarios)} scenarios had no problems")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
