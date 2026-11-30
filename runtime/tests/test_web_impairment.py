"""Paired clean and impaired calls through the React Call button and the deterministic responder.

The fault runs in a sidecar inside the LiveKit container's network namespace. It drops only the
caller's media ports, new ICE flows and ICE/TCP. Signaling stays up. Run with
``./scripts/run-lab.ps1 -Gate impair``.

Cases:
- ``clean``: two marker exchanges with no fault.
- ``link-drop``: an 8 s media outage during the first reply. The watchdog shows "Reconnecting audio",
  the call recovers, no stale reply audio plays, and the second exchange succeeds.
- ``link-lost``: the outage never lifts. The watchdog ends the call with a clear retry state.
- ``bandwidth``, ``jitter``, ``burst-loss``: one clean exchange, then five more under a pinned netem
  profile on the caller's media in both directions (see ``infra/impair/fault.sh``). Every exchange must
  decode in both directions, and the watchdog must not report a stall.
"""

import asyncio
import contextlib
import io
import json
import os
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import aiohttp
import pytest
from aiohttp import web
from livekit import api
from playwright.async_api import async_playwright, expect

from voice_runtime.media.console import WEB_DIST, Settings, create_app
from voice_runtime.media.probe import run_probe

HARNESS = Path(__file__).with_name("fixtures") / "react_call_harness.js"
ARTIFACTS = Path(__file__).resolve().parents[1] / "artifacts" / "impairment"
FAULT_CONTAINER = os.getenv("VOICE_LAB_FAULT_CONTAINER", "")
KEY, SECRET = "layer12lab", "layer12-local-test-credentials-only"
REPLY_MS = 3000
OUTAGE_S = 8
# Mirrors mediaWatchdog in web/src/call-client.js: stall after 2.5 s, end the call after 20 s.
STALL_MS, GIVE_UP_MS = 2500, 20000
LOST_MESSAGE = "The connection was lost. Check your network and call again."
SHAPES = ("bandwidth", "jitter", "burst-loss")
SHAPED_EXCHANGES = 5
SHAPED_REPLY_MS = 1000

pytestmark = [
    pytest.mark.layer1,
    pytest.mark.impair,
    pytest.mark.skipif(not (os.getenv("VOICE_LAB_URL") and os.getenv("VOICE_LAB_BROWSER")), reason="Local lab is unset"),
    pytest.mark.skipif(not FAULT_CONTAINER, reason="Start the lab with -Gate impair to enable media faults"),
    pytest.mark.skipif(not (WEB_DIST / "index.html").is_file(), reason="Build the React console to run this test"),
]


async def fault(*args: str) -> str:
    process = await asyncio.create_subprocess_exec(
        "docker", "exec", FAULT_CONTAINER, "fault", *args,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
    )
    out, err = await process.communicate()
    if process.returncode:
        raise RuntimeError(f"fault {' '.join(args)} failed: {err.decode().strip() or out.decode().strip()}")
    return out.decode()


async def server_ports() -> list[int]:
    """UDP ports LiveKit has bound in the media range.

    Docker Desktop rewrites the server's source port, so the browser sees a peer-reflexive port that
    never appears inside the container. Read the ports server-side instead.
    """
    return [int(line) for line in (await fault("ports")).split()]


async def wait_for(page, expression: str, argument=None, timeout: float = 20):
    """Poll a harness expression until it returns a truthy value."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = await page.evaluate(expression, argument)
        if value:
            return value
        await asyncio.sleep(0.05)
    raise AssertionError(f"Timed out waiting for {expression}")


async def now(page) -> float:
    return await page.evaluate("() => window.callHarness.now()")


async def reply_after(page, start: float, timeout: float = 20) -> dict:
    return await wait_for(
        page, "start => window.callHarness.replies().find(r => r.state === 'on' && r.time > start)", start, timeout,
    )


async def room_tracks(url: str, room: str) -> dict:
    async with api.LiveKitAPI(url.replace("ws://", "http://"), KEY, SECRET) as client:
        listing = await client.room.list_participants(api.ListParticipantsRequest(room=room))
    return {
        participant.identity: sum(1 for track in participant.tracks if track.type == api.TrackType.AUDIO)
        for participant in listing.participants
    }


async def operator_trace(url: str, code: str, call_id: str) -> dict:
    async with aiohttp.ClientSession() as session:
        async with session.post(f"{url}/api/calls/{call_id}/operator", json={"code": code}) as response:
            access = (await response.json())["access"]
        async with session.get(f"{url}/api/calls/{call_id}", headers={"Authorization": f"Bearer {access}"}) as response:
            return await response.json()


async def start_call(page, code: str, evidence: dict) -> tuple[str, list[int]]:
    """Press Call and attribute LiveKit's newly bound media ports to this caller."""
    # Ports from an earlier call can still be bound. Attribute only new ones to this caller.
    baseline = set(await server_ports())
    await page.get_by_label("Access code").fill(code)
    await page.get_by_role("button", name="Call", exact=True).click()
    await expect(page.locator(".call-status")).to_have_text("Connected", timeout=15000)
    call_id = await page.get_by_label("Call ID").input_value()
    evidence["callId"] = call_id
    # Only the caller is in the room yet. Wait for a connected media path and a stable port set.
    await wait_for(page, "async () => (await window.callHarness.paths()).some(p => p.state === 'connected')")
    ports, previous = [], None
    for _ in range(40):
        ports = sorted(set(await server_ports()) - baseline)
        if ports and ports == previous:
            break
        previous = ports
        await asyncio.sleep(0.25)
    assert ports, "LiveKit bound no media port for the caller"
    evidence["callerServerPorts"] = ports
    evidence["baselinePorts"] = sorted(baseline)
    return call_id, ports


async def cut_media(page, caller_ports: list[int], evidence: dict) -> tuple[float, float]:
    """Drop the caller's media and require the watchdog's reconnecting state."""
    responder_ports = sorted(set(await server_ports()) - set(caller_ports) - set(evidence["baselinePorts"]))
    assert responder_ports, "Responder shares the caller's media port"
    evidence["responderServerPorts"] = responder_ports
    fault_start = await now(page)
    await fault("drop", ",".join(map(str, caller_ports)))
    fault_active = await now(page)
    # The SDK alone waits for ICE to fail, about 30 s in Chromium. The app must say so within seconds.
    await expect(page.locator(".call-status")).to_have_text("Reconnecting audio", timeout=STALL_MS + 2500)
    evidence["fault"] = {
        "ports": caller_ports,
        "applyMs": round((fault_active - fault_start) * 1000),
        "uiReconnectingAfterMs": round((await now(page) - fault_active) * 1000),
    }
    return fault_start, fault_active


async def recover(page, first_reply: dict, fault_start: float, fault_active: float, evidence: dict) -> float:
    """Hold a fixed outage past the end of the old reply, lift it, and wait for media and the UI."""
    ice_down = await wait_for(
        page, "since => window.callHarness.iceStates().find(s => s.state === 'disconnected' && s.time > since)",
        fault_start, timeout=OUTAGE_S + 5,
    )
    await wait_for(page, "end => window.callHarness.now() > end", fault_active + OUTAGE_S, timeout=OUTAGE_S + 5)
    assert await now(page) > first_reply["time"] + REPLY_MS / 1000, "Old reply was still playing at lift"
    evidence["inboundBeforeLift"] = await page.evaluate("() => window.callHarness.inbound()")
    lift = await now(page)
    await fault("clear")
    lifted = await now(page)
    ice_up = await wait_for(
        page, "since => window.callHarness.iceStates().find(s => s.state === 'connected' && s.time > since)",
        lift, timeout=45,
    )
    await expect(page.locator(".call-status")).to_have_text("Connected", timeout=15000)
    evidence["fault"].update({
        "outageMs": round((lifted - fault_active) * 1000),
        "iceDisconnectedAfterMs": round((ice_down["time"] - fault_active) * 1000),
        # Measured from the start of the clear command. The rules drop within clearExecMs.
        "clearExecMs": round((lifted - lift) * 1000),
        "iceConnectedAfterLiftMs": round((ice_up["time"] - lift) * 1000),
        "uiConnectedAfterLiftMs": round((await now(page) - lift) * 1000),
    })
    return lift


async def check_recovered_call(page, lab_url: str, call_id: str, since: float, evidence: dict) -> None:
    # The old reply ended at the responder. Any 900 Hz onset from here to the second marker is stale.
    await asyncio.sleep(2.0)
    evidence["inboundAfterRecovery"] = await page.evaluate("() => window.callHarness.inbound()")
    stale = await page.evaluate(
        "since => window.callHarness.replies().filter(r => r.state === 'on' && r.time > since)", since,
    )
    assert not stale, f"Old reply audio played after recovery: {stale}"

    elements = await page.evaluate("() => window.callHarness.audioElements()")
    tracks = await room_tracks(lab_url, f"web-{call_id}")
    evidence["tracks"] = {"browserAudioElements": elements, "server": tracks}
    assert elements == 1, f"Expected one remote audio element, found {elements}"
    assert tracks == {f"caller-{call_id}": 1, f"agent-{call_id}": 1}, tracks

    second = await page.evaluate("() => window.callHarness.sendMarker(0.9)")
    reply = await reply_after(page, second, timeout=15)
    evidence["exchange2"] = {"markerRttMs": round((reply["time"] - second) * 1000)}
    if "iceConnectedAfterLiftMs" in evidence.get("fault", {}):
        # Reconnect time plus one marker round trip. The raw lift-to-reply time also includes this
        # test's deliberate stale-audio window, so it is kept separately.
        evidence["fault"]["restoreTwoWayMs"] = evidence["fault"]["iceConnectedAfterLiftMs"] + evidence["exchange2"]["markerRttMs"]
        evidence["fault"]["liftToSecondReplyMs"] = round((reply["time"] - since) * 1000)
    evidence["pathsAfter"] = await page.evaluate("() => window.callHarness.paths()")


def split_legs(evidence: dict) -> None:
    """Split each shaped round trip into caller-to-agent and agent-to-caller legs.

    The browser and the responder share the host's wall clock. Each leg includes marker detection and
    receiver buffering at its end, as the round trip does.
    """
    shaped = evidence.get("shaped")
    if not shaped:
        return
    heard = {r["exchange"]: r for r in evidence["responder"] if r["event"] == "received"}
    started = {r["exchange"]: r for r in evidence["responder"] if r["event"] == "reply_started"}

    def wall(event):
        return datetime.fromisoformat(event["time"]).timestamp() * 1000

    legs = []
    for index, marker in enumerate(shaped["walls"]):
        exchange = index + 2  # Exchange 1 ran before shaping.
        leg = {"exchange": exchange}
        if exchange in heard:
            leg["callerToAgentMs"] = round(wall(heard[exchange]) - marker["markerWall"])
        if exchange in started and "replyWall" in marker:
            leg["agentToCallerMs"] = round(marker["replyWall"] - wall(started[exchange]))
        legs.append(leg)
    shaped["legs"] = legs


def inbound_delta(before: list[dict], after: list[dict]) -> dict:
    """Change in the caller's inbound audio counters for the one remote stream."""
    if len(before) != 1 or len(after) != 1:
        return {"before": before, "after": after}
    return {key: round(after[0][key] - before[0][key], 3) for key in after[0] if key in before[0] and key != "ssrc"}


async def shaped_exchanges(page, caller_ports: list[int], first_reply: dict, case: str, evidence: dict) -> None:
    """Run marker exchanges under a netem profile on the caller's media, in both directions."""
    await wait_for(page, "start => window.callHarness.replies().find(r => r.state === 'off' && r.time > start)",
                   first_reply["time"], timeout=10)
    before = await page.evaluate("() => window.callHarness.inbound()")
    await fault("shape", ",".join(map(str, caller_ports)), case)
    shaped_from = await now(page)
    await asyncio.sleep(2.0)  # Let the jitter buffer and congestion control settle on the new path.
    rtts, walls = [], []
    evidence["shaped"] = {"profile": case, "markerRttMs": rtts, "walls": walls}
    for _ in range(SHAPED_EXCHANGES):
        start = await page.evaluate("() => window.callHarness.sendMarker(0.9)")
        walls.append({"markerWall": await page.evaluate("t => window.callHarness.wallAt(t)", start)})
        reply = await reply_after(page, start, timeout=10)
        walls[-1]["replyWall"] = await page.evaluate("t => window.callHarness.wallAt(t)", reply["time"])
        rtts.append(round((reply["time"] - start) * 1000))
        await wait_for(page, "start => window.callHarness.replies().find(r => r.state === 'off' && r.time > start)",
                       reply["time"], timeout=10)
        await asyncio.sleep(0.5)
    after = await page.evaluate("() => window.callHarness.inbound()")
    statuses = await page.evaluate("() => window.callHarness.statuses()")
    stalls = [s for s in statuses if s["status"] != "Connected" and (s["time"] or 0) >= shaped_from]
    ordered = sorted(rtts)
    evidence["shaped"].update({
        "p50Ms": ordered[len(ordered) // 2],
        "maxMs": ordered[-1],
        "inbound": inbound_delta(before, after),
        "netem": await fault("show"),
    })
    await fault("clear")
    assert not stalls, f"The watchdog or SDK reported a stall under {case}: {stalls}"


async def capture_failure(page, evidence: dict) -> None:
    with contextlib.suppress(Exception):
        evidence["failure"] = {
            "replies": await page.evaluate("() => window.callHarness.replies()"),
            "statuses": await page.evaluate("() => window.callHarness.statuses()"),
            "iceStates": await page.evaluate("() => window.callHarness.iceStates()"),
            "paths": await page.evaluate("() => window.callHarness.paths()"),
            "inbound": await page.evaluate("() => window.callHarness.inbound()"),
            "serverPorts": await server_ports(),
            "faultCounters": await fault("show"),
        }


BANDWIDTH_GAP = (
    "At 64 kbit/s the agent's Opus+RED audio holds a ~1.2 s standing queue, and queue drops can fragment "
    "replies so the caller decodes them out of order. Open finding; see artifacts/impairment/*-bandwidth.json."
)


@pytest.mark.parametrize("case", [
    "clean", "link-drop", "link-lost", "jitter", "burst-loss",
    pytest.param("bandwidth", marks=pytest.mark.xfail(strict=False, reason=BANDWIDTH_GAP)),
])
def test_react_call_media_link_faults(case):
    lab_url = os.environ["VOICE_LAB_URL"]
    settings = Settings(lab_url, KEY, SECRET, "local-caller-code", "local-operator-code")
    evidence: dict = {"case": case, "date": datetime.now(UTC).isoformat(timespec="seconds"), "replyMs": REPLY_MS}
    responder_log = io.StringIO()

    async def call(page):
        call_id, caller_ports = await start_call(page, settings.caller_code, evidence)
        token = (
            api.AccessToken(KEY, SECRET).with_identity(f"agent-{call_id}").with_name("Deterministic responder")
            .with_ttl(timedelta(minutes=5))
            .with_grants(api.VideoGrants(room_join=True, room=f"web-{call_id}", can_publish=True, can_subscribe=True))
            .to_jwt()
        )
        with contextlib.redirect_stdout(responder_log):
            responder = asyncio.create_task(run_probe(
                # Two exchanges keep the responder in the room, as a real agent stays on the call. The
                # watchdog only arms while a remote audio track is subscribed.
                lab_url, token, "responder", f"caller-{call_id}", 90,
                # Shaped cases keep one spare exchange so the responder is still in the room at the end.
                exchanges=2 + SHAPED_EXCHANGES if case in SHAPES else 2,
                reply_frames=(SHAPED_REPLY_MS if case in SHAPES else REPLY_MS) // 10,
            ))
            try:
                await wait_for(page, "() => window.callHarness.audioElements() > 0")
                await asyncio.sleep(0.5)
                first = await page.evaluate("() => window.callHarness.sendMarker(0.9)")
                first_reply = await reply_after(page, first)
                evidence["exchange1"] = {"markerRttMs": round((first_reply["time"] - first) * 1000)}
                evidence["pathsBefore"] = await page.evaluate("() => window.callHarness.paths()")
                assert any(p["protocol"] == "udp" for p in evidence["pathsBefore"]), evidence["pathsBefore"]

                if case == "clean":
                    await wait_for(
                        page, "start => window.callHarness.replies().find(r => r.state === 'off' && r.time > start)",
                        first, timeout=10,
                    )
                    await check_recovered_call(page, lab_url, call_id, await now(page), evidence)
                elif case in SHAPES:
                    await shaped_exchanges(page, caller_ports, first_reply, case, evidence)
                    elements = await page.evaluate("() => window.callHarness.audioElements()")
                    tracks = await room_tracks(lab_url, f"web-{call_id}")
                    evidence["tracks"] = {"browserAudioElements": elements, "server": tracks}
                    assert elements == 1 and tracks == {f"caller-{call_id}": 1, f"agent-{call_id}": 1}, evidence["tracks"]
                else:
                    await asyncio.sleep(0.3)  # The fault lands about 300 ms into the 3 s reply.
                    fault_start, fault_active = await cut_media(page, caller_ports, evidence)
                    if case == "link-drop":
                        lift = await recover(page, first_reply, fault_start, fault_active, evidence)
                        await check_recovered_call(page, lab_url, call_id, lift, evidence)
                    else:
                        await expect(page.locator(".call-status")).to_have_text("Call ended", timeout=GIVE_UP_MS + 10000)
                        evidence["fault"]["callEndedAfterMs"] = round((await now(page) - fault_active) * 1000)
                        await expect(page.get_by_role("alert")).to_have_text(LOST_MESSAGE)
                        await expect(page.get_by_role("button", name="Call", exact=True)).to_be_visible()
                if case not in {"link-lost", *SHAPES}:
                    await asyncio.wait_for(responder, 20)
            except BaseException:
                await capture_failure(page, evidence)
                raise
            finally:
                responder.cancel()
                await asyncio.gather(responder, return_exceptions=True)

        for key in ("replies", "statuses", "iceStates"):
            evidence[key] = await page.evaluate(f"() => window.callHarness.{key}()")
        if case != "link-lost":
            await page.get_by_role("button", name="End call").click()
            await expect(page.locator(".call-status")).to_have_text("Call ended", timeout=15000)
            await expect(page.get_by_role("alert")).to_have_count(0)
        await asyncio.sleep(2)  # Let the page flush its last trace batch.

    async def run():
        runner = web.AppRunner(create_app(settings))
        await runner.setup()
        try:
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            url = f"http://127.0.0.1:{runner.addresses[0][1]}"
            async with async_playwright() as playwright:
                channel = os.environ["VOICE_LAB_BROWSER"]
                browser = await playwright.chromium.launch(
                    args=["--autoplay-policy=no-user-gesture-required"],
                    **({} if channel == "chromium" else {"channel": channel}),
                )
                try:
                    context = await browser.new_context(permissions=["microphone"])
                    await context.add_init_script(path=str(HARNESS))
                    page = await context.new_page()
                    await page.goto(url)
                    await call(page)
                finally:
                    await browser.close()
            evidence["trace"] = await operator_trace(url, settings.operator_code, evidence["callId"])
        except BaseException as exc:
            evidence["error"] = f"{type(exc).__name__}: {str(exc)[:800]}"
            raise
        finally:
            with contextlib.suppress(Exception):
                await fault("clear")
            evidence["responder"] = [json.loads(line) for line in responder_log.getvalue().splitlines() if line.startswith("{")]
            with contextlib.suppress(Exception):
                split_legs(evidence)
            ARTIFACTS.mkdir(parents=True, exist_ok=True)
            (ARTIFACTS / f"{evidence['date'].replace(':', '')}-{case}.json").write_text(json.dumps(evidence, indent=2))
            print(json.dumps({k: evidence.get(k) for k in ("case", "callId", "exchange1", "fault", "exchange2", "tracks")}
                              | {"shaped": {k: v for k, v in evidence.get("shaped", {}).items() if k not in {"netem", "walls", "inbound"}}}))
            await runner.cleanup()

    asyncio.run(run())
    names = [event["name"] for event in evidence["trace"]["events"]]
    if case in SHAPES:
        # Each reply must be decoded after the responder heard that exchange's marker and started
        # replying. A negative leg means the caller paired a marker with an earlier, delayed reply.
        legs = evidence["shaped"]["legs"]
        assert len(legs) == SHAPED_EXCHANGES and all(
            leg.get("callerToAgentMs", -1) > 0 and leg.get("agentToCallerMs", -1) > 0 for leg in legs
        ), f"Replies decoded out of order under {case}: {legs}"
    if case == "clean" or case in SHAPES:
        assert not {"room_reconnecting", "media_stalled", "media_lost"} & set(names), names
    elif case == "link-drop":
        assert {"media_stalled", "media_restored"} <= set(names) and "media_lost" not in names, names
    else:
        assert {"media_stalled", "media_lost"} <= set(names), names
        assert evidence["trace"]["ended"], "The lost call left the room open on the server"
