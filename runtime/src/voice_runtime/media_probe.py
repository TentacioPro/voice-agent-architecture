"""Run a two-way LiveKit audio marker exchange without a voice worker."""

import argparse
import asyncio
import json
import math
import os
import struct
from collections.abc import AsyncIterator
from contextlib import aclosing
from datetime import UTC, datetime
from urllib.parse import urlsplit

import numpy as np
from livekit import rtc

RATE = 16_000
FRAME_SAMPLES = 160
CALLER_MARKER = 500
RESPONDER_MARKER = 900


async def tone(frequency: int, count: int) -> AsyncIterator[rtc.AudioFrame]:
    for index in range(count):
        samples = [
            int(9000 * math.sin(2 * math.pi * frequency * (index * FRAME_SAMPLES + i) / RATE))
            for i in range(FRAME_SAMPLES)
        ]
        yield rtc.AudioFrame(struct.pack("<160h", *samples), RATE, 1, FRAME_SAMPLES)


async def find_tone(stream: rtc.AudioStream, frequency: int, timeout: float = 8) -> None:
    phase = np.arange(FRAME_SAMPLES) * (2 * np.pi * frequency / RATE)
    wave = np.exp(1j * phase)
    streak = 0
    async with asyncio.timeout(timeout):
        async for event in stream:
            samples = np.frombuffer(event.frame.data, dtype=np.int16)
            if samples.size != FRAME_SAMPLES:
                raise AssertionError(f"Expected {FRAME_SAMPLES} samples, got {samples.size}")
            power = abs(np.dot(samples, wave)) / FRAME_SAMPLES
            streak = streak + 1 if power > 1000 else 0
            if streak >= 4:
                return
    raise AssertionError(f"Track ended before receiving {frequency} Hz")


async def send(source: rtc.AudioSource, frequency: int, count: int = 45) -> None:
    async for value in tone(frequency, count):
        await source.capture_frame(value)
    await source.wait_for_playout()


class ProbeFailure(Exception):
    pass


async def run_probe(
    url: str, token: str, role: str, remote_identity: str, timeout: float,
) -> None:
    room = rtc.Room()
    remote_audio = asyncio.get_running_loop().create_future()
    source = rtc.AudioSource(RATE, 1, queue_size_ms=80)
    stage = "room connection"

    def log(event: str, **details: object) -> None:
        print(json.dumps({
            "time": datetime.now(UTC).isoformat(), "role": role, "event": event, **details,
        }), flush=True)

    @room.on("track_subscribed")
    def on_track(track, publication, participant):
        if (participant.identity == remote_identity
                and track.kind == rtc.TrackKind.KIND_AUDIO
                and not remote_audio.done()):
            remote_audio.set_result(track)

    try:
        async with asyncio.timeout(timeout):
            await room.connect(url, token)
            log("connected")
            stage = "local audio publication"
            await room.local_participant.publish_track(
                rtc.LocalAudioTrack.create_audio_track("media-probe", source),
                rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE),
            )
            log("published")
            stage = "remote audio subscription"
            track = await remote_audio
            log("subscribed", track_sid=track.sid)
            async with aclosing(rtc.AudioStream(
                track, sample_rate=RATE, num_channels=1, frame_size_ms=10, capacity=200,
            )) as stream:
                async def receive(frequency: int) -> None:
                    await find_tone(stream, frequency, timeout)
                    log("received", frequency_hz=frequency)

                if role == "caller":
                    reply = asyncio.create_task(receive(RESPONDER_MARKER))
                    try:
                        stage = "caller marker playback"
                        await send(source, CALLER_MARKER, count=90)
                        log("sent", frequency_hz=CALLER_MARKER)
                        stage = "response marker reception"
                        await reply
                    finally:
                        reply.cancel()
                        await asyncio.gather(reply, return_exceptions=True)
                else:
                    stage = "caller marker reception"
                    await receive(CALLER_MARKER)
                    stage = "response marker playback"
                    await send(source, RESPONDER_MARKER, count=90)
                    log("sent", frequency_hz=RESPONDER_MARKER)
    except TimeoutError as exc:
        raise ProbeFailure(f"Timed out during {stage}") from exc
    except AssertionError as exc:
        raise ProbeFailure(f"Failed during {stage}: {exc}") from exc
    except Exception as exc:
        raise ProbeFailure(f"Failed during {stage} ({type(exc).__name__})") from exc
    finally:
        remote_audio.cancel()
        try:
            await asyncio.wait_for(room.disconnect(), timeout=5)
        finally:
            await source.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("caller", "responder"))
    parser.add_argument("--remote-identity", required=True, help="Expected remote participant identity")
    parser.add_argument("--timeout", type=float, default=60, help="Exchange deadline in seconds")
    args = parser.parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be a positive finite number")

    url = os.getenv("LIVEKIT_URL", "")
    address = urlsplit(url)
    loopback = address.scheme == "ws" and address.hostname in {"localhost", "127.0.0.1", "::1"}
    if not address.hostname or (address.scheme != "wss" and not loopback):
        parser.error("LIVEKIT_URL must use wss, or ws on loopback")
    token = os.getenv("VOICE_MEDIA_PROBE_TOKEN", "")
    if not token:
        parser.error("Set VOICE_MEDIA_PROBE_TOKEN to a short-lived room token")

    try:
        asyncio.run(run_probe(url, token, args.role, args.remote_identity, args.timeout))
    except ProbeFailure as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
