---
id: voice-agent.layer-04-governance
version: 2
content_sha256: 69f2f39fe11e2f6f381af993f7c6093537f2098596a925ff00e713004a6c0973
type: layer
title: Layer 4 — Security, observability and release
description: Identity, data handling, traces, operator studio, and release gates.
sections:
  security-and-privacy: Caller identity, authorization, abuse, data retention, and launch obligations.
  observability-and-operator-studio: Call timeline, metrics, replay, and operator controls.
  testing-and-release: Synthetic callers, immutable releases, canary, and rollback.
  app-calling-release-controls: Production access, durable trace, health alerts, and recovery checks for the app release.
---

# Layer 4 — Security, observability and release

[Notebook home](README.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 3](03-shared-context-workflow-and-actions.md)

**Status** — The staging React console has role-scoped manual controls, live media diagnostics, and call trace export. Production identity, durable telemetry, alerting, and release operations remain open.

## Security and privacy

Verify caller identity, authorize the requested action, and confirm its exact values as separate checks. Use call-scoped identity results and enforce tenant, account, and tool permissions at execution. Scope service credentials and browser access. Apply calling limits, opt-outs, transfer restrictions, and audited emergency controls.

Map what crosses provider boundaries. STT receives audio, the hosted LLM receives scoped context, and TTS receives reply text. Set access and retention separately for recordings, transcripts, typed state, and audit events. Determine disclosure, consent, recording, outbound calling, deletion, and data residency obligations for the launch markets and use cases.

## Observability and operator studio

Connect media, STT, validation, model, tools, TTS, and playback events by call and turn IDs. Record the release and effective model, the context revision, and the timing and outcome of each step. Export telemetry off the audio path.

The studio should expose live health, an audio-aligned call debugger, a replay workspace, release diffs, and an audit history. Track p50, p95, p99 and deadline misses by channel, turn type, and relevant language or accent. Separate first useful audio from substantive answers and report task success and wrong or duplicate actions.

## Testing and release

```text
Draft → validate → replay → review → canary → promote or roll back
```

Use deterministic replays for regressions and adaptive synthetic callers for exploration. Capture failing audio, trace, seed, and tool responses as redacted fixtures. Run against sandbox or recorded tool results. Compare baseline and candidate on the same calls, including a holdout set.

Pin runtime, providers, prompts, flows, vocabulary, tool contracts, and policies to an immutable release per call. Track event schema versions independently. Route new calls back to the prior release on rollback. Keep audited emergency controls available to disable sensitive actions on active calls and reconcile writes already submitted.

## App-calling release controls

1. **Verify production access.** Use the app's user identity and operator authorization to issue short-lived room grants. Exercise expired grants, cross-room and cross-tenant access attempts, and permission to end a room. The staging console uses separate shared role codes and demonstrates scoped access on one server.
2. **Retain a usable call trace.** Bring browser, room, and worker timings together by call and turn. Keep authorized traces available through a process restart and across replicas. Record route, device class, release, provider stage, and outcome. The current console stores a bounded history in process memory with a one-hour window. Test collection failure while audio continues, then verify loss and trace gaps are visible to operators.
3. **Detect bad calls independently.** Run an active WebRTC probe that checks decoded audio in both directions. Alert on failed setup, connected-but-silent rooms, one-way audio, unrecovered reconnects, provider stalls, and overloaded rooms. Establish thresholds on the release build with the Layer 1 and Layer 2 test matrix.
4. **Rehearse release failure.** At expected peak traffic, stop a worker, exercise a media failure, and roll back new calls to the previous version. Verify active calls drain or fail clearly, abandoned rooms are reclaimed, and the operator can identify the release and failure cause from the trace.

Use these controls with the [Layer 1 production readiness matrix](01-media-and-audio-front-end.md#app-calling-production-readiness) and the [Layer 2 interference tests](02-call-runtime-and-voice-engines.md#app-calling-under-interference). The public app release requires evidence from all applicable gates.
