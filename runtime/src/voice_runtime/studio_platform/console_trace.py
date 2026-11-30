"""Trace allowlists and access-code comparison shared by the call console."""

import hmac
import math

from aiohttp import web

TRACE_FIELDS = {
    "durationMs", "rttMs", "jitterMs", "lossPct", "candidate", "relayProtocol", "codec",
    "echoCancellation", "noiseSuppression", "autoGainControl", "channelCount", "sampleRate", "turn",
}
BROWSER_EVENTS = {
    "tap", "token_received", "room_connected", "microphone_published", "microphone_muted",
    "microphone_unmuted", "microphone_changed", "speaker_changed", "capture_settings",
    "remote_audio_subscribed", "remote_audio_playing", "playback_blocked", "peer_connected",
    "room_reconnecting", "room_reconnected", "room_disconnected", "network_sample", "client_error",
    "media_stalled", "media_restored", "media_lost",
}
WORKER_EVENTS = {
    "worker_connecting", "worker_ready", "worker_closed", "worker_error", "asr_final",
    "turn_committed", "llm_first_token", "llm_first_phrase", "tts_first_audio", "agent_response",
}
TRACE_LABELS = {
    "host", "srflx", "prflx", "relay", "udp", "tcp", "tls", "audio/opus", "audio/pcmu",
    "audio/pcma", "audio/red", "audio/g722",
}


def matches(expected, given):
    return bool(expected) and isinstance(given, str) and hmac.compare_digest(expected.encode(), given.encode())


def number(value):
    return type(value) in {float, int} and -1_000_000_000 <= value <= 1_000_000_000 and math.isfinite(value)


def ingest(call, source, payload, allowed):
    events = payload.get("events")
    if not isinstance(events, list) or len(events) > 24:
        raise web.HTTPBadRequest(text="Expected up to 24 trace events")
    for event in events:
        name = event.get("name") if isinstance(event, dict) else None
        if not isinstance(name, str) or name not in allowed:
            continue
        details = event.get("details")
        fields = {
            key: value for key, value in details.items()
            if key in TRACE_FIELDS and (type(value) is bool or number(value) or (isinstance(value, str) and value in TRACE_LABELS))
        } if isinstance(details, dict) else {}
        elapsed = event.get("elapsedMs")
        call.add(source, name, fields, elapsed if number(elapsed) else None)
