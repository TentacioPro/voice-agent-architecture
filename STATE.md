---
id: voice-agent.state
version: 9
content_sha256: cdbd82aab8a8b043827f137f1fc8dc50e6fb6be8bc8034ddee2dbc4c7786c897
type: checkpoint
title: Current state
description: Active scope and the first open gate for the next session.
active_scope: Layer 1 acceptance for the India app-calling launch
checkpoint: App calling is ready for controlled staging. Layer 1 production acceptance and hosted-agent reliability are open.
read_first: where-to-resume
sections:
  where-to-resume: Latest result, staging gates, blockers, and next action.
  open-choices: Launch workflow, language, carrier, provider, and operating choices.
  other-layers: Implementation and verification status outside the active scope.
  constraints-to-carry-forward: User directions that still apply.
---

# Current state

[Notebook home](README.md) · [Decisions](DECISIONS.md) · [Test evidence](TEST-EVIDENCE.md)

**Last updated** — 2026-11-30. **Active scope** — Layer 1 acceptance for the India app-calling launch.

## Where to resume

The React console is ready for controlled staging. The manual path passed in the local lab and through the India Cloud endpoint, including forced TURN/TLS. The first open Layer 1 gate is a paired clean and impaired WebRTC run through the actual React Call flow and deterministic responder. Exercise link loss during active audio and verify the next turn, then repeat the device and acoustic cases on physical iOS Safari and Android Chrome behind staging HTTPS. Repeat the combined fault cases with the hosted ASR, LLM, and TTS cascade when provider credentials are available. [Architecture crosswalk](01-media-and-audio-front-end.md#architecture-diagram-crosswalk) · [Readiness matrix](01-media-and-audio-front-end.md#app-calling-production-readiness)

The notebook checkpoint now includes the portable project-notebook skill. Resume from this file's YAML header and keep using the voice-agent notebook's existing version checker. See [D012](DECISIONS.md#d012--use-the-installed-skill-with-the-existing-notebook) and [E005](TEST-EVIDENCE.md#e005--notebook-tooling-verification).

| Step | Status |
|---|---|
| Local browser, WebRTC, and SIP regression gate | The latest joint media run passed nine cases, including the standalone probe and two Layer 2 regressions. The four-room case timed out on the preceding run and passed on rerun. See [E006](TEST-EVIDENCE.md#e006--standalone-media-probe-and-local-regression). |
| Cloud media smoke test | Passed through the India realtime endpoint from a single test host. Both SDK receivers decoded their expected markers. See [E007](TEST-EVIDENCE.md#e007--india-livekit-cloud-smoke-test). |
| Cloud SIP loopback | Passed through the India SIP endpoint with an authenticated test trunk. Verified two-way RTP, DTMF, and far-leg hang-up. See [E008](TEST-EVIDENCE.md#e008--india-livekit-cloud-sip-loopback). |
| India browser direct and TURN/TLS | Passed on one Windows host with no failures across 20 pairs. Marker round-trip p95 was 310 ms direct and 350 ms relayed. See [E009](TEST-EVIDENCE.md#e009--india-browser-direct-and-turntls-comparison). |
| Network and device acceptance | Pending. Exercise controlled bandwidth, loss and jitter, Wi-Fi-to-mobile handoff, full rejoin, and physical microphone and speakerphone behavior. |
| Phone release acceptance | Provider/PSTN call testing is paused. Carrier qualification belongs to the later phone release. See [D015](DECISIONS.md#d015--pause-provider-call-testing). |
| Capacity and operations | Pending. Establish expected peak concurrency, measure media-specific budgets, and test queue bounds, production room access, durable traces, alerts, draining, and rollback. |
| End-to-end app call | Manual browser audio, controls, trace export, and hang-up passed. Hosted turn-taking, interruption, ASR/LLM/TTS failure handling, the launch workflow, and 500 ms p95 caller-side timing are open. See [E010](TEST-EVIDENCE.md#e010--react-call-console-and-manual-audio). |

The pinned Python RTC SDK sends `track_unsubscribed` without necessarily ending the old stream iterator. Close that reader explicitly and validate audio on its replacement. See [E004](TEST-EVIDENCE.md#e004--track-unsubscribe-and-reader-lifetime).

## Open choices

The rollout targets India first and the US later. The launch workflow, first language pair, expected peak call count, final transport budgets, staging carrier, and production speech providers remain open. Tamil–English, appointments, and the current cascade vendors were used as examples or baseline candidates. See [D013](DECISIONS.md#d013--india-first-with-us-expansion).

## Other layers

| Layer | State |
|---|---|
| [Layer 2](02-call-runtime-and-voice-engines.md) | Earlier work left a hosted-cascade worker and lab coverage for controlled playback and a spoken correction with scripted STT. Hosted provider calls, end-to-end latency, semantic backchannel behavior, the speech-native challenger, and the booking fixture remain unverified or unimplemented as described in the layer file. The current work stays on Layer 1. |
| [Layer 3](03-shared-context-workflow-and-actions.md) | Design only. The typed context service, workflow authorization, and durable tool ledger are still open implementation work. |
| [Layer 4](04-security-observability-and-release.md) | The staging console has role access codes, media diagnostics, and bounded in-memory trace export. Production identity, durable telemetry, alerting, canary, and rollback remain open. |

## Constraints to carry forward

- Treat this as a standalone project. The user excluded NammaKural and NammaKural Studio.
- Reuse open-source infrastructure and upstream code. Use hosted LLMs. The Deepgram, OpenAI, and Cartesia adapters in the worker are a baseline selection awaiting live qualification.
- Use real audio and receiver-side assertions. State which path ran and what remains open. The 500 ms p95 whole-agent target is distinct from any local playback sample and from media-only production budgets.
- Keep one Markdown document per layer. For the user's update command, follow [Update md file system](README.md#update-md-file-system) and apply the session's new material to the existing notebook.
