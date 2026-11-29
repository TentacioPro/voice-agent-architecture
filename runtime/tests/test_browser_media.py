import asyncio
import json
import math
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from livekit import api
from playwright.async_api import Browser, async_playwright

from voice_runtime.media_probe import run_probe


FIXTURE = Path(__file__).with_name("fixtures") / "browser_media_probe.js"
SDK_BUNDLE = FIXTURE.parents[2] / "node_modules/livekit-client/dist/livekit-client.umd.js"
ROUTES = ("direct", "relay-tls")


async def browser_exchange(browser: Browser, url: str, key: str, secret: str, route: str) -> dict:
    room = f"browser-media-{uuid4().hex}"

    def token(identity: str) -> str:
        return (
            api.AccessToken(key, secret)
            .with_identity(identity)
            .with_ttl(timedelta(minutes=5))
            .with_grants(api.VideoGrants(room_join=True, room=room))
            .to_jwt()
        )

    page = await browser.new_page()
    try:
        # AudioWorklet needs a secure context. Serve the shell inside Playwright.
        origin = "https://media-probe.test/"
        await page.route(origin, lambda intercepted: intercepted.fulfill(content_type="text/html", body="<!doctype html>"))
        await page.goto(origin)
        await page.add_script_tag(path=str(SDK_BUNDLE))
        await page.add_script_tag(path=str(FIXTURE))
        async with asyncio.timeout(25), asyncio.TaskGroup() as group:
            group.create_task(run_probe(url, token("probe-responder"), "responder", "probe-browser", 24))
            result = await page.evaluate("options => window.runBrowserMediaProbe(options)", {
                "url": url, "token": token("probe-browser"), "route": route,
            })
    finally:
        await page.close()

    routes = result["routes"]
    assert set(routes) == {"outbound", "inbound"}, f"Missing selected audio paths: {routes}"
    for direction, path in routes.items():
        if route == "relay-tls":
            # Chromium can relabel a TURN candidate as peer-reflexive while retaining its relay protocol.
            assert path["icePolicy"] == "relay" and path["local"] in {"relay", "prflx"}, (
                f"{direction} selected a non-relay path: {path}"
            )
            relay_protocol = path["relayProtocol"]
            assert relay_protocol == "tls" or (relay_protocol is None and path["usesTurnsUri"]), (
                f"{direction} lacks TURN/TLS evidence: {path}"
            )
        else:
            assert "relay" not in (path["local"], path["remote"]) and not path["relayProtocol"] and not path["usesTurnsUri"], (
                f"{direction} used a relay: {path}"
            )
    assert result["markerRttMs"] > 0, "Expected a positive marker round-trip time"
    return result


def browser_options(channel: str) -> dict:
    return {
        "args": ["--autoplay-policy=no-user-gesture-required"],
        **({} if channel == "chromium" else {"channel": channel}),
    }


def percentiles(values: list[float]) -> dict:
    ordered = sorted(values)
    if not ordered:
        return {}
    return {f"p{rank}": round(ordered[math.ceil(len(ordered) * rank / 100) - 1], 1) for rank in (50, 95)}


def probe_error(error: Exception) -> str:
    if isinstance(error, ExceptionGroup):
        return "; ".join(probe_error(item) for item in error.exceptions)
    return f"{type(error).__name__}: {error}"


@pytest.mark.staging
@pytest.mark.skipif(not os.getenv("VOICE_STAGE_MEDIA_URL"), reason="Staging media endpoint is unset")
def test_staging_browser_direct_and_turn_tls():
    url = os.environ["VOICE_STAGE_MEDIA_URL"]
    assert urlsplit(url).scheme == "wss", "The staging media endpoint must use wss"
    key, secret = os.environ["LIVEKIT_API_KEY"], os.environ["LIVEKIT_API_SECRET"]
    sample_count = int(os.getenv("VOICE_STAGE_MEDIA_PAIRS", "20"))
    assert sample_count > 0, "Provide at least one pair"
    channel = os.getenv("VOICE_STAGE_MEDIA_BROWSER", "chromium")

    async def run():
        results = {route: [] for route in ROUTES}
        paired_deltas = []
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(**browser_options(channel))
            try:
                print(json.dumps({"browser": channel, "version": browser.version, "pairs": sample_count}), flush=True)
                for index in range(sample_count):
                    pair = {}
                    for route in ROUTES if index % 2 == 0 else reversed(ROUTES):
                        try:
                            result = await browser_exchange(browser, url, key, secret, route)
                        except Exception as error:
                            print(json.dumps({"pair": index + 1, "route": route, "error": probe_error(error)}), flush=True)
                            continue
                        results[route].append(result)
                        pair[route] = result["markerRttMs"]
                        print(json.dumps({"pair": index + 1, "route": route, **result}), flush=True)
                    if len(pair) == len(ROUTES):
                        paired_deltas.append(pair["relay-tls"] - pair["direct"])
            finally:
                await browser.close()

        summary = {}
        for route, samples in results.items():
            summary[route] = {
                "passed": len(samples), "failed": sample_count - len(samples),
                "marker_rtt_ms": percentiles([sample["markerRttMs"] for sample in samples]),
                "join_to_reply_marker_ms": percentiles([sample["joinToReplyMarkerMs"] for sample in samples]),
            }
        summary["paired_relay_minus_direct_rtt_ms"] = {"pairs": len(paired_deltas), **percentiles(paired_deltas)}
        print(json.dumps({"browser_media_summary": summary}), flush=True)
        assert len(paired_deltas) == sample_count, "One or more browser media comparisons failed"

    asyncio.run(run())
