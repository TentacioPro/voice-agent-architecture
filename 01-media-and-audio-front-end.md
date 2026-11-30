---
id: voice-agent.layer-01-media
version: 12
content_sha256: c60b416792e6cc23f4eb5dbc753881817776c6980ff2d5ce46a331fef9ae6518
type: layer
title: Layer 1 — Media and audio front end
description: Browser and SIP transport, audio frames, track lifecycle, and media acceptance.
sections:
  scope: Layer boundary and bidirectional media path.
  code-to-reuse: LiveKit and harness dependencies plus audio adapter requirements.
  regression-cases: One-way audio, replacement, reconnect, codecs, DTMF, and queue behavior.
  first-test-and-merge-gate: Two-way marker probe and repeatable test strategy.
  deployment-and-acceptance: Production staging gates for network, carrier, devices, and operations.
  architecture-diagram-crosswalk: Where app media, agent interaction, and release gates sit in the diagram.
  app-calling-production-readiness: Verified baseline and required evidence on weak links, devices, and under load.
  launch-exit-criteria: Device scope, media platform, numeric release gates, sample sizes, and the Android budget risk.
  next-steps-for-app-calling: Direct and relayed browser runs, recovery, and the cross-layer test handoff.
  local-verification: Measured local result and remaining coverage gaps.
---

# Layer 1 — Media and audio front end

[Notebook home](NOTEBOOK.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 2](02-call-runtime-and-voice-engines.md)

**Status** — Ready for controlled staging. Layer 1 production acceptance is open, and its plan is closed: the [launch exit criteria](#launch-exit-criteria) set the targets the open gates must meet. The React manual call, local media regressions, single-host India direct and TURN/TLS checks, and the local caller-only link-drop gate passed. The first release uses browser and mobile WebRTC. Carrier acceptance belongs to the later phone release.

[Runtime and test commands](runtime/README.md) · [Media integration tests](runtime/tests/test_media_call.py)

## Scope

Carry audio from the browser or phone to the call runtime and back. Own call setup, track lifecycle, frame delivery, playback queues, and transport events. Layer 2 decides when a caller has finished or interrupted. Layer 1 applies playback commands and exposes the resulting media events.

```text
Browser or mobile → WebRTC ──────────────┐
Phone → carrier and SIP trunk → SIP/RTP ─┴→ LiveKit room → audio adapter → Layer 2
Caller playback ← LiveKit room ← bounded output queue ← Layer 2
```

## Code to reuse

| Pick | Reuse |
|---|---|
| [LiveKit Server](https://github.com/livekit/livekit) and [LiveKit SIP](https://github.com/livekit/sip) | WebRTC rooms, TURN, SIP bridge, RTP, and participant lifecycle. Start from the [self-hosted SIP setup](https://docs.livekit.io/transport/self-hosting/sip-server/) and [upstream SIP test client](https://github.com/livekit/sip/tree/main/test/client). |
| [Browser SDK](https://github.com/livekit/client-sdk-js) and [Python RTC SDK](https://docs.livekit.io/reference/python/livekit/rtc/index.html) | Track publication and subscription, reconnect events, decoded audio frames, and audio publication. Use the SDK's [playback queue controls](https://docs.livekit.io/reference/python/livekit/rtc/audio_source.html). |
| [Playwright](https://github.com/microsoft/playwright), [SIPp](https://github.com/SIPp/sipp/blob/master/docs/media.rst), and [Linux netem](https://man7.org/linux/man-pages/man8/tc-netem.8.html) | Browser calls with a known WAV, SIP calls with known RTP and DTMF, and controlled network impairment. Keep a real carrier and speakerphone scenario for effects the harness cannot reproduce. |

Keep the adapter narrow. Attach call and track identities, track generation, audio format, and timing to decoded frames. Reject late frames from superseded tracks. Close the old audio reader on `track_unsubscribed`. The pinned Python RTC SDK delivered that event without ending the reader iterator in the local test. Bound queues and expose drops and queue depth. Begin with browser echo cancellation. Benchmark optional server-side denoising on phone speech before adopting it. Resample where required by the consumer.

The React console requests browser echo cancellation, noise suppression, automatic gain control, and preferred mono capture. It exposes those preferences and the effective settings reported by the active mic track. LiveKit uses the speech Opus preset, discontinuous transmission, and redundant audio encoding. WebRTC carries the audio directly and manages reconnect and relay fallback. The console samples route, codec, RTT, jitter, and packet loss outside the media flow and associates events with the room's call ID. [Console runbook](runtime/README.md#react-call-console)

## Regression cases

| Break | Assert at the receiving boundary |
|---|---|
| SIP answers, then media is late, absent, or one-way | Detect distinct inbound and outbound audio markers within separate deadlines. Test delayed first RTP and a human participant joining the room. [Delayed RTP report](https://github.com/livekit/sip/issues/812) · [Participant transition report](https://github.com/livekit/livekit/issues/4324) |
| Direct UDP unavailable or network interrupted | Verify the selected relay path, then exercise resume and full rejoin. Audio recovers with one active track and without stale frames. [LiveKit reconnect lifecycle](https://docs.livekit.io/intro/basics/connect/) |
| Consumer stalls or playback is cleared | Queue stays bounded, dropped frames appear in telemetry, and old audio stops within the playback budget at the receiver. |
| Codec or filter changes | Markers stay detectable, duration stays within tolerance, and quiet initial syllables remain intact. Check clean, accented, and code-switched fixtures through each supported codec. |
| DTMF, hang-up, or transfer races | Deliver one expected event per digit, emit call end once, release resources, and keep the caller connected after a failed warm transfer. |

## First test and merge gate

1. Run browser → LiveKit → probe → browser. Publish a known WAV with marker A. Detect A at the probe, return marker B, and detect B at the browser. Use decoded-audio correlation or marker detection to tolerate codec differences.
2. Disable one audio direction to verify the test fails. Save the input and received audio with the ordered call-event timeline.
3. Run the same contract through SIPp. Keep the voice models out of this harness to isolate transport failures.
4. Gate pull requests on deterministic browser and SIP cases. Run impaired-network and concurrent-call scenarios nightly. Include speakerphone checks for each supported channel and real-carrier probes for the phone release.

Pin SDKs, containers, fixtures, and impairment profiles. Record setup-to-first-media, transport delay, recovery time, playback-stop time, and frame drops. Establish budgets against the initial measured baseline and track them separately from the whole agent's 500 ms first-useful-audio target.

## Deployment and acceptance

The lab pins LiveKit and LiveKit SIP images and isolates signaling on loopback. Its disposable SIP trunk and routing rule exercise the bridge locally. Qualify Layer 1 without an agent by pointing browser and phone callers at a deterministic audio probe that plays distinct markers and observes audio at both endpoints.

The [standalone probe](runtime/README.md#staging-media-probe) provides a LiveKit responder and a caller that checks for the reply. For browser and SIP acceptance, run the responder against the expected participant and retain decoded marker evidence on the browser or phone side.

| Launch gate | Required staging evidence |
|---|---|
| **App deployment and access** | Show trusted TLS, room-scoped short-lived tokens, rejected access to unauthorized rooms, and authenticated TURN/TLS on the chosen relay path. Verify reachability and firewall rules from outside the staging network. [LiveKit deployment](https://docs.livekit.io/transport/self-hosting/deployment/) · [Ports and firewall](https://docs.livekit.io/transport/self-hosting/ports-firewall/) |
| **Browser and mobile** | Incoming and outgoing audio over direct ICE and forced relay. Confirm the actual selected candidate pair. Verify mic permission and device changes, reconnect under dropped connectivity, and speakerphone echo on supported devices. |
| **Phone release** | Use an authenticated carrier trunk for inbound and outbound calls. Exercise early or missing RTP, negotiated codecs, DTMF, rejected transfer recovery, successful transfer, and hang-up from either end. Measure bidirectional audio at the receiving ends. |
| **Audio front end** | Verify resampling and format changes, onset preservation on quiet and code-switched speech, and an explicit bound on queues under a slow consumer. Log dropped frames and time from a playback clear to silence at the receiver. |
| **Capacity and degradation** | Run concurrent rooms at the target peak and above it. Start with the app's expected mix of direct and relayed WebRTC. Include SIP in the load mix for the phone release. Exercise jitter, burst loss, and reordering. Report call setup success, one-way audio rate, first-media and recovery p95, and observed capacity limits. Supplement transport load with probes that decode audio in both directions. [LiveKit benchmarking](https://docs.livekit.io/transport/self-hosting/benchmark/) |
| **Operations** | Exercise a failed media node, rolling deploy and rollback. Check whether existing calls drain as expected, new calls find healthy nodes, and independent active probes alert on failed or one-way media. [Distributed deployment](https://docs.livekit.io/transport/self-hosting/distributed/) |

Run the staging gates against the same pinned build, network route, and settings intended for launch. Retain receiver audio or markers, selected ICE pairs and codecs, and call-event timestamps as evidence. Agree on channel-specific transport budgets from measured staging results before release.

## Architecture diagram crosswalk

| Diagram nodes | What they establish for the app release | Evidence or owner |
|---|---|---|
| **Browser or mobile → LiveKit media gateway** | The React client obtains a room token from its server and uses one LiveKit room per call. WebRTC carries the microphone and reply audio over direct ICE or TURN/TLS. | The manual app path and single-host route comparison passed. Layer 1 owns physical-device, weak-link, and recovery checks. [Diagram media lane](../voice-agent-architecture.html#components) · [E009](TEST-EVIDENCE.md#e009--india-browser-direct-and-turntls-comparison) · [E010](TEST-EVIDENCE.md#e010--react-call-console-and-manual-audio) |
| **Audio front end → Call runtime + playback gate** | Browser capture processing and transport deliver speech to the runtime. The runtime identifies turns and interruptions. Its clear command must stop old audio at the browser, even when a track is replaced or packets are delayed. | Layers 1 and 2 share this acceptance case. Layer 1 measures the audible stop and track recovery. Layer 2 identifies which reply may play. [Layer 2 interaction gate](02-call-runtime-and-voice-engines.md#app-calling-under-interference) |
| **Streaming cascade · baseline**, **Controlled speech** | ASR, the hosted LLM, and streaming TTS form a separate failure path. Short, approved fallback audio is the planned response when a provider misses its deadline. | Layer 2 owns live provider, interruption, and fallback tests. The current worker publishes metrics and logs provider errors. The documented stage deadlines and prepared fallback still need an end-to-end test and implementation where absent. [Layer 2 interaction gate](02-call-runtime-and-voice-engines.md#app-calling-under-interference) |
| **Revisioned call context**, **Workflow policy**, **Tool gateway** | Confirmations and operations must stay attached to the latest caller turn through a correction or reconnect. | Layer 3 owns verified state and action correctness for the selected workflow. [Workflow and actions](03-shared-context-workflow-and-actions.md) |
| **Identity and data policy**, **Call trace and audio timeline**, **Operator studio**, **Release management** | Production needs authenticated room access, traces that survive restarts, independent checks for silent or one-way calls, and a verified rollback. | The staging console has role codes and bounded in-memory traces. Layer 4 owns production access, detection, and release operations. [Layer 4 app release controls](04-security-observability-and-release.md#app-calling-release-controls) |

## App-calling production readiness

| Gate | Exercise it in the actual React Call flow | Required receiver or operator evidence |
|---|---|---|
| **Weak connection at call setup** | Start on clean direct WebRTC, forced TURN/TLS, and representative constrained broadband and mobile links. Add bandwidth caps, latency, jitter, packet loss, and burst loss at the WebRTC path. Use HTTP throttling separately for the page and token request. | Record tap to room join, mic publication, and first decoded audio separately. Confirm the selected ICE pair and markers in both directions. Count stalled, silent, and one-way attempts as failures even if the room connected. |
| **Outage and handoff mid-call** | Drop the link while the caller is speaking and again while the agent is speaking. Test a short interruption, Wi-Fi-to-mobile handoff, and a full reconnect. | Time from the break to verified two-way audio. After recovery there is one current track per direction, the previous reply stays silent, and the next turn works. When recovery fails, the caller gets a clear failure state and can retry or end the call. |
| **Acoustic and device interference** | Use physical iOS Safari and Android Chrome with speakerphone, headphones, background noise, and device changes. Test mic permission denial and muted or unavailable devices. Speak quietly, use pauses and short corrections, and overlap the agent on purpose. | Verify effective mic settings, speech onset, intelligibility, and echo at the receiver. An echo cancellation flag confirms the requested feature was enabled. Measure whether leaked agent audio or noise actually causes false turns and whether genuine interruption stops playback. |
| **Media queue and overload** | Exercise a slow consumer, jitter bursts, and room churn at expected peak load and above it. Clear playback and end calls during the load run. | Report queue high-water mark, drops, audible cutoff, room isolation, and room or worker cleanup. Check the app outcome when the room-close request fails or a browser disappears. |
| **Release operations** | Verify staging HTTPS, production identity and room isolation, durable traces, independent active audio checks, worker and media failure, draining, and rollback. | A failed or one-way call triggers an alert and leaves enough evidence to diagnose it. Operators can roll back new calls and confirm active calls finish or fail cleanly. [Layer 4 app release controls](04-security-observability-and-release.md#app-calling-release-controls) |

Use the deterministic responder first to qualify transport without provider variability. Repeat the failed and representative cases with the hosted cascade to qualify the complete app. Record route, device, impairment settings, build, sample count, p50, p95, and failure counts. Provisional budgets and the launch load profile are set in [Launch exit criteria](#launch-exit-criteria). Confirm them against staging data. Keep the **500 ms p95 last spoken word to first useful audio** target for the complete agent call. The single-host marker comparison of 310 ms direct and 350 ms relayed at p95 measures a different interval. [Measured baseline](TEST-EVIDENCE.md#e009--india-browser-direct-and-turntls-comparison)

## Launch exit criteria

Planning for Layer 1 production acceptance closed on 2026-11-30. The plan does not make the layer production-ready by itself. Readiness is what the evidence shows when these gates run on the pinned launch build and route, and it has to be kept after launch. [D018](DECISIONS.md#d018--layer-1-launch-exit-criteria) · [D019](DECISIONS.md#d019--responsive-web-on-livekit-cloud-india)

**Device scope.** Responsive web on desktop browsers, iOS Safari, and Android Chrome. The launch call is a foreground call that the caller starts. Test an incoming phone call, brief backgrounding, and headset or Bluetooth route changes. Returning to the page restores audio or offers **Tap to resume**, which is part of the iOS flow. Lock-screen continuity and the system call UI wait for a native app.

**Media platform.** Use LiveKit Cloud's India endpoint for production and acceptance, and self-hosted LiveKit for the lab. Verify the production project's quotas and contracted SLA. Budget at least 100 connected participants for 50 active calls and at least 200 for the 100-call burst, before operators and probes. Test quota exhaustion, reconnect, and what callers see during an outage. The pinned India region has one location and no automatic failover outside pinned regions, so any cross-region fallback is a separate explicit decision. [LiveKit quotas](https://docs.livekit.io/deploy/admin/quotas-and-limits/) · [Regional endpoints](https://docs.livekit.io/deploy/admin/regions/endpoints/) · [Region pinning](https://docs.livekit.io/deploy/admin/regions/region-pinning/)

| Gate | Provisional release criterion on the supported device and network profiles |
|---|---|
| **Call setup** | At least 99.5% of valid attempts establish verified two-way audio within 5 s of tapping **Call**, with mic permission already granted. Report first-time permission and restrictive networks separately. |
| **One-way audio** | At most 0.1% of connected calls, verified at both receivers. A connected room alone does not count. Report the sample count with the rate. |
| **Recovery** | At most 3 s p95 for Wi-Fi-to-mobile handoff and 5 s p95 for full rejoin, measured from the last good audio before the break to verified audio in both directions. Failed recoveries count as misses. **Retry** or **End call** appears by 10 s. |
| **Playback clear to silence** | At most 150 ms p95 from the runtime issuing the clear to the old reply becoming inaudible at the caller. A late chunk from that reply stays silent. |
| **Media latency** | 200 ms p95 combined for the two steady-state legs, planned as 100 ms up and 100 ms back. It includes mic capture and processing, both network legs, receive buffering, and playout. ASR, turn detection, LLM, and TTS are tracked separately in Layer 2. |
| **Load** | Ramp through 10, 25, and 50 simultaneous two-way calls, hold 50 for 30 minutes, then burst to 100. Check audio delivery, room isolation, playback clears, and cleanup throughout. |

**Sample sizes.** With zero failures, about 600 setup attempts and 3,000 connected calls support the 99.5% and 0.1% bounds at 95% confidence, assuming independent trials. Automate both counts. Report clean direct, TURN, impaired, and restrictive-network results separately so a healthy aggregate cannot hide a failing route.

**Measuring the media budget.** The E009 marker round trips of 310 ms direct and 350 ms TURN at p95 included buffering and tone detection at both receivers. They establish what the fixture observed, not how much of the caller-to-agent-to-caller interval belongs to Layer 1. Measure on physical devices with an acoustic loopback, including a lower-end Android phone. Cross-check with per-stage stats (network RTT, jitter-buffer delay, and playout delay) and a zero-processing echo responder whose fixture overhead is measured locally.

**Known launch risk.** The device-inclusive 200 ms budget may miss on lower-end Android, where audio output buffering alone can take much of a 100 ms leg. If it misses, measure the full acoustic turn before changing either layer's budget. A Layer 1 miss consumes time the cascade needs to meet 500 ms. Test playback clear-to-silence on the same Android baseline.

**Gaps to close against these criteria.**

- The lab watchdog ends a lost call after about 20 s ([D017](DECISIONS.md#d017--watch-for-dead-air-in-the-app)). The 10 s **Retry** or **End call** state requires a shorter threshold, qualified on mobile links.
- Production access uses short-lived, room-scoped tokens from the signed-in app identity. Reject cross-room joins and rate-limit the token endpoint.
- Restrictive networks need TURN over TLS and TCP on port 443 proven from outside the staging network, including UDP-blocked and carrier-grade NAT mobile networks. The UDP-then-relay fallback may threaten the 5 s setup target there.
- Production needs a live one-way-audio check, for example the client publishing while the agent hears no audio energy for several seconds. It alerts with a trace slice.
- The Emergency view ([D026](DECISIONS.md#d026--emergencies-bypass-the-agent)) is not built. The ported Studio caller page shows a hazard screen only after the agent detects an emergency, so it depends on media, ASR, and the agent ([E017](TEST-EVIDENCE.md#e017--prototype-review-of-nammakural-studio)).
- SDK, LiveKit, and browser upgrades rerun the deterministic gates. Active probes run in production. The load gates rerun when a traffic forecast (peak calls starting per minute × average call duration, plus burst headroom) replaces the provisional 50 calls.

## Next steps for app calling

1. **Run the India browser comparison.** The fixture uses a fresh room, short-lived participant tokens, and the standalone responder for each call. It checks both receiver markers and the selected ICE path for active audio in each direction. The forced relay case requires relay-only policy and TURN/TLS evidence from browser stats. The initial comparison passed 20 pairs through LiveKit Cloud's India realtime endpoint. [Runbook](runtime/README.md#browser-comparison-on-staging) · [E009](TEST-EVIDENCE.md#e009--india-browser-direct-and-turntls-comparison)
2. **Measure the route cost.** Use the browser audio clock for marker round-trip time. Report join to first reply marker and failures by route with sample count, p50, and p95. Report paired relay-minus-direct marker time. Use the initial single-host comparison as a baseline and the representative network runs to set the app's media budget.
3. **Exercise Indian access networks and devices.** Repeat on representative mobile data and broadband, with supported desktop and mobile browsers. During active audio, switch Wi-Fi to mobile data and test the case that requires a full rejoin. Measure time to restored two-way audio. Verify one current track per direction, no stale audio after rejoin, mic permission and device changes, and acoustic echo on supported speakerphones. Include controlled loss and jitter for repeatable regression runs. The local impair gate now covers a caller-only link drop, a lost link, and pinned bandwidth, jitter, and burst-loss profiles from the React Call button, with the console's dead-air watchdog. Forced TURN/TLS and handoff remain. [E012](TEST-EVIDENCE.md#e012--react-call-media-watchdog) · [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss)
4. **Qualify load and operations.** Use the provisional 50-call launch capacity and 100-call burst from [Launch exit criteria](#launch-exit-criteria). Test room isolation, bounded playback queues, playback clear to audible stop, failure alerts, draining, and rollback under the expected direct and relayed mix. Use the measured baseline to set media acceptance budgets.
5. **Run the end-to-end agent through the React Call control.** The manual two-browser path already covers room access, audio, controls, trace export, and hang-up. Exercise spoken input, audible hosted responses, interruption, and the selected workflow's outcome in staging. Run deterministic cases on changes and hosted-provider calls before launch. Measure last spoken word to first useful audio at the browser, with a target under 500 ms at p95, and correlate that result with Layer 2 stage timings. [React test evidence](TEST-EVIDENCE.md#e010--react-call-console-and-manual-audio) · [Layer 2 test plan](02-call-runtime-and-voice-engines.md#first-test-and-merge-gate)

## Local verification

Run `./scripts/run-lab.ps1 -Gate layer1` from the runtime directory. The original six-case run covered two-way SDK WebRTC, a real Chromium browser with decoded audio in both directions, one-way audio detection, audio recovery after track replacement, four simultaneous rooms carrying distinct audio markers, and SIP/RTP loopback with DTMF and hang-up propagation.

```text
6 passed, 2 deselected in 11.33s
```

This is a local regression gate. It exercises track replacement, while ICE recovery and relay selection remain staging cases. Four simultaneous calls check isolation. Establish production capacity against the planned traffic and run the other staging gates before launch.

The joint media run added a standalone SDK caller and responder case. Both receivers detected their expected marker. The final run passed all nine tests, including two Layer 2 regressions. See [E006](TEST-EVIDENCE.md#e006--standalone-media-probe-and-local-regression).

`./scripts/run-lab.ps1 -Gate impair` adds caller-only media faults behind the React Call button. An 8 s outage recovers with two-way audio in 320–450 ms after the link returns, and one track per direction remains. With the watchdog, the caller sees **Reconnecting audio** within 3.4 s, and a link that never returns ends the call with a retry message after about 20 s. Before the watchdog, the UI showed **Connected** over 17–45+ s of dead air. One of 24 earlier link-drop runs replayed a 100 ms burst of the previous reply after recovery. It has not recurred since, and its cause is unconfirmed. See [E011](TEST-EVIDENCE.md#e011--react-call-link-drop-before-the-watchdog) and [E012](TEST-EVIDENCE.md#e012--react-call-media-watchdog).

The same gate shapes the caller's media in both directions with pinned `netem` profiles and splits each round trip into legs. Under 60 ± 40 ms jitter, round trips took 260–610 ms. Under about 4.9% burst loss, they took 90–170 ms until the caller-to-agent leg rose to about 0.9 s on later exchanges. At a 64 kbit/s cap, the agent-to-caller leg settled at 1.16–1.21 s. The [exit criteria](#launch-exit-criteria) give both media legs one shared 200 ms p95 budget. Jitter and the 64 kbit/s cap miss it on every shaped exchange, and burst loss misses it once the delay rises. These figures include marker detection at each receiver, so they bound the media legs from above rather than splitting the budget. See [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss).

The [studio port](DECISIONS.md#d035--reuse-the-nammakural-studio-code) moved the probe and the console server to `runtime/src/voice_runtime/media/` with no logic change, and the default gate passed afterward ([E016](TEST-EVIDENCE.md#e016--studio-code-port-verification)). Two Layer 1 items are open from the port. `media/console.py` imports the trace filter from `studio_platform/console_trace.py`, a Layer 1 to Layer 4 dependency that ends when Studio auth replaces the console's access-code handlers. The Studio UI vendors livekit-client 2.15.8, while the console uses 2.25.0. Converge on one client in the redesign.
