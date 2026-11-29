"""Serve the browser caller, room credentials and the bounded staging trace store."""

import argparse
import hmac
import math
import os
import secrets
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from aiohttp import ClientTimeout, web
from livekit import api

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
CALL_TTL = 3600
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


@dataclass(frozen=True)
class Settings:
    url: str
    key: str
    secret: str
    caller_code: str
    operator_code: str
    mode: str = "manual"
    agent: str = "voice-cascade"
    worker_trace_secret: str = ""
    public_origin: str = ""

    @classmethod
    def from_environment(cls, host):
        required = ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET", "VOICE_WEB_CALLER_CODE", "VOICE_WEB_OPERATOR_CODE")
        missing = [name for name in required if not os.getenv(name)]
        if missing:
            raise ValueError("Missing " + ", ".join(missing))
        settings = cls(
            *(os.environ[name] for name in required),
            mode=os.getenv("VOICE_WEB_AGENT_MODE", "manual"),
            agent=os.getenv("VOICE_WORKER_NAME", "voice-cascade"),
            worker_trace_secret=os.getenv("VOICE_WEB_TRACE_SECRET", ""),
            public_origin=os.getenv("VOICE_WEB_PUBLIC_ORIGIN", "").rstrip("/"),
        )
        if settings.mode not in {"manual", "hosted"}:
            raise ValueError("VOICE_WEB_AGENT_MODE must be manual or hosted")
        if matches(settings.caller_code, settings.operator_code):
            raise ValueError("Use distinct caller and operator access codes")
        url = urlsplit(settings.url)
        loopback = {"localhost", "127.0.0.1", "::1"}
        if not url.hostname or (url.scheme != "wss" and not (url.scheme == "ws" and url.hostname in loopback)):
            raise ValueError("Use a wss LiveKit URL or the loopback lab endpoint")
        if host not in loopback and (not settings.public_origin.startswith("https://") or min(len(settings.caller_code), len(settings.operator_code)) < 16):
            raise ValueError("Remote binding requires an HTTPS public origin and access codes of at least 16 characters")
        return settings


@dataclass
class Call:
    mode: str
    id: str = field(default_factory=lambda: uuid4().hex)
    caller_access: str = field(default_factory=secrets.token_urlsafe)
    operator_access: str = field(default_factory=secrets.token_urlsafe)
    created: float = field(default_factory=time.monotonic)
    events: deque = field(default_factory=lambda: deque(maxlen=180))
    ended: bool = False
    ending: bool = False

    @property
    def room(self):
        return f"web-{self.id}"

    def add(self, source, name, details=None, elapsed_ms=None):
        self.events.append({
            "at": datetime.now(UTC).isoformat(timespec="milliseconds"), "source": source,
            "name": name, "elapsedMs": elapsed_ms, "details": details or {},
        })


@dataclass
class State:
    settings: Settings
    calls: dict = field(default_factory=dict)
    attempts: dict = field(default_factory=dict)

    def prune(self):
        now = time.monotonic()
        for call_id in [call.id for call in self.calls.values() if now - call.created > CALL_TTL]:
            del self.calls[call_id]
        for key in [key for key, (created, _) in self.attempts.items() if now - created >= 60]:
            del self.attempts[key]


STATE = web.AppKey("state", State)


def matches(expected, given):
    return bool(expected) and isinstance(given, str) and hmac.compare_digest(expected.encode(), given.encode())


def auth_code(request, supplied, expected):
    state = request.app[STATE]
    state.prune()
    if matches(expected, supplied):
        return
    address = request.remote or "unknown"
    if address not in state.attempts and len(state.attempts) >= 1024:
        raise web.HTTPTooManyRequests(text="Try again in a minute")
    created, count = state.attempts.get(address, (time.monotonic(), 0))
    state.attempts[address] = (created, count + 1)
    if count >= 12:
        raise web.HTTPTooManyRequests(text="Try again in a minute")
    raise web.HTTPUnauthorized(text="Check the access code")


async def body(request):
    try:
        payload = await request.json()
    except (UnicodeDecodeError, ValueError):
        raise web.HTTPBadRequest(text="Expected a JSON object") from None
    if not isinstance(payload, dict):
        raise web.HTTPBadRequest(text="Expected a JSON object")
    return payload


def access_key(request):
    return request.headers.get("Authorization", "").removeprefix("Bearer ")


def get_call(request):
    state = request.app[STATE]
    state.prune()
    call = state.calls.get(request.match_info["call_id"])
    if call is None:
        raise web.HTTPNotFound(text="Call trace expired or not found")
    return call


def authorized_call(request):
    call = get_call(request)
    for role, expected in (("caller", call.caller_access), ("operator", call.operator_access)):
        if matches(expected, access_key(request)):
            return call, role
    raise web.HTTPUnauthorized(text="This call requires its access key")


def connection(settings, call, role):
    token = (
        api.AccessToken(settings.key, settings.secret)
        .with_identity(f"{role}-{call.id}")
        .with_name("Caller" if role == "caller" else "Test agent")
        .with_ttl(timedelta(minutes=5))
        .with_grants(api.VideoGrants(
            room_join=True, room=call.room, can_publish=True, can_subscribe=True,
            can_publish_data=False, can_publish_sources=["microphone"],
        ))
    )
    if role == "caller" and call.mode == "hosted":
        token.with_room_config(api.RoomConfiguration(agents=[api.RoomAgentDispatch(agent_name=settings.agent)]))
    return {"url": settings.url, "token": token.to_jwt()}


def snapshot(call):
    return {"callId": call.id, "mode": call.mode, "ended": call.ended, "events": list(call.events)}


async def start_call(request):
    payload = await body(request)
    state = request.app[STATE]
    settings = state.settings
    auth_code(request, payload.get("code"), settings.caller_code)
    if len(state.calls) >= 128:
        completed = next((call.id for call in state.calls.values() if call.ended), None)
        if not completed:
            raise web.HTTPServiceUnavailable(text="Call capacity is full")
        del state.calls[completed]
    call = Call(settings.mode)
    state.calls[call.id] = call
    call.add("server", "call_created")
    return web.json_response({**snapshot(call), **connection(settings, call, "caller"), "access": call.caller_access})


async def operator_access(request):
    settings = request.app[STATE].settings
    payload = await body(request)
    auth_code(request, payload.get("code"), settings.operator_code)
    call = get_call(request)
    result = {**snapshot(call), "access": call.operator_access}
    if payload.get("join") is True:
        if call.mode != "manual" or call.ended or call.ending:
            raise web.HTTPConflict(text="Audio join requires an active manual test call")
        call.add("server", "operator_audio_authorized")
        result.update(connection(settings, call, "operator"))
    return web.json_response(result)


async def read_trace(request):
    call, _ = authorized_call(request)
    return web.json_response(snapshot(call))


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


async def browser_trace(request):
    call, role = authorized_call(request)
    ingest(call, role, await body(request), BROWSER_EVENTS)
    return web.Response(status=204)


async def worker_trace(request):
    if not matches(request.app[STATE].settings.worker_trace_secret, access_key(request)):
        raise web.HTTPUnauthorized()
    ingest(get_call(request), "worker", await body(request), WORKER_EVENTS)
    return web.Response(status=204)


async def end_call(request):
    call, role = authorized_call(request)
    if call.ended:
        return web.json_response(snapshot(call))
    if call.ending:
        raise web.HTTPConflict(text="Hang-up is already in progress")
    settings = request.app[STATE].settings
    call.ending = True
    try:
        async with api.LiveKitAPI(settings.url, settings.key, settings.secret, timeout=ClientTimeout(total=4)) as client:
            await client.room.delete_room(api.DeleteRoomRequest(room=call.room))
    except api.TwirpError as error:
        if error.code != "not_found":
            raise web.HTTPBadGateway(text="Could not close the room. Retry End call.") from None
    except (TimeoutError, OSError):
        raise web.HTTPBadGateway(text="Could not close the room. Retry End call.") from None
    finally:
        call.ending = False
    call.ended = True
    call.add(role, "call_ended")
    return web.json_response(snapshot(call))


async def config(request):
    return web.json_response({"mode": request.app[STATE].settings.mode})


def create_app(settings, distribution=WEB_DIST):
    @web.middleware
    async def same_origin(request, handler):
        origin = request.headers.get("Origin")
        if origin and origin != (settings.public_origin or f"{request.scheme}://{request.host}"):
            raise web.HTTPForbidden(text="Use the call console's own origin")
        return await handler(request)

    app = web.Application(client_max_size=8192, middlewares=[same_origin])
    app[STATE] = State(settings)

    async def index(_):
        return web.FileResponse(distribution / "index.html", headers={"Cache-Control": "no-cache"})

    async def headers(request, response):
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=()"
        if request.path.startswith(("/api/", "/internal/")):
            response.headers["Cache-Control"] = "no-store"
        elif request.path.startswith("/assets/") and response.status in {200, 304}:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"

    app.on_response_prepare.append(headers)
    app.add_routes([
        web.get("/", index), web.get("/api/config", config), web.post("/api/calls", start_call),
        web.post("/api/calls/{call_id}/operator", operator_access), web.get("/api/calls/{call_id}", read_trace),
        web.post("/api/calls/{call_id}/events", browser_trace), web.delete("/api/calls/{call_id}", end_call),
        web.post("/internal/calls/{call_id}/events", worker_trace),
    ])
    if (distribution / "assets").is_dir():
        app.router.add_static("/assets/", distribution / "assets")
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    try:
        settings = Settings.from_environment(args.host)
    except ValueError as error:
        parser.error(str(error))
    if not (WEB_DIST / "index.html").is_file():
        parser.error("Build the console with npm run build in runtime/web")
    web.run_app(create_app(settings), host=args.host, port=args.port, access_log=None)


if __name__ == "__main__":
    main()
