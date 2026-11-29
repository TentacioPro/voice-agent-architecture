---
id: voice-agent.test-evidence
version: 9
content_sha256: 20475ea7233491f0b94fb7fc947c0fd5307f8d7cd2994a4aa8b5867071bbb684
type: test-evidence
title: Test evidence
description: Observed test runs with commands, conditions, and verification limits.
sections:
  e001--standalone-diagram-rendering: Browser fit, zoom, labels, and diagram connections.
  e002--joint-local-media-gate-and-worker-smoke: Local media tests, worker startup, and one interruption sample.
  e003--layer-1-only-media-gate: The six-case browser, SIP, and transport qualification run.
  e004--track-unsubscribe-and-reader-lifetime: Reader cleanup failure and verified replacement behavior.
  e005--notebook-tooling-verification: Document integrity and portable skill compatibility.
  e006--standalone-media-probe-and-local-regression: Two-way marker exchange and joint local media gate.
  e007--india-livekit-cloud-smoke-test: Receiver markers through the India realtime endpoint.
  e008--india-livekit-cloud-sip-loopback: Authenticated SIP signaling, two-way RTP, DTMF, and hang-up through the India endpoint.
  e009--india-browser-direct-and-turntls-comparison: Paired browser media measurements on one staging test host.
  e010--react-call-console-and-manual-audio: Local React audio and trace checks plus manual calls through the India endpoint.
  record-the-next-run: Required evidence fields for a new test result.
---

# Test evidence

[Notebook home](README.md) · [Current state](STATE.md) · [Runtime commands](runtime/README.md)

Each entry records the command or procedure, environment, observed output, and limits. An old run supports the build and path it exercised. Append fresh results after relevant changes.

## E001 — Standalone diagram rendering

**2026-11-30** · Edge headless with 360, 640, and 1280 px viewports.

Verified 23 SVG labels, 23 matching component descriptions, 30 connections, fit-to-width without horizontal clipping, and access to the far edge in zoom mode. The diagram has no external resources. The direct in-app browser session could not be inspected. [HTML diagram](../voice-agent-architecture.html)

## E002 — Joint local media gate and worker smoke

**2026-11-30** · Isolated Docker LiveKit/SIP, Windows receiver probes, Chromium via Edge, and a separately built Linux worker image.

The Windows runner's equivalent command today is `./scripts/run-lab.ps1 -Gate media`. The original joint run used the earlier default that selected all media tests.

```text
receiver heard replacement 141 ms after interrupt request
5 passed in 15.70s
PASS non-root worker dependencies and Silero startup
PASS worker configuration validation
```

Verified two-way WebRTC and local SIP/RTP, DTMF and hang-up, controlled playback interruption and recovery, and a synthetic spoken correction with real VAD and scripted STT. The image smoke test used a non-root user. Configuration validation used placeholder values. The 141 ms sample was a single receiver measurement from interrupt request to replacement audio. It does not establish hosted inference latency, barge-in p95, carrier quality, or booking correctness. [Layer 2](02-call-runtime-and-voice-engines.md)

## E003 — Layer 1 only media gate

**2026-11-30** · `./scripts/run-lab.ps1 -Gate layer1` from the runtime directory.

```text
6 passed, 2 deselected in 11.33s
```

Verified SDK-to-SDK WebRTC; two-way audio through a real Chromium track; detection of a one-way call; audio on a replacement track; four simultaneous isolated rooms carrying different markers; and local SIP/RTP loopback with one DTMF event and far-leg disconnect. The two deselected cases were Layer 2. These calls ran with local channels and synthetic audio. Carrier PSTN, TURN, load capacity, impairment, warm transfer, and acoustic echo still need evidence. [Layer 1](01-media-and-audio-front-end.md) · [Integration tests](runtime/tests/test_media_call.py)

## E004 — Track unsubscribe and reader lifetime

**2026-11-30** · Same Layer 1 lab and pinned Python RTC SDK.

The replacement test initially timed out waiting for the old `AudioStream` iterator after the SDK delivered `track_unsubscribed`. The rerun closed the reader on unsubscribe and received a different marker on the new track. The passing run is E003. This demonstrates track replacement behavior on the tested SDK. ICE restart and network recovery still need their own runs.

## E005 — Notebook tooling verification

**2026-11-30** · Local Markdown notebook and temporary greenfield and brownfield fixtures.

The [local version checker](runtime/scripts/notebook_versions.py) validated the ten documents. Its fixture tests exercised new-file stamping, revision increments on edits, stable identity on rename, and rejection of duplicate IDs and stale fingerprints. The portable skill passed its validator and checked copies of the voice-agent notebook without changing their fingerprints.

```text
Checked 10 Markdown documents, updated 0
Skill is valid!
PASS existing voice-agent notebook fingerprints and routes
```

This is documentation and tooling evidence. The media evidence remains [E003](#e003--layer-1-only-media-gate).

## E006 — Standalone media probe and local regression

**2026-11-30** · `./scripts/run-lab.ps1 -Gate media` from `runtime`, using the pinned local Docker LiveKit/SIP stack and Edge Chromium. The standalone responder decoded 500 Hz and the caller decoded 900 Hz. The joint gate included seven Layer 1 tests and two Layer 2 regressions.

```text
9 passed in 20.30s
```

The first Layer 1 run exposed the SDK's lack of an async context manager on `AudioStream`. Explicit stream closing fixed the probe. The following joint run passed the probe and timed out in the four-room marker case (`1 failed, 8 passed in 27.13s`). The four-room case passed on the final run. The reason for the isolated timeout remains unverified. The new probe ran over local SDK WebRTC, and the SIP test still used the local loopback trunk. Staging, forced TURN, and real-carrier PSTN remain open. [Probe runbook](runtime/README.md#staging-media-probe)

## E007 — India LiveKit Cloud smoke test

**2026-11-30** · Ran `media_probe.py responder --remote-identity probe-caller --timeout 45` and `media_probe.py caller --remote-identity probe-responder --timeout 45` as separate processes on one Windows host. Both joined a fresh room on the dummy project using its `india.rtc.livekit.cloud` endpoint. LiveKit CLI 2.20.1 minted five-minute room tokens. Both Python RTC clients used version 1.2.1.

```text
responder received 500 Hz
caller received 900 Hz
responder exit code 0
caller exit code 0
```

This establishes two-way SDK audio through the India realtime endpoint from the test host's network. The event times show about 131 ms from responder detection of 500 Hz to caller detection of 900 Hz in this single synthetic exchange. This interval includes the responder's marker generation and the return audio path. The selected ICE pair, forced TURN, other Indian access networks, browser and device behavior, and real-carrier calls remain unverified. [Probe runbook](runtime/README.md#staging-media-probe)

## E008 — India LiveKit Cloud SIP loopback

**2026-11-30** · One-off Python run against the dummy LiveKit Cloud project using RTC SDK 1.2.1 and the existing `assert_media_round_trip` fixture. Created a temporary inbound trunk restricted to synthetic numbers and SIP digest authentication, with a dispatch rule scoped to that trunk. An inline outbound trunk dialed the project's `india.sip.livekit.cloud` URI over TCP with `destination_country=in`. The two RTC receivers joined separate rooms through the India realtime endpoint.

```text
SIP answered
RTP marker exchange passed in both directions
DTMF 5 reached the far leg
Hang-up propagated to the far leg
```

The run exited zero and deleted both temporary resources. A separate CLI check showed zero inbound trunks, outbound trunks, and dispatch rules, matching the starting inventory. The call used a direct SIP URI and synthetic numbers. Indian carrier routing, PSTN audio, transfer, and codec coverage still need a live carrier route.

## E009 — India browser direct and TURN/TLS comparison

**2026-11-30** · Ran `pytest -q -s -m staging tests/test_browser_media.py` using Edge Chromium 158.0.4370.45, LiveKit JS 2.25.0, and Python RTC 1.2.1. The browser and responder ran on one Windows host and joined fresh rooms through the dummy project's India realtime endpoint. Alternate pairs began with a different route. The responder detected the browser's 500 Hz tone and the browser detected the 900 Hz reply in its audio graph.

| Browser route | Passed | Marker round trip p50 / p95 | Join to reply marker p50 / p95 |
|---|---:|---:|---:|
| Direct WebRTC, UDP | 20/20 | 280 / 310 ms | 841 / 948 ms |
| Forced TURN/TLS | 20/20 | 270 / 350 ms | 1,071 / 1,315 ms |

The paired relay-minus-direct marker interval was −10 ms at p50 and +70 ms at p95. The browser's selected pair for each active audio direction showed UDP without TURN metadata on direct calls. Relayed calls used relay-only ICE and reported a TLS relay protocol and a `turns:` URI. Chromium can retain relay metadata when it labels the selected local candidate peer-reflexive. [WebRTC implementation](https://webrtc.googlesource.com/src/%2B/c85e4737404a1399b5d4ffd8a8eb4ac8cd77fcdd/p2p/base/connection.cc)

The marker timings include detection and buffering at both receivers. Join-to-reply timing also includes room setup, publication, and fixture scheduling. This is one network and device configuration with 20 samples per route. Other Indian access networks, real device handoff, and the 500 ms p95 hosted-agent target still need measurements. [Runbook](runtime/README.md#browser-comparison-on-staging)

The final staging fixture passed a fresh one-pair smoke test. The local browser test continues to exercise the loopback signaling path with its existing fixture. The subsequent `./scripts/run-lab.ps1 -Gate layer1` run completed with `7 passed, 3 deselected in 14.88s`.

## E010 — React call console and manual audio

**2026-11-30** · Built the React console with `npm --prefix web run build` from `runtime` and ran `./scripts/run-lab.ps1 -Gate layer1`, which reported `8 passed, 3 deselected in 28.63s`. The local test used two Chromium contexts with desktop and mobile-sized viewports, a synthetic microphone waveform, and separate caller and operator access codes. Both receivers decoded the 500 Hz audio. The test checked unauthorized access, mute and playback controls, trace authorization, worker-event delivery and export, and hang-up. Browser processing was switched off for the sine-wave check so suppression would leave the fixture intact.

On the dummy India Cloud project, a manual app call started both browser audio players, showed echo cancellation active in Chromium, exported the shared trace, and ended the room. On that call, the elapsed time from the caller's tap to room connection was 2,529 ms, and to microphone publication was 2,768 ms. The operator joined separately. An additional app call forced the caller through TURN/TLS, showed that route in the console, and started audio in both browsers.

The app shell JavaScript measured 58,137 bytes with Brotli compression. The separate LiveKit SDK chunk measured 134,585 bytes. The build produced byte-matching Brotli and gzip representations. Physical mobile devices, real acoustic echo suppression, scripted impairment and handoff, and the hosted-agent receiver-side 500 ms p95 target remain open. [React runbook](runtime/README.md#react-call-console)

## Record the next run

Use the next evidence ID. Record the date, command, effective versions or release ID, deployment and network path, fixture, exact output, and what remains unverified. Mark skipped and deselected cases explicitly. For staging, preserve caller-side media timing and the selected ICE route or SIP codec alongside the call outcome.
