---
id: voice-agent.layer-04-governance
version: 6
content_sha256: 044af2798a1fe9f8564f9f98b093094247c19db0ca7a6e45a89b17c313c20ea9
type: layer
title: Layer 4 — Security, observability and release
description: Identity, data handling, traces, operator studio, the agent platform, and release gates.
sections:
  security-and-privacy: Caller identity, authorization, abuse, data retention, and launch obligations.
  observability-and-operator-studio: Call timeline, metrics, replay, and operator controls.
  testing-and-release: Synthetic callers, immutable releases, canary, and rollback.
  app-calling-release-controls: Production access, durable trace, health alerts, and recovery checks for the app release.
  agent-platform-and-studio: Versioned agent configuration, ownership split, Studio views, publish checks, and platform acceptance.
  roles-and-publishing: Creator, Publisher, Reviewer, and Operations permissions, separated publishing, and rollback as the only emergency lever.
  data-retention-and-recording: Recording default, pilot audio, replay window, and separate retention per data class.
  alerting: Paging conditions, missed-emergency detection, and tracked quality signals.
  canary-and-rollback: One release axis at a time, pinned versions, and pilot cohorts.
  security-baseline: Secrets, storage, provider terms, audit logs, launch reviews, and the breach runbook.
  combined-acceptance-gate: Cross-layer checks for emergency, filing guard, receipts, consent, and pinned canaries.
---

# Layer 4 — Security, observability and release

[Notebook home](NOTEBOOK.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 3](03-shared-context-workflow-and-actions.md)

**Status** — The staging React console has role-scoped manual controls, live media diagnostics, and call trace export. The agent platform, Studio, roles, retention, alerting, canary, and security baseline were planned on 2026-11-30. Production identity, durable telemetry, alerting, Studio, and release operations remain open implementation work. The [studio port](DECISIONS.md#d035--reuse-the-nammakural-studio-code) added the prototype's Studio API and UI, unverified.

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

## Agent platform and Studio

The product is an agent platform. [D023](DECISIONS.md#d023--build-a-versioned-agent-platform) · [ElevenLabs agent versioning](https://elevenlabs.io/docs/eleven-agents/operate/versioning)

- **Versioned configuration.** Creators define the prompt, greeting, voice, languages, approved model preset, interruption preset, knowledge sources, workflow, complaint schemas, and allowed tools. Each new call pins a published agent version and a runtime release. This extends the diagram's **Immutable release** box.
- **Creators are internal at launch.** Knowledge, tools, credentials, and traces are scoped per agent from day one. External customer access, billing, and customer-facing abuse controls follow later.
- **Ownership split.** Layer 4 owns Studio, authoring permissions, versioning, publish gates, and rollback. Layer 2 resolves and pins the published configuration at call start, then enforces deadlines and playback rules. Layer 3 owns retrieval scope, workflows, tool authorization, and action correctness. Layer 1 carries audio and exposes media events under the same call ID.
- **Studio.** It opens on an agent snapshot showing the published version, the pinned runtime release, enabled languages, complaint schemas, source freshness, allowed tools, and the latest test results. Each feature has a short in-app guide with its default, when to change it, and the Configure → Test → Publish steps. Studio exposes retrieval limits and freshness, language and voice presets, required fields, routing rules, and fallback behavior, and previews a sample grievance and its trace before publishing. It also holds the reviewer queue and the knowledge sources.
- **Operations view.** Show call health, the two pinned versions, and the reason an alert fired, with short in-app steps for replay, incident review, and rollback.
- **Publish check.** Every publish validates approved voices, models, interruption presets, languages, tool permissions, and prompt size, and runs that agent's deterministic fixtures. A hosted latency and quality run is required when a change can affect timing or behavior, including knowledge and connector changes. Record evidence against the runtime release and agent version pair.
- **Platform acceptance.** Create two distinct agents from configuration with different prompts, voices, and workflow permissions, and run them on the same worker deployment. Publish a change to one agent, then verify that its new calls pick it up and both agents' active calls keep their pinned settings. Also test agent rollback, rejection of unapproved tools or voices, cross-agent access denial, and rejection of a deliberately slow configuration.
- **Ported Studio, open items.** The prototype's Studio API is in `runtime/src/voice_runtime/studio_platform/` and its UI in `runtime/studio/`. Publishing is blocked, because the publish check requires eval suites that were not ported. `scripts/studio/init_env.py` writes `runtime/.env`, the file the console and worker settings use, and replaces it with `--force`. The Studio caller token allows data publishing from any source, while the console's allows only the microphone. Importing the API creates its SQLite database at a path relative to the working directory. One tool detail string still names `runtime/knowledge/helplines.json`. Studio and the console mint LiveKit tokens separately. Unverified: the API's routes beyond five static and config routes, the evals runner, and the Studio UI in a browser ([E016](TEST-EVIDENCE.md#e016--studio-code-port-verification)).

## Roles and publishing

Internal users sign in through organization SSO using OIDC with MFA. [D029](DECISIONS.md#d029--studio-roles-and-separated-publishing)

| Role | Permission |
|---|---|
| **Creator** | Drafts and tests agent versions. |
| **Publisher** | Approves and publishes the exact version that passed evaluation. The API prevents anyone who authored or edited that revision from publishing it, even if they also hold Publisher permissions. A subsequent edit requires fresh approval. |
| **Reviewer** | Reviews assigned civic grievance drafts. Access to personal data and corrections is logged. Approved, redacted corrections become regression fixtures. |
| **Operations** | Manages canaries, incidents, and rollback to previously approved versions. |

Rollback is the only emergency lever. Operations can restore the last known-good approved version and must log who rolled it back, why, and which versions were involved. An urgent fix still needs a Publisher who did not edit it.

## Data retention and recording

[D030](DECISIONS.md#d030--retention-recording-and-replay)

- Raw call recording is off by default. Replay defaults to redacted traces and transcripts. Repeatable media diagnostics use synthetic audio.
- Recording is allowed only for opted-in pilot calls, with separate consent and access audited by reviewer role. The proposed maximum for pilot audio is 7 days, subject to the privacy review. It is stored and expired separately from drafts and audit logs. Declined consent produces no audio artifact.
- The proposed redacted replay window is 30 days, with the source revisions needed to reconstruct it.
- Raw uploads, drafts, voice, and transcripts each get separate access, retention, and deletion rules, approved before launch. Drafts and attachments are stored separately from diagnostics.

## Alerting

- **Page** on confirmed missed emergency responses, unauthorized data exposure, or false filing confirmations.
- **Missed emergencies** are not observable live. Run an offline classifier on redacted transcripts and let reviewers flag misses. Suspected misses go to urgent review, and confirmed misses page the on-call owner.
- **Track** draft-save failures, unresolved routing, OCR quality, provider stalls, and one-way audio by language and release.

## Canary and rollback

[D031](DECISIONS.md#d031--canary-alerting-and-security-baseline)

Change one axis at a time and start with an approved pilot cohort. Pin both the runtime release and the agent version at call start and show them in the Studio snapshot. During a runtime canary, freeze the agent version for that cohort. During an agent-version canary, hold the runtime release fixed. Creators can keep editing and publishing outside the cohort. Rollback changes the assignment for new calls, and active calls keep their pinned versions. Roll back new calls on a safety regression.

## Security baseline

- Per-agent secrets and encrypted storage in India.
- Verified zero-retention terms for the actual ASR, LLM, and TTS endpoints.
- Tamper-evident audit logs.
- Closure of launch-blocking findings from the penetration test and the privacy impact assessment.
- A breach runbook that tracks the applicable DPDP commencement dates and rehearses Rule 7: notice without delay, and detailed reporting to the Board within 72 hours of awareness, subject to an extension. [Official DPDP Rules](https://www.meity.gov.in/static/uploads/2025/11/53450e6e5dc0bfa85ebd78686cadad39.pdf)

## Combined acceptance gate

These checks extend the [Layer 3 combined fixture](03-shared-context-workflow-and-actions.md#acceptance-fixtures).

- Press **Emergency** while ASR is stalled. Existing playback stops, emergency guidance takes priority, and the dial action still works.
- Stream a false filing claim across chunks in each launch language profile. None of the claim reaches the speaker.
- A failed draft write produces no receipt.
- Declined recording consent produces no audio artifact.
- A concurrent publish cannot change the canary's pinned version.

**Open from the prototype review** ([E017](TEST-EVIDENCE.md#e017--prototype-review-of-nammakural-studio)): the ported public call endpoint rate-limits by client IP in an in-memory dict, and uvicorn trusts forwarded headers only from 127.0.0.1. Behind a tunnel or proxy, every caller would likely share one bucket of 5 calls per 10 minutes, and the dict only grows. Set the trusted proxy addresses and move the limit to a bounded store before any public link.
