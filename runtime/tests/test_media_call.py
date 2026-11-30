import asyncio
import os
import time
import uuid
import wave
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from livekit import api, rtc
from livekit.agents import Agent, AgentSession, StopResponse, stt
from livekit.plugins import silero

from voice_runtime.media.probe import FRAME_SAMPLES, RATE, find_tone, run_probe, send, tone

URL = os.getenv("VOICE_LAB_URL")
pytestmark = [pytest.mark.media, pytest.mark.skipif(not URL, reason="VOICE_LAB_URL is unset")]


def token(room: str, identity: str) -> str:
    return (
        api.AccessToken("layer12lab", "layer12-local-test-credentials-only")
        .with_identity(identity)
        .with_ttl(timedelta(minutes=5))
        .with_grants(api.VideoGrants(room_join=True, room=room))
        .to_jwt()
    )


@asynccontextmanager
async def participant(room_name: str, identity: str):
    if not URL or urlsplit(URL).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("This fixture requires a local LiveKit signaling URL")
    room = rtc.Room()
    tracks = asyncio.Queue()

    @room.on("track_subscribed")
    def on_track(track, publication, remote):
        if track.kind == rtc.TrackKind.KIND_AUDIO:
            tracks.put_nowait(track)

    try:
        await asyncio.wait_for(room.connect(URL, token(room_name, identity)), 12)
        yield room, tracks
    finally:
        await asyncio.wait_for(room.disconnect(), 5)


async def publish_track(room: rtc.Room, name: str) -> tuple[rtc.AudioSource, str]:
    source = rtc.AudioSource(RATE, 1, queue_size_ms=80)
    try:
        publication = await room.local_participant.publish_track(
            rtc.LocalAudioTrack.create_audio_track(name, source),
            rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
        )
    except BaseException:
        await source.aclose()
        raise
    return source, publication.sid


async def publish(room: rtc.Room, name: str) -> rtc.AudioSource:
    source, _ = await publish_track(room, name)
    return source


async def subscribe(tracks: asyncio.Queue) -> rtc.AudioStream:
    track = await asyncio.wait_for(tracks.get(), 8)
    return rtc.AudioStream(track, sample_rate=RATE, num_channels=1, frame_size_ms=10)


async def assert_media_round_trip(
    left: rtc.Room,
    left_tracks: asyncio.Queue,
    right: rtc.Room,
    right_tracks: asyncio.Queue,
    *,
    left_frequency: int = 500,
    right_frequency: int = 900,
) -> None:
    left_source = await publish(left, "inbound-probe")
    try:
        right_source = await publish(right, "outbound-probe")
        try:
            left_audio, right_audio = await asyncio.gather(
                subscribe(left_tracks), subscribe(right_tracks)
            )
            try:
                async with asyncio.TaskGroup() as group:
                    group.create_task(send(left_source, left_frequency))
                    group.create_task(send(right_source, right_frequency))
                    group.create_task(find_tone(right_audio, left_frequency))
                    group.create_task(find_tone(left_audio, right_frequency))
            finally:
                await asyncio.gather(left_audio.aclose(), right_audio.aclose())
        finally:
            await right_source.aclose()
    finally:
        await left_source.aclose()


@pytest.mark.layer1
def test_layer_one_standalone_media_probe():
    async def run():
        assert URL and urlsplit(URL).hostname in {"127.0.0.1", "localhost", "::1"}
        name = f"layer1-probe-{uuid.uuid4().hex}"
        async with asyncio.TaskGroup() as group:
            group.create_task(run_probe(URL, token(name, "responder"), "responder", "caller", 12))
            group.create_task(run_probe(URL, token(name, "caller"), "caller", "responder", 12))

    asyncio.run(run())


@pytest.mark.layer1
def test_layer_one_bidirectional_webrtc_audio():
    async def run():
        name = f"layer1-{uuid.uuid4().hex}"
        async with participant(name, "caller") as (caller, caller_tracks):
            async with participant(name, "probe") as (probe, probe_tracks):
                await assert_media_round_trip(caller, caller_tracks, probe, probe_tracks)

    asyncio.run(run())


@pytest.mark.layer1
def test_layer_one_negative_one_way_audio_is_detected():
    async def run():
        name = f"one-way-{uuid.uuid4().hex}"
        async with participant(name, "caller") as (_, caller_tracks):
            async with participant(name, "probe") as (probe, probe_tracks):
                source = await publish(probe, "one-way-out")
                try:
                    received = await subscribe(caller_tracks)
                    try:
                        async with asyncio.TaskGroup() as group:
                            group.create_task(send(source, 900, count=80))
                            await find_tone(received, 900)
                            # The caller intentionally publishes no reply track.
                            with pytest.raises(TimeoutError):
                                await asyncio.wait_for(probe_tracks.get(), 0.5)
                    finally:
                        await received.aclose()
                finally:
                    await source.aclose()

    asyncio.run(run())


@pytest.mark.layer1
def test_layer_one_audio_resumes_on_track_replacement():
    async def run():
        name = f"replace-{uuid.uuid4().hex}"
        async with participant(name, "caller") as (caller, _):
            async with participant(name, "probe") as (probe, incoming):
                removed = asyncio.Queue()

                @probe.on("track_unsubscribed")
                def on_unsubscribed(track, publication, remote):
                    removed.put_nowait(publication.sid)

                first_source, first_sid = await publish_track(caller, "before-replace")
                try:
                    first_stream = await subscribe(incoming)
                    try:
                        async with asyncio.TaskGroup() as group:
                            group.create_task(send(first_source, 500))
                            group.create_task(find_tone(first_stream, 500))
                        await caller.local_participant.unpublish_track(first_sid)
                        assert await asyncio.wait_for(removed.get(), 5) == first_sid
                    finally:
                        # Unsubscribe is the lifecycle signal. Close the associated reader explicitly.
                        await asyncio.wait_for(first_stream.aclose(), 3)
                finally:
                    await first_source.aclose()

                second_source, second_sid = await publish_track(caller, "after-replace")
                try:
                    assert second_sid != first_sid
                    second_stream = await subscribe(incoming)
                    try:
                        async with asyncio.TaskGroup() as group:
                            group.create_task(send(second_source, 900))
                            group.create_task(find_tone(second_stream, 900))
                    finally:
                        await second_stream.aclose()
                finally:
                    await second_source.aclose()

    asyncio.run(run())


@pytest.mark.layer1
def test_layer_one_four_isolated_calls_carry_distinct_audio():
    async def run_call(index):
        name = f"concurrent-{uuid.uuid4().hex}"
        caller_frequency = 500 + 100 * index
        reply_frequency = 1400 + 100 * index
        async with participant(name, "caller") as (caller, caller_tracks):
            async with participant(name, "probe") as (probe, probe_tracks):
                await assert_media_round_trip(
                    caller, caller_tracks, probe, probe_tracks,
                    left_frequency=caller_frequency, right_frequency=reply_frequency,
                )
                assert {p.identity for p in probe.remote_participants.values()} == {"caller"}
                assert {p.identity for p in caller.remote_participants.values()} == {"probe"}

    async def run():
        async with asyncio.TaskGroup() as group:
            for index in range(4):
                group.create_task(run_call(index))

    asyncio.run(run())


@pytest.mark.layer1
@pytest.mark.skipif(not os.getenv("VOICE_LAB_BROWSER"), reason="VOICE_LAB_BROWSER is unset")
def test_layer_one_chromium_browser_sends_and_receives_audio():
    from playwright.async_api import async_playwright

    async def run():
        name = f"browser-{uuid.uuid4().hex}"
        browser_bundle = (
            Path(__file__).resolve().parents[1] / "node_modules/livekit-client/dist/livekit-client.umd.js"
        )
        async with participant(name, "probe") as (probe, incoming):
            async with async_playwright() as playwright:
                channel = os.environ["VOICE_LAB_BROWSER"]
                browser = await playwright.chromium.launch(
                    args=["--autoplay-policy=no-user-gesture-required"],
                    **({} if channel == "chromium" else {"channel": channel})
                )
                try:
                    page = await browser.new_page()
                    await page.add_script_tag(path=str(browser_bundle))
                    await page.evaluate("""async ({url, token}) => {
                        const lk = window.LivekitClient;
                        const ctx = new AudioContext();
                        await ctx.resume();
                        const room = new lk.Room();
                        const remoteAudio = new Promise(resolve => {
                            room.on(lk.RoomEvent.TrackSubscribed, track => {
                                if (track.kind === 'audio') {
                                    const audio = track.attach();
                                    document.body.append(audio);
                                    resolve(track);
                                }
                            });
                        });
                        await room.connect(url, token);
                        await room.startAudio();
                        const destination = ctx.createMediaStreamDestination();
                        await room.localParticipant.publishTrack(destination.stream.getAudioTracks()[0]);
                        Object.assign(window, {ctx, room, destination, remoteAudio});
                    }""", {"url": URL, "token": token(name, "chromium")})
                    pcm = await publish(probe, "probe-out")
                    try:
                        incoming_audio = await subscribe(incoming)
                        try:
                            await asyncio.wait_for(page.evaluate("""async () => {
                                const remote = await window.remoteAudio;
                                const track = remote.mediaStreamTrack;
                                const recorder = new MediaRecorder(new MediaStream([track]), {
                                    mimeType: 'audio/webm;codecs=opus'
                                });
                                const chunks = [];
                                recorder.ondataavailable = event => chunks.push(event.data);
                                window.recording = new Promise(resolve => {
                                    recorder.onstop = () => resolve(new Blob(chunks, {type: recorder.mimeType}));
                                });
                                window.recorder = recorder;
                                recorder.start();
                                const oscillator = window.ctx.createOscillator();
                                oscillator.frequency.value = 500;
                                const gain = window.ctx.createGain();
                                gain.gain.value = 0.25;
                                oscillator.connect(gain).connect(window.destination);
                                oscillator.start();
                                oscillator.stop(window.ctx.currentTime + 0.6);
                            }"""), 8)
                            async with asyncio.TaskGroup() as group:
                                group.create_task(send(pcm, 900, count=120))
                                group.create_task(find_tone(incoming_audio, 500))
                            peak = await asyncio.wait_for(page.evaluate("""async () => {
                                window.recorder.stop();
                                const recording = await window.recording;
                                if (!recording.size) throw Error('No Opus data recorded from browser track');
                                const decoded = await window.ctx.decodeAudioData(await recording.arrayBuffer());
                                const samples = decoded.getChannelData(0);
                                const count = Math.round(decoded.sampleRate / 100);
                                let peak = 0;
                                for (let start = 0; start + count <= samples.length; start += count) {
                                    let real = 0;
                                    let imaginary = 0;
                                    for (let j = 0; j < count; j++) {
                                        const phase = 2 * Math.PI * 900 * j / decoded.sampleRate;
                                        real += samples[start + j] * Math.cos(phase);
                                        imaginary += samples[start + j] * Math.sin(phase);
                                    }
                                    peak = Math.max(peak, Math.hypot(real, imaginary) / count);
                                }
                                return peak;
                            }"""), 8)
                            assert peak > 0.025, f"Browser recording missed the 900 Hz marker: {peak:.4f}"
                        finally:
                            await incoming_audio.aclose()
                    finally:
                        await pcm.aclose()
                finally:
                    await browser.close()

    asyncio.run(run())


@pytest.mark.layer1
@pytest.mark.skipif(not os.getenv("VOICE_LAB_SIP_ADDRESS"), reason="VOICE_LAB_SIP_ADDRESS is unset")
def test_layer_one_local_sip_rtp_loopback():
    async def run():
        suffix = uuid.uuid4().hex
        outgoing_room = f"outgoing-{suffix}"
        incoming_room = f"incoming-{suffix}"
        destination = "+12025550123"
        async with api.LiveKitAPI(
            URL.replace("ws", "http", 1), "layer12lab", "layer12-local-test-credentials-only"
        ) as client:
            inbound = await client.sip.create_inbound_trunk(
                api.CreateSIPInboundTrunkRequest(trunk=api.SIPInboundTrunkInfo(
                    name=f"in-{suffix}", numbers=[destination],
                ))
            )
            try:
                rule = await client.sip.create_dispatch_rule(
                    api.CreateSIPDispatchRuleRequest(dispatch_rule=api.SIPDispatchRuleInfo(
                        name=f"dispatch-{suffix}", trunk_ids=[inbound.sip_trunk_id],
                        rule=api.SIPDispatchRule(dispatch_rule_direct=api.SIPDispatchRuleDirect(
                            room_name=incoming_room,
                        )),
                    ))
                )
                try:
                    async with participant(outgoing_room, "caller") as (caller, caller_tracks):
                        async with participant(incoming_room, "receiver") as (receiver, receiver_tracks):
                            digits = asyncio.Queue()
                            ended = asyncio.Event()

                            @receiver.on("sip_dtmf_received")
                            def received_digit(event):
                                digits.put_nowait(event.digit)

                            @receiver.on("participant_disconnected")
                            def disconnected(remote):
                                if remote.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP:
                                    ended.set()

                            # The inbound leg may wait for a subscribed room track before answering.
                            async with asyncio.TaskGroup() as group:
                                group.create_task(assert_media_round_trip(
                                    caller, caller_tracks, receiver, receiver_tracks,
                                ))
                                group.create_task(client.sip.create_sip_participant(
                                    api.CreateSIPParticipantRequest(
                                        trunk=api.SIPOutboundConfig(
                                            hostname=os.environ["VOICE_LAB_SIP_ADDRESS"],
                                        ),
                                        sip_call_to=destination,
                                        sip_number="+12025550124",
                                        room_name=outgoing_room,
                                        participant_identity="sip-outgoing",
                                        wait_until_answered=True,
                                        ringing_timeout=timedelta(seconds=10),
                                    ),
                                ))
                            await caller.local_participant.publish_dtmf(code=5, digit="5")
                            assert await asyncio.wait_for(digits.get(), 3) == "5"
                            with pytest.raises(TimeoutError):
                                await asyncio.wait_for(digits.get(), 0.3)
                            await client.room.remove_participant(api.RoomParticipantIdentity(
                                room=outgoing_room, identity="sip-outgoing",
                            ))
                            await asyncio.wait_for(ended.wait(), 5)
                finally:
                    await client.sip.delete_dispatch_rule(api.DeleteSIPDispatchRuleRequest(
                        sip_dispatch_rule_id=rule.sip_dispatch_rule_id,
                    ))
            finally:
                await client.sip.delete_trunk(api.DeleteSIPTrunkRequest(
                    sip_trunk_id=inbound.sip_trunk_id,
                ))

    asyncio.run(run())


@pytest.mark.layer2
def test_layer_two_controlled_playback_interrupt_and_recovery():
    async def run():
        name = f"layer2-{uuid.uuid4().hex}"
        async with participant(name, "caller") as (_, caller_tracks):
            async with participant(name, "agent") as (agent_room, _):
                session = AgentSession()
                await session.start(
                    room=agent_room, agent=Agent(instructions="Media regression fixture."),
                    record=False,
                )
                try:
                    first = session.say("First response", audio=tone(500, 500))
                    received = await subscribe(caller_tracks)
                    try:
                        await find_tone(received, 500)
                        start = asyncio.get_running_loop().time()
                        await asyncio.wait_for(session.interrupt(), 2)
                        assert first.interrupted
                        second = session.say("Replacement response", audio=tone(900, 45))
                        await find_tone(received, 900)
                        elapsed = asyncio.get_running_loop().time() - start
                        assert elapsed < 2, f"Replacement audio took {elapsed:.3f}s in the lab"
                        await asyncio.wait_for(second.wait_for_playout(), 3)
                        assert not second.interrupted
                        print(f"receiver heard replacement {elapsed * 1000:.0f} ms after interrupt request")
                    finally:
                        await received.aclose()
                finally:
                    await session.aclose()

    asyncio.run(run())


@pytest.mark.layer2
def test_layer_two_voiced_caller_interrupts_and_receives_next_turn():
    class FixtureSTT(stt.STT):
        def __init__(self):
            super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))

        async def _recognize_impl(self, buffer, *, language, conn_options):
            return stt.SpeechEvent(
                type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                alternatives=[stt.SpeechData(language="en", text="No, Wednesday works better.")],
            )

    class FixtureAgent(Agent):
        async def on_user_turn_completed(self, turn_ctx, new_message):
            assert new_message.text_content == "No, Wednesday works better."
            self.session.say("Wednesday", audio=tone(900, 45))
            raise StopResponse()

    async def run():
        name = f"barge-in-{uuid.uuid4().hex}"
        vad = silero.VAD.load()
        async with participant(name, "caller") as (caller, caller_tracks):
            async with participant(name, "agent") as (agent_room, agent_tracks):
                mic = await publish(caller, "caller-mic")
                try:
                    await asyncio.wait_for(agent_tracks.get(), 8)
                    session = AgentSession(
                        vad=vad, stt=stt.StreamAdapter(stt=FixtureSTT(), vad=vad),
                        turn_handling={"turn_detection": "vad"},
                        aec_warmup_duration=None,
                    )
                    await session.start(
                        room=agent_room, agent=FixtureAgent(instructions="Voice turn fixture."),
                        record=False,
                    )
                    try:
                        first = session.say("Tuesday", audio=tone(500, 600))
                        received = await subscribe(caller_tracks)
                        try:
                            await find_tone(received, 500)
                            fixture = Path(__file__).with_name("fixtures") / "caller-correction.wav"

                            async def say_correction():
                                with wave.open(str(fixture), "rb") as source:
                                    assert (source.getframerate(), source.getnchannels(), source.getsampwidth()) == (
                                        RATE, 1, 2,
                                    )
                                    while raw := source.readframes(FRAME_SAMPLES):
                                        raw = raw.ljust(FRAME_SAMPLES * 2, b"\x00")
                                        await mic.capture_frame(rtc.AudioFrame(raw, RATE, 1, FRAME_SAMPLES))
                                for _ in range(80):
                                    await mic.capture_frame(rtc.AudioFrame(
                                        bytes(FRAME_SAMPLES * 2), RATE, 1, FRAME_SAMPLES,
                                    ))
                                await mic.wait_for_playout()

                            async with asyncio.TaskGroup() as group:
                                group.create_task(say_correction())
                                group.create_task(find_tone(received, 900))
                            assert first.interrupted
                        finally:
                            await received.aclose()
                    finally:
                        await session.aclose()
                finally:
                    await mic.aclose()

    asyncio.run(run())


@pytest.mark.layer2
def test_layer_two_flow_agent_plays_through_the_gate_and_takes_a_spoken_turn():
    """The merged worker's path: FlowAgent and the turn runner inside a real AgentSession. The opening consent
    template plays at the caller; a spoken yes supersedes it, Layer 3 grants consent, and the next reply plays."""
    from voice_runtime.voice.agents.flow_agent import FlowAgent, SessionSink
    from voice_runtime.voice.definition import AgentDefinition, RuntimeRelease, pin_call
    from voice_runtime.voice.turn.emergency import EmergencyAudio
    from voice_runtime.voice.turn.guards import FilingGuard, GroundingGuard
    from voice_runtime.voice.turn.playback import PlaybackGate
    from voice_runtime.voice.turn.providers import LLMReading
    from voice_runtime.voice.turn.runner import TurnRunner
    from voice_runtime.workflow.civic.draft_store import SQLiteDraftStore
    from voice_runtime.workflow.civic.session import GrievanceSession, goal

    class YesSTT(stt.STT):
        def __init__(self, text):
            super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
            self.text = text

        async def _recognize_impl(self, buffer, *, language, conn_options):
            return stt.SpeechEvent(type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                                   alternatives=[stt.SpeechData(language="ta", text=self.text)])

    class ToneSynth:
        def __init__(self, opening):
            self.opening = opening

        async def stream(self, text, language):
            long = text == self.opening
            async for frame in tone(500 if long else 900, 300 if long else 45):
                yield frame

    class Quiet:
        async def read(self, text, snapshot, turn_id):
            return LLMReading(snapshot.revision, turn_id)

        async def stream(self, contract):
            yield "Enna problem-nu sollunga."

    t0 = time.perf_counter()
    marks: dict[str, float] = {}

    def mark(event: str) -> None:
        marks.setdefault(event, round((time.perf_counter() - t0) * 1000, 1))

    async def timed_tone(stream, frequency, direction, **kw):
        await find_tone(stream, frequency, **kw)
        mark(f"{direction}_tone_{frequency}_detected")

    async def run():
        name = f"flow-{uuid.uuid4().hex}"
        vad = silero.VAD.load()
        async with participant(name, "caller") as (caller, caller_tracks):
            async with participant(name, "agent") as (agent_room, agent_tracks):
                mic = await publish(caller, "caller-mic")
                try:
                    await asyncio.wait_for(agent_tracks.get(), 8)
                    mark("agent_subscribed_caller_mic")
                    state = GrievanceSession(name, store=SQLiteDraftStore(":memory:"), agent_version="lab")
                    yes = state.locale_cfg["consent_words"]["yes"][0]
                    session = AgentSession(vad=vad, stt=stt.StreamAdapter(stt=YesSTT(yes), vad=vad),
                                           turn_handling={"turn_detection": "vad"}, aec_warmup_duration=None)
                    sink = SessionSink(session)
                    gate = PlaybackGate(sink)
                    sink.gate = gate
                    pin = pin_call(name, RuntimeRelease("rel-lab"), lambda: AgentDefinition("civic-ta", "lab"))
                    quiet = Quiet()
                    runner = TurnRunner(session=state, pin=pin, gate=gate, reader=quiet, worder=quiet,
                                        synth=ToneSynth(state.fallback_prompt(goal("consent"))),
                                        emergency_audio=EmergencyAudio({}), filing_guard=FilingGuard.from_data(),
                                        grounding_guard=GroundingGuard.from_research())
                    session.on("user_input_transcribed", lambda ev: mark("agent_stt_final") if ev.is_final else None)
                    # The agent publishes its audio track when its session starts, so start it before subscribing.
                    await session.start(room=agent_room, agent=FlowAgent(runner), record=False)
                    mark("agent_session_started")
                    mark("caller_subscribe_start")
                    received = await subscribe(caller_tracks)
                    mark("caller_subscribed_agent_track")
                    try:
                        await timed_tone(received, 500, "agent_to_caller")
                        fixture = Path(__file__).with_name("fixtures") / "caller-correction.wav"

                        async def say_yes():
                            mark("caller_speech_start")
                            with wave.open(str(fixture), "rb") as source:
                                while raw := source.readframes(FRAME_SAMPLES):
                                    raw = raw.ljust(FRAME_SAMPLES * 2, b"\x00")
                                    await mic.capture_frame(rtc.AudioFrame(raw, RATE, 1, FRAME_SAMPLES))
                            for _ in range(80):
                                await mic.capture_frame(rtc.AudioFrame(bytes(FRAME_SAMPLES * 2), RATE, 1, FRAME_SAMPLES))
                            mark("caller_speech_end")

                        async with asyncio.TaskGroup() as group:
                            group.create_task(say_yes())
                            group.create_task(timed_tone(received, 900, "agent_to_caller", timeout=10))
                        assert state.snapshot().consent == "granted"
                        names = [e.name for e in runner.trace.events]
                        assert "superseded" in names or "first_audio_out" in names
                        print(f"flow agent events: {names[-8:]}")
                    finally:
                        await received.aclose()
                        await runner.aclose()
                        await session.aclose()
                finally:
                    await mic.aclose()

    try:
        asyncio.run(run())
    finally:
        print("flow-lab-timeline-ms", sorted(marks.items(), key=lambda kv: kv[1]))
