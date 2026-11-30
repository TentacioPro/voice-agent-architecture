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


async def find_tone(stream: rtc.AudioStream, frequency: int, timeout: float = 8, quiet_frames: int = 0) -> None:
    """Return once ``frequency`` is present for 40 ms.

    With ``quiet_frames``, the tone must first be absent for that many 10 ms frames, so the tail of
    an earlier marker still in flight cannot count as a new one.
    """
    phase = np.arange(FRAME_SAMPLES) * (2 * np.pi * frequency / RATE)
    wave = np.exp(1j * phase)
    streak = 0
    quiet = 0
    async with asyncio.timeout(timeout):
        async for event in stream:
            samples = np.frombuffer(event.frame.data, dtype=np.int16)
            if samples.size != FRAME_SAMPLES:
                raise AssertionError(f"Expected {FRAME_SAMPLES} samples, got {samples.size}")
            power = abs(np.dot(samples, wave)) / FRAME_SAMPLES
            if quiet < quiet_frames:
                quiet = quiet + 1 if power <= 1000 else 0
                continue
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
    exchanges: int = 1, reply_frames: int = 90,
) -> None:
    """Exchange markers ``exchanges`` times, following the remote track across replacements."""
    room = rtc.Room()
    source = rtc.AudioSource(RATE, 1, queue_size_ms=80)
    remote: dict[str, rtc.Track | None] = {"track": None}
    track_ready = asyncio.Event()
    track_changed = asyncio.Event()
    stage = "room connection"

    def log(event: str, **details: object) -> None:
        print(json.dumps({
            "time": datetime.now(UTC).isoformat(), "role": role, "event": event, **details,
        }), flush=True)

    def remote_audio(track, participant) -> bool:
        return participant.identity == remote_identity and track.kind == rtc.TrackKind.KIND_AUDIO

    @room.on("track_subscribed")
    def on_track(track, publication, participant):
        if not remote_audio(track, participant):
            return
        replaced = remote["track"] is not None
        remote["track"] = track
        track_ready.set()
        track_changed.set()
        log("subscribed", track_sid=track.sid, replaced=replaced)

    @room.on("track_unsubscribed")
    def on_untrack(track, publication, participant):
        if remote_audio(track, participant) and remote["track"] is track:
            # The pinned SDK can keep the old reader open; release it and wait for the replacement.
            remote["track"] = None
            track_ready.clear()
            track_changed.set()
            log("unsubscribed", track_sid=track.sid)

    async def receive(frequency: int, exchange: int) -> None:
        while True:
            await track_ready.wait()
            track = remote["track"]
            track_changed.clear()
            async with aclosing(rtc.AudioStream(
                track, sample_rate=RATE, num_channels=1, frame_size_ms=10, capacity=200,
            )) as stream:
                # After the first exchange, require 200 ms of quiet so a marker tail is not a new marker.
                found = asyncio.create_task(find_tone(stream, frequency, timeout, quiet_frames=20 if exchange > 1 else 0))
                changed = asyncio.create_task(track_changed.wait())
                try:
                    done, _ = await asyncio.wait({found, changed}, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in (found, changed):
                        task.cancel()
                    await asyncio.gather(found, changed, return_exceptions=True)
                if found in done and not found.cancelled():
                    found.result()
                    log("received", frequency_hz=frequency, exchange=exchange)
                    return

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
            await track_ready.wait()
            for exchange in range(1, exchanges + 1):
                if role == "caller":
                    reply = asyncio.create_task(receive(RESPONDER_MARKER, exchange))
                    try:
                        stage = f"caller marker playback {exchange}"
                        await send(source, CALLER_MARKER, count=90)
                        log("sent", frequency_hz=CALLER_MARKER, exchange=exchange)
                        stage = f"response marker reception {exchange}"
                        await reply
                    finally:
                        reply.cancel()
                        await asyncio.gather(reply, return_exceptions=True)
                else:
                    stage = f"caller marker reception {exchange}"
                    await receive(CALLER_MARKER, exchange)
                    stage = f"response marker playback {exchange}"
                    log("reply_started", frequency_hz=RESPONDER_MARKER, exchange=exchange)
                    await send(source, RESPONDER_MARKER, count=reply_frames)
                    log("sent", frequency_hz=RESPONDER_MARKER, exchange=exchange)
    except TimeoutError as exc:
        raise ProbeFailure(f"Timed out during {stage}") from exc
    except AssertionError as exc:
        raise ProbeFailure(f"Failed during {stage}: {exc}") from exc
    except Exception as exc:
        raise ProbeFailure(f"Failed during {stage} ({type(exc).__name__})") from exc
    finally:
        try:
            await asyncio.wait_for(room.disconnect(), timeout=5)
        finally:
            await source.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("caller", "responder"))
    parser.add_argument("--remote-identity", required=True, help="Expected remote participant identity")
    parser.add_argument("--timeout", type=float, default=60, help="Exchange deadline in seconds")
    parser.add_argument("--exchanges", type=int, default=1, help="Marker exchanges to complete")
    parser.add_argument("--reply-ms", type=int, default=900, help="Responder marker length in milliseconds")
    args = parser.parse_args()
    if args.exchanges < 1 or not 100 <= args.reply_ms <= 10_000:
        parser.error("--exchanges must be at least 1 and --reply-ms between 100 and 10000")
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
        asyncio.run(run_probe(
            url, token, args.role, args.remote_identity, args.timeout,
            exchanges=args.exchanges, reply_frames=args.reply_ms // 10,
        ))
    except ProbeFailure as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
