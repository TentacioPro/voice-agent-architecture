---
id: voice-agent.decisions
version: 5
content_sha256: f677261d2387a4874a2fa367bd10dd8d7431f34d4330311e9e282dbdf75008c9
type: decision-log
title: Decision log
description: Numbered user directions, design choices, and implementation choices.
sections:
  d001--standalone-scope-and-no-local-llm: Standalone boundary and hosted LLM requirement.
  d002--focus-on-layer-1-before-advancing-layer-2: Layer 1 production readiness is the active gate.
  d003--use-livekit-for-media-transport: Media stack selection.
  d004--keep-two-voice-engines-behind-one-playback-boundary: Cascade and speech-native comparison.
  d005--use-revisioned-typed-state-and-confirm-exact-actions: Context and action correctness.
  d006--convert-the-500-ms-ambition-into-measurable-deadlines: Responsiveness target and what it measures.
  d007--use-receiver-side-tests-and-release-pinned-evidence: Real audio, regression fixtures, and release evidence.
  d008--treat-provider-choices-as-candidates: Baseline vendors and options still open.
  d009--keep-a-fixed-notebook-across-sessions: Update the existing notebook in place.
  d010--read-yaml-headers-before-document-bodies: Route to relevant context by section.
  d011--give-every-document-a-stable-id-and-revision: Document identity and content integrity.
  d012--use-the-installed-skill-with-the-existing-notebook: Use the skill for handoff and keep the local version checker.
  d013--india-first-with-us-expansion: Initial India coverage, later US coverage, and a dummy Cloud project for the first smoke test.
  d014--ship-app-calling-first: App launch scope and separate phone release acceptance.
  d015--pause-provider-call-testing: Pause carrier and PSTN tests while qualifying app calls.
---

# Decision log

[Notebook home](README.md) · [Current state](STATE.md) · [Discussion notes](DISCUSSION.md)

Append new entries with a date. Keep prior entries when a later decision changes direction and cite the entry being revised.

## D001 — Standalone scope and no local LLM

**User direction** · 2026-11-30

Build a production-grade voice agent using open-source infrastructure and existing code where possible. Use a hosted LLM. Exclude NammaKural and NammaKural Studio. Keep the conversation concise and use the layer files to retain context.

## D002 — Focus on Layer 1 before advancing Layer 2

**User direction** · 2026-11-30

The active task is Layer 1 production readiness. An earlier shared lab run and a worker scaffold do not complete this gate. Establish staging evidence for media and telephony independently of Layer 2.

## D003 — Use LiveKit for media transport

**Working design and local implementation** · 2026-11-30

Reuse LiveKit Server, LiveKit SIP, and the browser and Python RTC SDKs. Browser and phone callers meet at the same media boundary through WebRTC and SIP/RTP respectively. Use one room per call. Reuse SDK track lifecycle and playback primitives. Keep timestamping, any resampling and filtering, bounded queues, and teardown at the media boundary. Carrier and production relay choices remain open. [Layer 1](01-media-and-audio-front-end.md)

## D004 — Keep two voice engines behind one playback boundary

**Working design** · 2026-11-30

Use streaming STT → hosted text LLM → streaming TTS as the baseline. Evaluate a hosted speech-to-speech engine as a challenger. Reuse the cascade transcript and run an STT sidecar on native calls. Both share runtime-owned turn commitment, playback, exact readbacks, typed state, and authorized actions. The challenger must prove control over automatic replies, interruption, and provider history before admission. [Layer 2](02-call-runtime-and-voice-engines.md)

## D005 — Use revisioned typed state and confirm exact actions

**Working design** · 2026-11-30

Stream recognition events into background extraction, normalization and validation. Prepare with partials and update state with finals. Preserve original evidence and distinguish missing, ambiguous, invalid, tentative, valid, and confirmed values where applicable. Bind confirmation and tool results to the current context revision. Handle interruption separately from side-effect reconciliation. [Layer 3](03-shared-context-workflow-and-actions.md)

## D006 — Convert the 500 ms ambition into measurable deadlines

**Working target** · 2026-11-30

The user asked for sub-500 ms responsiveness throughout the call. Use 500 ms p95 from last word to first useful audible response as the whole-agent target. Track substantive reply, barge-in stop, premature cutoffs, and external tool completion separately. Give dependencies their own deadlines and allow useful progress audio when work is pending. No unconditional deadline or measured p95 has been established. [Layer 2](02-call-runtime-and-voice-engines.md)

## D007 — Use receiver-side tests and release-pinned evidence

**User direction and working design** · 2026-11-30

Use real audio through browser and SIP, reproducible failure injection, and adaptive human-like synthetic callers. Promote discovered failures into regression fixtures. Use deterministic assertions for playback and side effects, with human or calibrated model review for naturalness. Pin releases per call, replay changes before canarying, and keep test evidence linked to the release and environment. [Layer 4](04-security-observability-and-release.md)

## D008 — Treat provider choices as candidates

**Implementation choice** · 2026-11-30

The standalone worker uses Deepgram STT, an OpenAI hosted text LLM, Cartesia TTS, and local Silero for speech activity. The LLM remains hosted. Keep adapters vendor-neutral. The provider combination, actual model and voice IDs, language coverage, and speech-native candidate require evaluation. Local builds used lockfiles and pinned images. [Runtime](runtime/README.md)

## D009 — Keep a fixed notebook across sessions

**User direction** · 2026-11-30

“Update md file system” means reconcile the existing notebook with the current conversation and update the files that own the new information. Keep the same files across sessions. Follow the [update workflow](README.md#update-md-file-system).

## D010 — Read YAML headers before document bodies

**User direction** · 2026-11-30

Keep an OKF-style YAML header in each existing Markdown file. Start with the headers and use the section anchors to retrieve the context needed for the current request. Preserve the fixed notebook from D009. [Selective reading workflow](README.md#read-only-the-context-you-need)

## D011 — Give every document a stable ID and revision

**User direction** · 2026-11-30

Give existing and future notebook Markdown files stable IDs and versions. Use a SHA-256 fingerprint to detect edits and a repeatable check to keep revisions consistent. [Document versioning workflow](README.md#document-identity-and-versioning)

## D012 — Use the installed skill with the existing notebook

**Implementation choice** · 2026-11-30

The portable `$project-notebook` skill was created and installed for greenfield setup and scoped brownfield backfill. In this project it follows the fixed notebook layout, header-first retrieval, and local version checker. The [voice-agent workflow](README.md#update-md-file-system) remains the entry point for saving state.

## D013 — India first with US expansion

**User direction** · 2026-11-30

Target pan-India coverage first, with US coverage planned later. Use the authenticated dummy LiveKit Cloud project for the first India media smoke test. The dummy project name is incidental to the test. [Smoke test evidence](TEST-EVIDENCE.md#e007--india-livekit-cloud-smoke-test)

## D014 — Ship app calling first

**Launch scope** · 2026-11-30

Ship browser and mobile calling over WebRTC first. Keep SIP support and its regression coverage. Real-carrier PSTN acceptance gates the phone release. Start the app's relay tests with LiveKit Cloud TURN. Revisit the relay provider if the measurements warrant it. Keep the 500 ms p95 target for the complete audible agent response and use transport measurements to set the Layer 1 budget. [Layer 1 next steps](01-media-and-audio-front-end.md#next-steps-for-app-calling)

## D015 — Pause provider call testing

**User direction** · 2026-11-30

Pause Twilio and carrier/PSTN call tests. Continue app-calling qualification over WebRTC and TURN. Production app access will use room tokens and the signed-in user's app identity. [Layer 1 readiness matrix](01-media-and-audio-front-end.md#app-calling-production-readiness)
