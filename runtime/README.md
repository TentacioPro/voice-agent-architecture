---
id: voice-agent.runtime.runbook
version: 4
content_sha256: cadf6184a445ed326c8c3962fb772f12d20d0e1d23e7ff5e594bfcc40bd2e320
type: runbook
title: Standalone voice runtime
description: Commands and prerequisites for the local media lab and hosted cascade worker.
sections:
  lab-setup: Dependency setup, local browser and SIP gates, and teardown.
  staging-media-probe: Independent caller and responder commands for a staging room.
  react-call-console: Caller and operator UI, capture settings, tracing, and browser end-to-end checks.
  hosted-worker: Provider configuration, worker startup, and release prerequisites.
---

# Standalone voice runtime

Layer 1 uses LiveKit and LiveKit SIP. Layer 2 uses LiveKit Agents with a hosted cascade. This workspace has its own lockfiles and media stack.

## Lab setup

Install Python 3.11, uv, Node 22.22 or newer, and Docker with Compose. Run:

```powershell
uv sync --locked --python 3.11
npm ci --ignore-scripts
./scripts/run-lab.ps1
```

The default Windows gate runs Layer 1 only. Use `./scripts/run-lab.ps1 -Gate media` for the joint media suite.

On Linux, set `VOICE_LAB_NODE_IP` to a test runner interface address reachable by the SDK and browser. Install Chromium with `uv run --locked playwright install --with-deps chromium`. Start the lab with `docker compose -p voice-layer12 up -d --wait`. Set `VOICE_LAB_URL=ws://127.0.0.1:17880`, `VOICE_LAB_BROWSER=chromium`, and `VOICE_LAB_SIP_ADDRESS=sip`, then run `uv run --locked pytest -q -s -m layer1`. Stop it with `docker compose -p voice-layer12 down`.

The lab publishes signaling only on loopback and media on the selected interface. Keep it on a trusted test network. The fixed lab tokens and SIP loopback data are for this stack.

The receiver suite covers distinct audio markers in both directions, browser decoding, SIP signaling and RTP in two rooms, and playback cancellation and recovery inside a real `AgentSession`. The voiced fixture uses synthetic caller audio and a scripted STT result so it exercises speech detection and turn flow without calling a provider.

## Staging media probe

Use a dedicated LiveKit test room and two short-lived room tokens, each with publish and subscribe permissions and its own identity. Supply `LIVEKIT_URL` and `VOICE_MEDIA_PROBE_TOKEN` in each process environment. The URL uses `wss` for staging. The probe also accepts loopback `ws` for the local lab.

Run these commands from `runtime` in separate terminals. Use the `probe-responder` token in the responder terminal and the `probe-caller` token in the caller terminal.

```powershell
uv run --locked python src/voice_runtime/media_probe.py responder --remote-identity probe-caller
uv run --locked python src/voice_runtime/media_probe.py caller --remote-identity probe-responder
```

The responder waits for decoded 500 Hz audio before sending a 900 Hz reply. The caller checks for that reply in decoded audio. Save both sets of JSON events. A passing run has a `received` event at each side and a zero exit code in both terminals. `--timeout` sets the deadline for connecting and completing the exchange. Run the caller from the network you want to qualify and capture route or codec evidence separately.

For a carrier test, point the responder at the SIP participant identity assigned by the staging route. Inject a 500 Hz test tone into the phone-side input and verify the 900 Hz reply in the phone-side receive capture. For a browser test, use the same markers with a known audio fixture and browser receiver capture. See the [Layer 1 acceptance matrix](../01-media-and-audio-front-end.md#deployment-and-acceptance) for the remaining cases.

### Browser comparison on staging

Install the pinned Python and browser SDK test dependencies from the lab setup. Supply `VOICE_STAGE_MEDIA_URL` for the staging `wss` endpoint and inject `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` from the test project's secret store. The runner signs short-lived participant tokens for a fresh room per sample. It defaults to 20 pairs and Playwright Chromium. Set `VOICE_STAGE_MEDIA_PAIRS` to adjust the sample count or `VOICE_STAGE_MEDIA_BROWSER=msedge` to use installed Edge.

```powershell
uv run --locked pytest -q -s -m staging tests/test_browser_media.py
```

Each pair sends the same 500 Hz tone from the browser and waits for the responder's 900 Hz reply. The direct run removes TURN servers from the browser's ICE config. The relay run permits only TURN/TLS servers and verifies TLS evidence on the selected inbound and outbound audio paths. The summary gives marker round-trip and join-to-reply marker p50 and p95, failed samples, and the paired relay-minus-direct delta. The round trip includes marker detection and buffering at both receivers.

## Hosted worker

The worker takes explicit LiveKit, Deepgram, OpenAI, and Cartesia settings listed in `.env.example`. Supply settings via the process environment or container secret injection. Run `uv run --locked python src/voice_runtime/worker.py start` or build the Dockerfile and run it with the same environment. The worker uses named dispatch, prewarms Silero VAD, pins model configuration at startup, and disables session recording.

Use [Layer 1](../01-media-and-audio-front-end.md) and [Layer 2](../02-call-runtime-and-voice-engines.md) for the release gates. The app release depends on authenticated room access, hosted-provider call results, and a measured latency and interruption baseline. Carrier qualification applies to the phone release. The speech-native challenger and workflows with write access require their own admission tests.

## React call console

The console is an audio-only HTTPS web client backed by the Python room-token and trace server. The **Caller** starts a room, controls microphone and playback, and can copy the call ID. The **Agent** view opens a call by ID with the separate operator code, can join a manual audio test, and can end the entire room. Each role can export its authorized trace. The trace includes connection and media events and has a bounded, in-memory one-hour window.

Build from `runtime/web` with `npm ci` and `npm run build`. From `runtime`, inject `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `VOICE_WEB_CALLER_CODE`, and `VOICE_WEB_OPERATOR_CODE`, then run:

```powershell
uv run --locked python src/voice_runtime/web.py
```

Open `http://127.0.0.1:8080`. In `manual` mode, open a second browser window, select **Agent**, and enter the call ID and operator code. Join audio on a separate device or use headphones when both sides are in the same room. Use the local lab's existing media stack or a test LiveKit Cloud project. For device access across the network, use an HTTPS reverse proxy, set `VOICE_WEB_PUBLIC_ORIGIN` to its origin, and bind the server on the proxy's private interface. Use distinct random access codes. The staging access codes and in-memory call registry are scoped to this console. Production deployment still needs the application's identity provider and a shared trace store.

Set `VOICE_WEB_AGENT_MODE=hosted` and run the configured named cascade worker for AI calls. Configure `VOICE_WEB_TRACE_SECRET` on both processes and `VOICE_WEB_TRACE_URL` on the worker to send stage timings to the same call trace. The worker emits structured logs keyed by call ID and sends the trace in a bounded background batch. The console's event schema stores timing, route, and capture settings. It excludes audio, transcripts, device labels, and access credentials.

Mic capture starts with echo cancellation, noise suppression, automatic gain control, and preferred mono audio. The audio settings show both preferences and values reported by the browser, which can vary by device. The SDK uses its speech Opus preset, discontinuous transmission, and redundancy. It manages reconnect and the fallback media route. The React app batches diagnostics outside the audio flow. Speaker selection is available where the browser exposes that capability.

After building the console, `./scripts/run-lab.ps1 -Gate layer1` includes a two-browser manual-audio test with receiver-side tone assertions, controls, trace authorization, export, and clean hang-up. This lab covers Chromium and a mobile-sized viewport. Physical Android Chrome and iOS Safari, acoustic echo, weaker links, and the hosted cascade's receiver-side p95 require separate qualification. [Layer 1 app plan](../01-media-and-audio-front-end.md#next-steps-for-app-calling)
