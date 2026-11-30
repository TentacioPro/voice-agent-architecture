import asyncio
import json
import math
import os
import struct
import wave
from types import SimpleNamespace

import pytest
from aiohttp import web
from playwright.async_api import async_playwright, expect

from voice_runtime.media.console import WEB_DIST, Settings, create_app
from voice_runtime.voice.worker import WebTrace


@pytest.mark.layer1
@pytest.mark.media
@pytest.mark.skipif(not (os.getenv("VOICE_LAB_URL") and os.getenv("VOICE_LAB_BROWSER")), reason="Local lab is unset")
@pytest.mark.skipif(not (WEB_DIST / "index.html").is_file(), reason="Build the React console to run this test")
def test_react_caller_operator_audio_and_trace(tmp_path, monkeypatch):
    fixture = tmp_path / "test-microphone.wav"
    rate = 48_000
    with wave.open(str(fixture), "wb") as recording:
        recording.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        recording.writeframes(b"".join(
            struct.pack("<h", int(6500 * math.sin(2 * math.pi * 500 * index / rate))) for index in range(rate * 2)
        ))

    async def run():
        settings = Settings(
            os.environ["VOICE_LAB_URL"], "layer12lab", "layer12-local-test-credentials-only",
            "local-caller-code", "local-operator-code", worker_trace_secret="local-worker-secret",
        )
        runner = web.AppRunner(create_app(settings))
        await runner.setup()
        try:
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            port = runner.addresses[0][1]
            url = f"http://127.0.0.1:{port}"
            async with async_playwright() as playwright:
                channel = os.environ["VOICE_LAB_BROWSER"]
                browser = await playwright.chromium.launch(
                    args=["--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={fixture}"],
                    **({} if channel == "chromium" else {"channel": channel}),
                )
                try:
                    desktop = await browser.new_context(viewport={"width": 1280, "height": 800}, permissions=["microphone"], accept_downloads=True)
                    mobile = await browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, permissions=["microphone"])
                    caller, operator = await mobile.new_page(), await desktop.new_page()
                    await asyncio.gather(caller.goto(url), operator.goto(url))
                    await expect(caller.get_by_role("heading", name="Voice call")).to_be_visible()
                    assert await caller.evaluate("document.documentElement.scrollWidth === window.innerWidth")
                    await caller.screenshot(path=str(tmp_path / "mobile-caller.png"))

                    await caller.get_by_label("Access code").fill("incorrect")
                    await caller.get_by_role("button", name="Call", exact=True).click()
                    await expect(caller.get_by_role("alert")).to_have_text("Check the access code")
                    await caller.get_by_label("Access code").fill(settings.caller_code)
                    await caller.get_by_role("button", name="Call", exact=True).click()
                    await expect(caller.get_by_role("status")).to_have_text("Connected", timeout=15000)
                    call_id = await caller.get_by_label("Call ID").input_value()
                    assert (await caller.request.get(f"{url}/api/calls/{call_id}")).status == 401

                    await caller.get_by_text("Audio settings", exact=True).click()
                    echo = caller.get_by_label("Echo cancellation")
                    await expect(echo).to_be_checked()
                    await expect(caller.get_by_label("Noise suppression")).to_be_checked()
                    await expect(caller.get_by_label("Auto gain control")).to_be_checked()
                    # Keep the synthetic sine intact. Normal callers begin with all processing enabled.
                    for label in ("Echo cancellation", "Noise suppression", "Auto gain control"):
                        checkbox = caller.get_by_label(label)
                        await checkbox.click()
                        await expect(checkbox).not_to_be_checked()
                    await caller.get_by_role("button", name="Mute mic").click()
                    await expect(caller.get_by_role("button", name="Unmute mic")).to_have_attribute("aria-pressed", "true")
                    await caller.get_by_role("button", name="Unmute mic").click()

                    await operator.get_by_role("button", name="Agent", exact=True).click()
                    await operator.get_by_label("Call ID").fill(call_id)
                    await operator.get_by_label("Operator access code").fill(settings.operator_code)
                    await operator.get_by_role("button", name="Open trace").click()
                    await expect(operator.get_by_role("region", name="Call trace")).to_be_visible()
                    await operator.get_by_text("Audio settings", exact=True).click()
                    for label in ("Echo cancellation", "Noise suppression", "Auto gain control"):
                        await operator.get_by_label(label).uncheck()
                    await operator.get_by_role("button", name="Join test audio").click()
                    await expect(operator.get_by_role("status").first).to_have_text("Connected", timeout=15000)

                    async def verify_audio(page):
                        await page.locator("audio").wait_for(state="attached")
                        return await page.evaluate("""async () => {
                            const remote = document.querySelector('audio');
                            const context = new AudioContext();
                            await context.resume();
                            const analyser = context.createAnalyser();
                            context.createMediaStreamSource(remote.srcObject).connect(analyser);
                            const samples = new Float32Array(analyser.fftSize);
                            const deadline = performance.now() + 5000;
                            try {
                                while (performance.now() < deadline) {
                                    analyser.getFloatTimeDomainData(samples);
                                    let sin = 0, cos = 0;
                                    for (let i = 0; i < samples.length; i++) {
                                        const phase = 2 * Math.PI * 500 * i / context.sampleRate;
                                        sin += samples[i] * Math.sin(phase);
                                        cos += samples[i] * Math.cos(phase);
                                    }
                                    if (Math.hypot(sin, cos) / samples.length > 0.015) return true;
                                    await new Promise(resolve => setTimeout(resolve, 100));
                                }
                                return false;
                            } finally { await context.close(); }
                        }""")

                    assert all(await asyncio.gather(verify_audio(caller), verify_audio(operator)))
                    await caller.get_by_role("button", name="Mute speaker").click()
                    await expect(caller.get_by_role("button", name="Unmute speaker")).to_have_attribute("aria-pressed", "true")
                    assert await caller.locator("audio").evaluate("audio => audio.muted")
                    await operator.screenshot(path=str(tmp_path / "desktop-agent.png"))

                    endpoint = f"{url}/internal/calls/{call_id}/events"
                    worker_sample = {"events": [{"name": "tts_first_audio", "details": {"durationMs": 72, "turn": 1, "transcript": "must be dropped"}}]}
                    assert (await operator.request.post(endpoint, data=worker_sample)).status == 401
                    assert (await operator.request.post(endpoint, data=worker_sample, headers={"Authorization": f"Bearer {settings.worker_trace_secret}"})).status == 204
                    monkeypatch.setenv("VOICE_WEB_TRACE_URL", url)
                    monkeypatch.setenv("VOICE_WEB_TRACE_SECRET", settings.worker_trace_secret)
                    shutdown_handlers = []
                    worker = WebTrace(SimpleNamespace(
                        room=SimpleNamespace(name=f"web-{call_id}"), add_shutdown_callback=shutdown_handlers.append,
                    ))
                    worker.event("worker_ready")
                    await shutdown_handlers[0]()
                    await expect(operator.get_by_role("cell", name="tts first audio")).to_be_visible(timeout=10000)
                    await expect(operator.get_by_role("cell", name="worker ready")).to_be_visible(timeout=10000)
                    await expect(operator.get_by_role("cell", name="remote audio playing").first).to_be_visible(timeout=10000)
                    async with operator.expect_download() as downloaded:
                        await operator.get_by_role("button", name="Export JSON").click()
                    download = await downloaded.value
                    trace = json.loads((await download.path()).read_text())
                    assert trace["callId"] == call_id
                    assert {event["source"] for event in trace["events"]} >= {"caller", "operator", "worker"}
                    assert "must be dropped" not in json.dumps(trace)

                    await caller.get_by_role("button", name="End call").click()
                    await expect(caller.get_by_role("status")).to_have_text("Call ended", timeout=15000)
                    await expect(operator.get_by_role("cell", name="call ended")).to_be_visible(timeout=10000)
                finally:
                    await browser.close()
        finally:
            await runner.cleanup()

    asyncio.run(run())
