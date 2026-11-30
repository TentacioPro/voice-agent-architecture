---
id: voice-agent.decisions
version: 27
content_sha256: e28b2b6d2d90e176a651c3e89253198eaa1234ba0e8483726f439e11b7e6f9b8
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
  d016--fault-only-the-callers-media-path-in-the-lab: Caller-only media faults from the React Call flow against the deterministic responder.
  d017--watch-for-dead-air-in-the-app: Console stall notice and clear end state ahead of SDK recovery.
  d018--layer-1-launch-exit-criteria: Numeric Layer 1 release gates, load profile, media budget, and sample sizes.
  d019--responsive-web-on-livekit-cloud-india: Mobile scope and the production media platform.
  d020--two-latency-gates-and-a-mumbai-cascade: 500 ms and 900 ms gates, honest acknowledgments, worker region, and provider routes.
  d021--ship-the-cascade-first: Speech-to-speech becomes a post-launch challenger.
  d022--interruption-stage-timeouts-and-failure-behavior: Barge-in timing, stage ceilings, fallback, voice stability, and repeated failure.
  d023--build-a-versioned-agent-platform: Agents as published configurations pinned per call, with internal creators at launch.
  d024--agent-knowledge-and-retrieval: Source modes, pinned and live knowledge, the bounded lookup, and pgvector.
  d025--tamil-nadu-civic-grievance-launch-workflow: Launch workflow, language profiles, routing, uploads, and draft saving.
  d026--emergencies-bypass-the-agent: Emergency button and prerecorded guidance independent of the voice pipeline.
  d027--caller-access-consent-and-honest-closing: Service identity, adult pilot, sign-in, consent, Aadhaar, and the closing receipt.
  d028--guard-filing-claims-before-speech: Clause-level guard and approved templates for closing and status turns.
  d029--studio-roles-and-separated-publishing: Four roles, publisher separation, and rollback as the only emergency lever.
  d030--retention-recording-and-replay: Recording default, pilot audio, replay window, and per-class retention.
  d031--canary-alerting-and-security-baseline: Single-axis canary, paging conditions, and launch security requirements.
  d032--review-codebase-health-after-each-layer-stage: The codebase-health skill and the pinned Python and console linters.
  d033--run-one-lab-at-a-time: The lab refuses to start while another session's stack is running.
  d034--pinned-shaping-profiles-and-in-order-replies: Fixed netem profiles on the caller's media and a hard in-order reply check.
  d035--reuse-the-nammakural-studio-code: Port the studio prototype into the layer packages, revising D001's exclusion.
  d036--pin-and-lint-exceptions-for-the-ported-code: Sarvam 1.9.0, locked pyyaml and pydantic, and the scoped ruff ignores.
  d037--flow-driven-conversational-turns: The flow decides what happens; the LLM words routine replies inside a per-turn contract.
  d038--sarvam-as-the-provider-baseline: Sarvam STT, LLM, and TTS replace the earlier vendor candidates for the Tamil launch.
  d039--tamil-nadu-research-data-as-layer-3-data: Provenance, review status, and which golden-case expectations carry over.
  d040--layer-order-cycle-and-completion-levels: Layer 3, 2, 4 order, the per-layer cycle, gate tiers, and built, lab-complete, and production-complete.
  d041--the-layer-3-state-api-and-the-rules-it-owns: GrievanceSession owns consent, revisions, confirmations, routing, and the emergency verdict.
  d042--layer-3-implementation-choices: Legacy mode, general review, the data crosswalk and overlay, and the prune.
  d043--conversation-level: Scripted, guided, or open wording; exact speech always templated.
  d044--engine-and-definition-split: A domain-neutral session engine with the civic workflow as a plug-in.
  d045--vocabulary-as-versioned-data: Per-profile vocabulary with paired checks and recall-first safety lists.
  d046--gated-improvement-loop: Failures and corrections become versioned candidates behind the publish gate.
  d047--audit-corrections-to-the-layer-3-seam: Emergency wording, consent, frozen seals, and the seam's shape.
  d048--open-dataset-vocabulary-pipeline: Offline candidate packs from LGD, Wikidata, Aksharantar, Dakshina, IndicVoices, and calls; amended for names, limits, gaps, size, collisions, and review.
  d049--lgd-routing-implementation-choices: Gazetteer first, which LGD kinds are place mentions, name matching, and when a route goes to review.
  d050--layer-2-turn-runner-plan-and-decisions: The approved Phase A turn contract and the decisions for Phase B.
  d051--layer-2-phase-b-approvals-and-speculative-understanding: Rate alarms, acknowledgements, template language, lab-only clips, and a proposal to read on the pause.
  d052--reviewed-joins-and-aksharantar-aliases: The owner's join review, open kind conflicts, Aksharantar licences, the contradiction rule, and the extraction cap.
  d053--district-file-alias-guard-and-locality-aliases: The Hosur correction, the alias guard and its audit, Tamil aliases for research localities, and rebuilding packs after a rebase.
---

# Decision log

[Notebook home](NOTEBOOK.md) · [Current state](STATE.md) · [Discussion notes](DISCUSSION.md)

Append new entries with a date. Keep prior entries when a later decision changes direction and cite the entry being revised.

## D001 — Standalone scope and no local LLM

**User direction** · 2026-11-30

Build a production-grade voice agent using open-source infrastructure and existing code where possible. Use a hosted LLM. Exclude NammaKural and NammaKural Studio. Keep the conversation concise and use the layer files to retain context.

Revised by [D035](#d035--reuse-the-nammakural-studio-code): the NammaKural Studio prototype's code is now reused.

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

“Update md file system” means reconcile the existing notebook with the current conversation and update the files that own the new information. Keep the same files across sessions. Follow the [update workflow](NOTEBOOK.md#update-md-file-system).

## D010 — Read YAML headers before document bodies

**User direction** · 2026-11-30

Keep an OKF-style YAML header in each existing Markdown file. Start with the headers and use the section anchors to retrieve the context needed for the current request. Preserve the fixed notebook from D009. [Selective reading workflow](NOTEBOOK.md#read-only-the-context-you-need)

## D011 — Give every document a stable ID and revision

**User direction** · 2026-11-30

Give existing and future notebook Markdown files stable IDs and versions. Use a SHA-256 fingerprint to detect edits and a repeatable check to keep revisions consistent. [Document versioning workflow](NOTEBOOK.md#document-identity-and-versioning)

## D012 — Use the installed skill with the existing notebook

**Implementation choice** · 2026-11-30

The portable `$project-notebook` skill was created and installed for greenfield setup and scoped brownfield backfill. In this project it follows the fixed notebook layout, header-first retrieval, and local version checker. The [voice-agent workflow](NOTEBOOK.md#update-md-file-system) remains the entry point for saving state.

## D013 — India first with US expansion

**User direction** · 2026-11-30

Target pan-India coverage first, with US coverage planned later. Use the authenticated dummy LiveKit Cloud project for the first India media smoke test. The dummy project name is incidental to the test. [Smoke test evidence](TEST-EVIDENCE.md#e007--india-livekit-cloud-smoke-test)

## D014 — Ship app calling first

**Launch scope** · 2026-11-30

Ship browser and mobile calling over WebRTC first. Keep SIP support and its regression coverage. Real-carrier PSTN acceptance gates the phone release. Start the app's relay tests with LiveKit Cloud TURN. Revisit the relay provider if the measurements warrant it. Keep the 500 ms p95 target for the complete audible agent response and use transport measurements to set the Layer 1 budget. [Layer 1 next steps](01-media-and-audio-front-end.md#next-steps-for-app-calling)

## D015 — Pause provider call testing

**User direction** · 2026-11-30

Pause Twilio and carrier/PSTN call tests. Continue app-calling qualification over WebRTC and TURN. Production app access will use room tokens and the signed-in user's app identity. [Layer 1 readiness matrix](01-media-and-audio-front-end.md#app-calling-production-readiness)

## D016 — Fault only the caller's media path in the lab

**Implementation choice** · 2026-11-30

Qualify outages from the React **Call** button against the existing deterministic responder. Apply faults to the media path, not to page load, token fetch, or signaling. In the lab, LiveKit uses a per-connection UDP range, so the fault sidecar can drop the caller's ports and leave the responder's ports untouched. It also holds new ICE flows in both directions and ICE/TCP for the length of the outage. The impair gate is an overlay. The default lab keeps its single UDP port. Bandwidth, jitter, burst loss, and forced TURN/TLS follow once the link-drop case is repeatable. [E011](TEST-EVIDENCE.md#e011--react-call-link-drop-before-the-watchdog) · [Runbook](runtime/README.md#media-path-impairment)

## D017 — Watch for dead air in the app

**User direction** · 2026-11-30

The console detects dead air itself instead of waiting for the SDK, which reconnects only after ICE fails, about 30 s in Chromium. The SDK still owns recovery. The watchdog reads inbound transport bytes every 500 ms once a remote audio track is subscribed. Those bytes include the SFU's RTCP and the agent's DTX packets. After 2.5 s without inbound bytes, the caller sees **Reconnecting audio**. After 20 s, the call ends with “The connection was lost. Check your network and call again.” and the **Call** button returns. Unexpected SDK disconnects show the same message. The thresholds are an implementation choice for the lab. Qualify them on representative mobile links before launch. [E012](TEST-EVIDENCE.md#e012--react-call-media-watchdog)

## D018 — Layer 1 launch exit criteria

**User direction** · 2026-11-30

Planning for Layer 1 production acceptance is closed. The provisional gates are at least 99.5% setup success to verified two-way audio within 5 s, at most 0.1% one-way audio, recovery within 3 s p95 for handoff and 5 s p95 for full rejoin with **Retry** or **End call** by 10 s, and at most 150 ms p95 from playback clear to silence. The two steady-state media legs share a 200 ms p95 budget that includes device capture and playout. Qualify 50 sustained calls and a 100-call burst until a traffic forecast replaces them. About 600 setup attempts and 3,000 connected calls with zero failures support the rate bounds at 95% confidence. Report routes separately. The E009 marker round trips included receiver buffering and detection, so they do not split the budget by leg. If lower-end Android misses the media budget, measure the full acoustic turn before changing either layer's budget. This revises the lab's 20 s lost-call threshold in [D017](#d017--watch-for-dead-air-in-the-app). [Launch exit criteria](01-media-and-audio-front-end.md#launch-exit-criteria)

## D019 — Responsive web on LiveKit Cloud India

**User direction** · 2026-11-30

Launch as responsive web on iOS Safari, Android Chrome, and desktop browsers, with a foreground call the caller starts. Test phone-call interruption, brief backgrounding, and audio route changes, and keep **Tap to resume** in the iOS flow. Lock-screen continuity waits for a native app. Use LiveKit Cloud's India endpoint for production and self-hosted LiveKit for the lab. Verify quotas and the contracted SLA, budget 100 and 200 connected participants for the sustained load and the burst, and test quota exhaustion and outage behavior. Cross-region fallback needs its own decision. This builds on [D003](#d003--use-livekit-for-media-transport) and [D014](#d014--ship-app-calling-first).

## D020 — Two latency gates and a Mumbai cascade

**User direction** · 2026-11-30

Measure 500 ms p95 from the caller's last word to the first useful audible response and 900 ms p95 to the start of the substantive answer on ordinary turns. An approved acknowledgment counts for the first gate only when it states what is actually happening and plays from a confirmed tool-start event. Generic fillers and listening sounds do not count. Plan on about 300 ms for the cascade until the media measurements return. Run the worker in LiveKit Cloud's `ap-south` agent region, prefer India endpoints, and keep the current vendors as candidates until each route passes latency and data-handling checks. This refines [D006](#d006--convert-the-500-ms-ambition-into-measurable-deadlines) and [D008](#d008--treat-provider-choices-as-candidates). [Layer 2 launch decisions](02-call-runtime-and-voice-engines.md#launch-decisions)

## D021 — Ship the cascade first

**User direction** · 2026-11-30

The streaming cascade is the launch engine. Hosted speech-to-speech is a post-launch challenger, compared on the same receiver-side tests for latency, interruption, exact readbacks, and tool correctness before agent creators can select it. This narrows [D004](#d004--keep-two-voice-engines-behind-one-playback-boundary) for launch.

## D022 — Interruption, stage timeouts and failure behavior

**User direction** · 2026-11-30

Target 200 ms p95 from genuine speech onset to the pause or clear command, and measure onset to audible stop directly. Pause early, resume for a backchannel when safe, and cancel for a correction. Stage timeouts of 300 ms for ASR finalization, 400 ms for the first speakable LLM phrase, and 200 ms for first TTS audio are safety ceilings. LLM fallback applies on the next turn at launch, after a prepared repair prompt. An audible reply keeps its voice. After two consecutive failed turns, hand off if configured or end gracefully.

## D023 — Build a versioned agent platform

**User direction** · 2026-11-30

Agents are versioned configurations created in an authenticated Studio. Each call pins a published agent version and a runtime release. Creators are internal at launch, and knowledge, tools, credentials, and traces are scoped per agent from day one. Every publish validates presets and runs the agent's deterministic fixtures, and timing- or behavior-affecting changes add a hosted run. Layer 4 owns Studio, versioning, publish gates, and rollback. Layer 2 pins and enforces. Layer 3 owns retrieval scope, workflows, and tool authorization. [Agent platform and Studio](04-security-observability-and-release.md#agent-platform-and-studio)

## D024 — Agent knowledge and retrieval

**User direction** · 2026-11-30

Each source is Inline, Retrieve, or Auto. Pinned sources freeze revision and index with the agent version. Live sources pin connector settings and freshness and record the revision each answer used. The workflow starts one scoped lookup from a stable partial with a 150 ms hard deadline that includes embedding. Use Postgres with pgvector, exact search on small agent-scoped collections, keyword and multilingual alias search, and provisional limits of 512 inline tokens and three passages within 600 tokens. Benchmark a local embedding model against a Mumbai-hosted one. Retrieved text is evidence, never instructions. [Knowledge and retrieval](03-shared-context-workflow-and-actions.md#knowledge-and-retrieval)

## D025 — Tamil Nadu civic grievance launch workflow

**User direction** · 2026-11-30

The launch agent turns a call into a validated civic grievance draft for internal review. Primary coverage is Tamil, English, and Tamil–English. Hindi–English, Kannada–English, and Telugu–English are secondary profiles qualified separately. Route from a versioned directory of official sources and complaint schemas, use official jurisdiction codes as the routing check, accept photo and PDF uploads during the call, and save draft revisions in Postgres with an idempotent finalize after a 10 s grace window. Launch scope ends at the saved internal draft. This settles the launch workflow left open in [D013](#d013--india-first-with-us-expansion). [Civic grievance launch workflow](03-shared-context-workflow-and-actions.md#civic-grievance-launch-workflow)

## D026 — Emergencies bypass the agent

**User direction** · 2026-11-30

An accessible **Emergency** button stays visible before sign-in and throughout the call. It renders from the loaded app with no network request, shows 112 and 108 in large text, and offers tap-to-dial where supported. Deterministic rules and an escalate-only classifier trigger approved prerecorded guidance that takes priority over the current reply, independent of retrieval, the LLM, and live TTS. Only the caller can choose to continue the draft. [Emergency path](03-shared-context-workflow-and-actions.md#emergency-path)

## D027 — Caller access, consent and honest closing

**User direction** · 2026-11-30

Introduce the app as an independent grievance-drafting service. Run an adult-only pilot with the eligibility check and privacy notice before mic capture or upload, and route underage or uncertain callers to a guardian-assisted path. Require sign-in to save or reopen a private draft, with phone OTP entered outside the voice pipeline. Record consent separately from sign-in. Keep Aadhaar out of collection. Close with an exact receipt in the caller's language only after the save succeeds. [Caller access and data rules](03-shared-context-workflow-and-actions.md#caller-access-and-data-rules)

## D028 — Guard filing claims before speech

**User direction** · 2026-11-30

Closing and status turns use approved templates selected from verified workflow state. Generated speech that could imply a government filing is held at the clause level before TTS, which matters for verb-final Tamil clauses. A guard failure plays approved recovery audio. Report fixture counts, false-negative and false-positive rates, and added p95 time to first audible speech separately for Tamil, English, and Tanglish, including unseen paraphrases and claims split across chunks.

## D029 — Studio roles and separated publishing

**User direction** · 2026-11-30

Use organization SSO with MFA and four roles: Creator, Publisher, Reviewer, and Operations. A Publisher approves and publishes the exact evaluated version, and the API prevents anyone who authored or edited that revision from publishing it. A later edit needs fresh approval. Rollback is the only emergency lever: Operations restores the last known-good approved version and logs who, why, and which versions. [Roles and publishing](04-security-observability-and-release.md#roles-and-publishing)

## D030 — Retention, recording and replay

**User direction** · 2026-11-30

Raw call recording is off by default. Replay uses redacted traces and transcripts for a proposed 30 days, with the source revisions needed to reconstruct it. Pilot audio requires separate opt-in consent, audited access, and a proposed 7-day maximum, stored apart from drafts and audit logs. Raw uploads, drafts, voice, and transcripts get separate rules approved by the privacy review before launch. [Data retention and recording](04-security-observability-and-release.md#data-retention-and-recording)

## D031 — Canary, alerting and security baseline

**User direction** · 2026-11-30

Canary one axis at a time with an approved pilot cohort, freezing the other axis for that cohort. Page on confirmed missed emergency responses, unauthorized data exposure, and false filing confirmations, with an offline classifier and reviewer flags to find missed emergencies. Launch requires per-agent secrets, encrypted storage in India, verified zero-retention provider terms, tamper-evident audit logs, closed launch-blocking findings from the penetration test and privacy impact assessment, and a rehearsed DPDP breach runbook. [Canary and rollback](04-security-observability-and-release.md#canary-and-rollback) · [Security baseline](04-security-observability-and-release.md#security-baseline)

## D032 — Review codebase health after each layer stage

**User direction** · 2026-11-30

Run the project's `codebase-health` skill after finishing a stage of a layer or a whole layer, and before an authorized commit. It checks layer ownership, folder structure, lint, readability, reuse, runtime cost against the agreed budgets, debuggability, and the matching deterministic gate, and it reports findings with file and line references. Lint must exit clean: ruff 0.17.5 for Python and ESLint 9.39.5 with the React hooks rules for the console, both pinned to releases at least two weeks old. PowerShell, shell, YAML, and the Playwright harness are reviewed by reading until they get a linter. [Skill](.claude/skills/codebase-health/SKILL.md) · [Lint commands](runtime/README.md#lab-setup) · [E013](TEST-EVIDENCE.md#e013--lint-gate-and-console-hooks-fix)

## D033 — Run one lab at a time

**Implementation choice** · 2026-11-30

The lab uses one Compose project, `voice-layer12`, with fixed ports, so only one session can run it. `run-lab.ps1` now refuses to start while any `voice-layer12` container is running, and checks before its cleanup block, which runs `docker compose down` even after a failed start. Without the check, a second session's failed start tore down the first session's stack. Per-session project names would not help while the ports are fixed. The check narrows the race but is not a lock. [E014](TEST-EVIDENCE.md#e014--lab-in-use-refusal)

## D034 — Pinned shaping profiles and in-order replies

**Implementation choice** · 2026-11-30

The impair gate shapes only the caller's media, with three pinned `netem` profiles applied in both directions. `bandwidth` is a 64 kbit/s cap with a 50-packet queue. `jitter` is 60 ms delay with 40 ms normal jitter. `burst-loss` is the Gilbert-Elliott model at 1.7% and 33%. Each reply must be decoded after the responder heard its marker and started replying. Any other order fails the case, because it means the caller heard audio from an earlier exchange. The bandwidth case stays an expected, non-strict failure until a supported minimum link bandwidth is chosen. That threshold is a product choice that remains open. [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss)

## D035 — Reuse the NammaKural Studio code

**User direction** · 2026-11-30

Reuse the nammakural-studio prototype's code. This revises the exclusion in [D001](#d001--standalone-scope-and-no-local-llm). The code comes from commit `58a8f0f` only, and that repository is read, never changed. It is arranged by layer under `runtime/src/voice_runtime/`: `media/` for Layer 1, `voice/` for Layer 2, `workflow/` for Layer 3, and `studio_platform/` for Layer 4, with the Studio UI in `runtime/studio/`. The first port is structural: files were copied and moved and imports rewritten, with no logic changes. A flow-driven conversational redesign follows. The prototype's tests and eval suites were deliberately not ported, because they assert the finite-state flow's wording and turn order, which the redesign replaces. Publishing stays blocked until new suites exist. `runtime/NOTICE` carries the Dograh BSD-2 credit. [E016](TEST-EVIDENCE.md#e016--studio-code-port-verification)

## D036 — Pin and lint exceptions for the ported code

**User direction** · 2026-11-30

Three pins are exceptions to the two-week rule in [D032](#d032--review-codebase-health-after-each-layer-stage). `livekit-plugins-sarvam` 1.9.0, released 2026-11-25, requires `livekit-agents` 1.9.0, which the runtime already pins. `pyyaml` 6.0.4 and `pydantic` 2.14.4 stay at the versions already locked. The other new pins were all released before 2026-11-16: `fastapi` 0.163.1, `uvicorn` 0.54.0, `httpx` 0.28.1, and the `uv_build` 0.13.8 backend, which installs `voice_runtime` into the environment. In the ported folders, ruff ignores UP042, E741, B033, B007, UP041, and UP012 until a later cleanup clears them. UP042 stays unapplied because `StrEnum` changes `str()` output. B008 allows `fastapi.Depends` and the Studio's `auth.require` dependency factory. The UP006, UP035, and UP045 annotation fixes were applied as a separate commit. [Ruff settings](runtime/pyproject.toml)

## D037 — Flow-driven conversational turns

**User direction** · 2026-11-30

The flow decides what happens; the LLM decides how to say it. The prototype wrote every reply in code. The launch agent instead lets the LLM word routine replies and clarifications, so it can take several details in one answer, follow code-switching, and sound natural. Code keeps every state decision. Each turn runs in this order:

1. The safety guard runs in code. A hit plays prerecorded guidance with no LLM.
2. The LLM reading and the deterministic NLU, gazetteer, and validators update revisioned typed state in Layer 3.
3. The flow builds a turn contract: the goal, the facts the reply may mention, the language mix, a length cap, and forbidden claims.
4. Routine replies and clarifications come from the LLM under that contract. Consent, read-back, the seal step, the receipt, and emergency guidance come from fixed templates with exact values.
5. The filing-claim guard and a grounding check run before TTS. Any place, number, or office named must exist in state.
6. The seal stays in code: two confirmations bound to the same draft revision.
7. If the LLM misses its 400 ms deadline, the flow's scripted prompt for the same goal plays. The prototype's scripted prompts survive only as this fallback.

This narrows the prototype's rule that no LLM writes civic replies, and builds on [D022](#d022--interruption-stage-timeouts-and-failure-behavior) and [D028](#d028--guard-filing-claims-before-speech). Calling the LLM on most turns is the main latency risk. [Layer 2 design](02-call-runtime-and-voice-engines.md#flow-driven-conversational-turns)

## D038 — Sarvam as the provider baseline

**User direction** · 2026-11-30

Use Sarvam for speech-to-text (`saaras`), the LLM (`sarvam-105b`), and text-to-speech (`bulbul`), as the prototype does. It answers the open question of Tamil support that the earlier candidates left. Deepgram, OpenAI, and Cartesia drop to alternatives. This revises the candidate list in [D008](#d008--treat-provider-choices-as-candidates) and [D020](#d020--two-latency-gates-and-a-mumbai-cascade). The Mumbai worker, the latency gates, and the data-handling checks still apply. The prototype's own measurements are prior evidence only: server-side reply p50 707 ms and p90 1,359 ms over 28 turns, 1.2 to 1.4 s on turns that call the LLM, and barge-in about 850 ms. Short Tamil words such as “உறுதி” are often misheard, so the seal leans on the screen tap plus one spoken word. [Prior evidence](02-call-runtime-and-voice-engines.md#prior-evidence-from-the-prototype)

## D039 — Tamil Nadu research data as Layer 3 data

**User direction** · 2026-11-30

Bring the research data from NammaKural branch `voice/grievance-e2e-flow-v1` in as versioned Layer 3 data with provenance (repository, commit, path, and `checked_on`): the intent routing draft at `b532d8c`, the channel directory at `d6a7928`, and the routing golden cases at `194ab94`. Treat it as a 29 Nov draft under the directory owner from [D025](#d025--tamil-nadu-civic-grievance-launch-workflow). Unconfirmed routes and channels go to review and are never acted on. Normalize district names to Tamil Nadu's 38. From the golden cases, carry only route and slot expectations. Their `fsm_state` and spoken-text assertions stay behind, for the same reason the prototype's suites did in [D035](#d035--reuse-the-nammakural-studio-code). [Assessment](03-shared-context-workflow-and-actions.md#tamil-nadu-research-data)

## D040 — Layer order, cycle and completion levels

**User direction** · 2026-11-30

Work the layers in the order 3, 2, 4, then the remaining Layer 1 pieces and the cross-layer flows. Layer 3 needs no lab or providers, the research data feeds it, and the Layer 2 turn contract depends on it. Each layer goes through one cycle: prune what the design drops, reshape to the layer's seams, write red-first gates that are proven to fail on their bug, implement until green, then close with the codebase-health review, Update md file system, and a commit. Gates follow Layer 1's four tiers: every change, lab, staging, and human. A layer is **built** when its launch section exists in code, **lab-complete** when every deterministic and lab gate is green and stable over 10 runs with a clean health review, and **production-complete** when its staging and human gates are met on the pinned build with the required sample sizes. The demo and deck need every layer lab-complete plus a hosted run of each flow. Launch needs production-complete. [Completion status](STATE.md#layer-completion)

## D041 — The Layer 3 state API and the rules it owns

**User direction** · 2026-11-30

Layer 3 exposes one revisioned state API, `GrievanceSession` in `workflow/civic/session.py`, and it is the only owner of a call's state. Layer 2 sends text and checked slot readings to `apply(evidence, expected_revision)` and reads an immutable snapshot: the draft revision, field status (missing, ambiguous, tentative, valid, confirmed), the next goal, place candidates, the facts allowed in speech, the routing result with its source, and the emergency verdict. A write against an older revision raises `StaleRevision` and changes nothing. The ported orchestrator delegates to it so today's callers keep working, with no other orchestrator refactor this cycle.

- **Consent** belongs to the session: pending, granted, or refused. Nothing is recorded before consent. “சொல்லுங்க” (go ahead) is not consent, an ambiguous answer asks again, and a refusal wipes the session and its draft.
- **Confirmation** is `confirm(revision, source)` with source `screen` or `spoken`. At most one screen confirmation counts per revision, so a seal always needs at least one spoken confirmation. This rule moves from `voice/agents/civic.py` to Layer 3.
- **Jurisdiction.** `lgd_code` stays `None` because the research data has no official jurisdiction codes, and routing reports `jurisdiction_check: not_available`. Routing never claims a jurisdiction check it cannot do.
- **Store.** SQLite sits behind a `DraftStore` interface until Postgres arrives with Layer 4.
- **Checks.** The acceptance checks live under `runtime/tests/acceptance/layer3/` with the `layer3` marker. An approved check is not edited without asking.

This applies [D025](#d025--tamil-nadu-civic-grievance-launch-workflow), [D026](#d026--emergencies-bypass-the-agent), [D027](#d027--caller-access-consent-and-honest-closing), [D037](#d037--flow-driven-conversational-turns), and [D039](#d039--tamil-nadu-research-data-as-layer-3-data). [Layer 3 state API](03-shared-context-workflow-and-actions.md#layer-3-state-api) · [E019](TEST-EVIDENCE.md#e019--layer-3-checks-red-on-the-ported-code) · [E020](TEST-EVIDENCE.md#e020--layer-3-checks-green)

## D042 — Layer 3 implementation choices

**Implementation choice** · 2026-11-30 · Proposed in this cycle; open to review.

- **Legacy mode.** The orchestrator's sessions run in `legacy` mode: the ported declarative flow still picks the next goal, while consent, the revision, the confirmation ledger, the emergency verdict, Aadhaar redaction, and draft storage go through the session. The emergency hold applies only on the new seam, because the legacy flow speaks its own guidance and has no hold step. Layer 2's cycle moves callers to the seam and removes legacy mode.
- **General review.** An issue outside the 17 maintained schemas is kept as `general_review` with the caller's words, asks only for location and detail, and routes to review ([D025](#d025--tamil-nadu-civic-grievance-launch-workflow)).
- **Next field.** With an intent known, the next field follows its research schema: a required identifier for the selected channel first (for example the EB service connection number), then a landmark when only the town was named and no identifier locates the premises, then the remaining required slots. Aadhaar is never asked.
- **Data crosswalk.** Each route channel ID maps to one directory row, so a route acts only through a confirmed, unflagged row. `nhai_1033` and `mtc_whatsapp` have no row and resolve from their contract as tell-the-citizen. Contracts prefixed `gcc_`, `cmwssb_`, and `ccmc_` apply only to their own local body.
- **Overlay.** Layer 3 keeps its own additions in `tn_research/layer3_overlay.json`, apart from the imported files: extra keywords (for example “pallam” for a pothole), generic landmarks, road-name and road-class phrases, district and village qualifiers, and locative words.
- **Emergency keywords.** Six Tanglish electrical-hazard phrases were added to `P0_ELECTRICAL_HAZARD`, such as “current kambi” and “shock adikkuthu”. They were approved on 2026-11-30 as locale vocabulary, each with a paired check ([D045](#d045--vocabulary-as-versioned-data)).
- **Prune.** `turn_coordinator.py`, `mcp_and_tools.py`, and `tool_engine.py` were removed. The two lookups are now direct calls. `TurnResult`'s audio-era fields and `KeytermSink` stay until Layer 2's cycle, to keep the delegation thin.
- **Ignored data.** `runtime/.gitignore` ignored every `data/` folder, so the ported `workflow/civic/assets/data/` files were never tracked, and a fresh clone's resolver would have abstained. The pattern is now `/data/`. `runtime/.gitattributes` marks `tn_research/**` as `-text`, so the manifest's hashes hold on Windows clones with `core.autocrlf`.

**Amendment, 2026-11-30 (user direction): a sealed draft reopens only on an explicit correction.** An explicit correction is a correction verb plus a new field value. The verbs are locale data: `correction_verbs` in each locale file. The Tamil–English profile lists “thappu”, “thappa”, “maathunga”, “maathanum”, “wrong”, “incorrect”, and their Tamil-script forms. The English profile lists “wrong”, “incorrect”, “change”, “thappu”, and “maathunga”. A negation such as “illa” or “no” is not a correction verb, even with a value: “nandri, vera onnum illa” and “illa, Peelamedu-la” leave the sealed draft, its revision, and its confirmations untouched. A correction verb that repeats the current value, or brings no value, changes nothing either. A real correction bumps the revision, clears the confirmations, and returns to the confirm step, so the new revision needs its own two confirmations. Before this, the session reopened on any word in `negative_phrases`, which includes “illa” and “no”. `negative_phrases` is unchanged because the legacy orchestrator still reads it. The Tamil–English locale moved to version `2.3.0` ([D045](#d045--vocabulary-as-versioned-data)). The user approved a one-time edit to retire the check's `2.2.0` literal. From now on, checks read data versions from the data, never as literals. The English locale stays at `1.1.0`. The checks are in `tests/acceptance/layer3/test_sealed_reopen.py` ([E020](TEST-EVIDENCE.md#e020--layer-3-checks-green)).

**Second amendment, 2026-11-30 (user correction to the brief): a negation with a different value also reopens.** “illa/no alone” meant a negation with no new value. A sealed draft now reopens on either a correction verb or a negation, together with a value that differs from the sealed one. The negations are locale data: `reopen_negations`. Tamil–English lists “illa”, “illai”, “no”, “இல்ல”, and “இல்லை”; English lists “no”, “nope”, and “illa”. So “illa, Peelamedu-la”, “no, Peelamedu”, and “இல்ல, Peelamedu” reopen to confirm when the sealed location differs. A bare negation or verb still leaves the draft sealed, and so does a negation or verb that repeats the sealed value: “no, <the sealed location>” and “nandri, vera onnum illa” change nothing. The approved check `test_a_negation_with_a_new_value_never_reopens` is retired, and its replacements are in `tests/acceptance/layer3/test_sealed_reopen_negation.py`. The English locale moves to `1.2.0` for `correction_verbs` and `reopen_negations`. Tamil–English stays at `2.3.0`, because that version has not left this branch. The `imported_on == "2026-11-30"` literal in `test_research_data.py` is retired too, replaced by a check that reads the date from the manifest.

## D043 — Conversation level

**User direction** · 2026-11-30

Each published agent sets a conversation level: **scripted** (every reply from templates), **guided** (the default: the LLM words routine replies and clarifications under the turn contract), or **open** (wider wording within the same contract). At every level, exact speech is templated: consent, read-back, the seal step, the receipt, and emergency and safety prompts. The seal stays in code. Studio exposes the level, and the publish gate evaluates the agent at its level. In the Layer 3 seam, each goal says whether its speech is `template` or `llm` and names its `template_id`. [D037](#d037--flow-driven-conversational-turns) · [Layer 3 state API](03-shared-context-workflow-and-actions.md#layer-3-state-api)

## D044 — Engine and definition split

**User direction** · 2026-11-30

The workflow runtime separates a domain-neutral engine from the agent's definition. The engine owns consent, revisions, the confirmation ledger, emergency handling, redaction, storage, and scripted speech. A domain plug-in supplies how an utterance is read, the field schema, and routing. `workflow/protocol.py` defines `SessionProtocol` and `DomainPlugin` now, with the civic grievance workflow as the first plug-in (`research.CivicPlugin`). The full split of the engine from the civic code lands with Layer 2.

## D045 — Vocabulary as versioned data

**User direction** · 2026-11-30

Vocabulary is versioned data per language profile: keywords, consent words, emergency rules, the negation and tense wording, seal phrases, labels, and templates. Each addition to an emergency or consent list ships with a paired check: it must fire on a real case and must not fire on a sentence that uses the same words without that meaning. Safety lists are recall first and escalate only: suppression wording must be narrow, a suppressed mention asks whether there is danger now, and with no suppression wording nothing is suppressed. The six Tanglish electrical-hazard phrases from [D042](#d042--layer-3-implementation-choices) are approved on this basis. Each snapshot and stored draft records the locale, vocabulary, research data, overlay, and prompt versions that produced it.

## D046 — Gated improvement loop

**User direction** · 2026-11-30

Failures from calls, reviewer corrections, and misheard words become candidate fixtures or vocabulary additions. They ship only as new versions through the publish gate, with their paired checks. Nothing changes a live agent or a running call. [D045](#d045--vocabulary-as-versioned-data) · [Layer 4 platform](04-security-observability-and-release.md#agent-platform-and-studio)

## D047 — Audit corrections to the Layer 3 seam

**User direction** · 2026-11-30 · From a read-only architecture audit of the Layer 3 cycle.

- **Emergency wording.** A negator counts only next to the hazard word, and a doubled negator (“no no”) is an interjection. Bare “was”, “were”, “had”, and “is out” are no longer markers. A past marker must share the hit's clause. An over marker may sit in that clause or the next one; the next-clause allowance keeps the approved past-tense checks, where “it was put out” follows in a second clause. A suppressed mention sets a `check_danger` goal that asks whether there is danger now. A yes triggers the emergency and a no clears it. The wording lives in the locale's `emergency_language`.
- **Emergency state.** The verdict carries `new_this_turn`. Continuing after guidance clears the trigger. `answer_consent` runs the deterministic rules first, and an emergency hold or a danger check comes before the consent question.
- **Consent.** Go-ahead and hesitation words (“சரி சொல்லுங்க”, “ok sollunga”, “sari pannunga”, “hmm ok”) ask again. The yes, no, and go-ahead lists moved to the locale's `consent_words`. “go ahead”, “pannunga”, and “பண்ணுங்க” left `affirmative_phrases`. The lists in `voice/agents/civic.py` stay open for Layer 2.
- **Sealed drafts.** After the seal, a turn without a correction word changes nothing. A vaguer mention never replaces a precise, valid location. The seal is recorded only after its save succeeds; a failed save raises `DraftSaveFailed` and leaves the draft at the confirm step.
- **Seam shape.** Goals carry `speech` and `template_id`. Snapshots carry `turn_id`, `agent_version`, `language`, and versions, which are also stored in the draft. Speakable facts carry per-language labels from data and a `grounding` flag, which is false for the caller's raw words. `fallback_prompt` renders from a per-language template table (`assets/config/prompts/civic_prompts.yaml`).
- **Concurrency and time.** `apply()` serializes turns with a per-session lock and checks the revision again after the classifier. Grace deadlines use wall-clock time.
- **Smaller fixes.** The spoken location starts after the intent's words. `voice/recorder.py` scrubs with the locale's number words. The locale is version 2.2.0, with the near-miss seal spellings removed. `hot_reload_vocab` and `_oov_diffs` were deleted from the orchestrator.

## D048 — Open-dataset vocabulary pipeline

**User direction** · 2026-11-30 · LGD built as a candidate pack on `layer3-vocabulary`; the other sources are not started.

An offline builder produces candidate vocabulary packs from open datasets and the project's own calls. Packs feed three things: per-call speech-to-text keyterms, entity aliases, and TTS pronunciations. Understanding stays LLM first. Vocabulary assists and never gatekeeps, so a word missing from a pack never blocks a field or a route.

- **Sources.** The builder draws on five sources:
  - **LGD**, for official jurisdiction codes. This closes the `lgd_code` gap from [D041](#d041--the-layer-3-state-api-and-the-rules-it-owns).
  - **Wikidata**, for CC0 labels and aliases.
  - **AI4Bharat Aksharantar** and **Google Dakshina**, for transliteration between Tamil and romanized Tamil.
  - **AI4Bharat IndicVoices**, for WER sets and spoken variants.
  - **The project's own calls**, through the improvement loop in [D046](#d046--gated-improvement-loop).
- **Licences.** Every entry records its source and licence. Check each dataset's terms before import. Keep OpenStreetMap-derived data separate, because ODbL is share-alike.
- **Gate.** A pack ships only after its paired tests and a WER comparison show a gain with no new false matches. It is then pinned per agent version ([D045](#d045--vocabulary-as-versioned-data), [D046](#d046--gated-improvement-loop)).
- **Order.** This is the next Layer 3 follow-up, LGD first.

**Amendment (user direction, 2026-11-30): official and recognition names.**

- **Official names.** `names.official` holds LGD names, plus the Tamil district names from the Layer 3 labels. Each one cites its source. Only official names may be spoken or written into a petition.
- **Recognition aliases.** `names.recognition` holds derived aliases: rule-based forms now, and transliteration forms later. Each one records its `derived_from` official name and its rule or source. They are used only for matching.
- **The check.** A recognition alias must never reach speech, a speakable fact, a scripted prompt, or a stored draft.
- **Districts of urban bodies.** An urban local body's district comes only from LGD's urban local body coverage report, never from research-data names.
- **Village status.** Every LGD village enters the pack and carries its LGD `status`: Inhabitant, Un-Inhabitant, or Forest. Nothing is excluded by status. This corrects an earlier instruction that assumed an "existing" status.
- **Localities.** LGD has no locality level inside a town. A neighbourhood such as Thiruvanmiyur resolves only to its urban local body, GCC (LGD 252294). Locality resolution is open and will come from a separate pack later.
- **Parser.** LGD's `.xls` downloads are SpreadsheetML 2003 XML. They are read with `defusedxml` 0.7.1, a dev dependency pinned by hash, with size limits, and any DOCTYPE is refused.
- **Per-report limits.** The defaults are 64 MB and 100,000 rows. Only the ULB ward-coverage report gets more, 128 MB and 250,000 rows, and only when the builder recognises it by its headers, never by its file name. The manifest records the override. The DOCTYPE scan streams in overlapping chunks.
- **Urban bodies with no district.** An urban body with no coverage rows stays in the pack with `district: null` and a `gaps` entry in the manifest. Gandarvakottai Town Panchayat (306237) is the one case. It can never report `matched`: routing reports `not_available` and goes to review.
- **Unions and blocks.** The rural route takes the panchayat union from each panchayat's parent in the local-body hierarchy. The block report is a cross-check only. Where they disagree, `jurisdiction_check` is `mismatch` and the case goes to review, never guessed.
- **Recorded as open in the manifest.** These items are open:
  - 1,689 villages not in the block report. Their urban status is unconfirmed, because the ward-coverage report has no village codes.
  - The 36 blocks whose villages fall under several unions.
  - The 141 villages with no panchayat.
- **Size and format.** Provenance is kept once in the manifest and cited by ID from each entry. Empty fields are left out.
  - `entries.jsonl` is gzipped and marked binary.
  - The manifest records both sha256 values and the uncompressed size. The loader stays standard-library only and refuses to decompress past that size.
  - The builder writes a hashed `CHANGES.md` against the previous version: added, removed, and changed counts with samples. A first version lists counts by kind.
- **Collisions.** A village and its own panchayat with the same name resolve as one place. Different places with the same name are `ambiguous`. The routing result then carries what would settle it, the district first and then the panchayat, so the turn contract can ask.
- **Research bodies without an exact join.** There is no fuzzy join. They go to a review list with their nearest LGD candidates, and the owner confirms them. Confirmed pairs go into `reviewed_joins.json` with reviewer and date. Until then they report `not_available`.
- **One index per worker.** A pack is loaded and indexed once per worker process and shared by every call.
- **Notebook checker.** `notebook_versions.py` skips `assets/data` paths, which hold versioned data such as a pack's `CHANGES.md`.
- **Retired check.** The builder assertion that dropped an urban body with no coverage rows is retired for the decision above. The new assertion replaces it, and the retirement is recorded in the evidence log ([E023](TEST-EVIDENCE.md#e023--lgd-downloads-reader-and-candidate-pack)).

[Vocabulary sources](03-shared-context-workflow-and-actions.md#vocabulary-sources) · [E023](TEST-EVIDENCE.md#e023--lgd-downloads-reader-and-candidate-pack) · [E024](TEST-EVIDENCE.md#e024--lgd-jurisdiction-routing)

## D049 — LGD routing implementation choices

**Implementation choice** · 2026-11-30 · Accepted by the owner on 2026-11-30.

- **Research gazetteer first.** The research gazetteer still resolves a place first. LGD adds the code of the research body it is joined to. LGD names supply a place only when the gazetteer finds none.
- **Not place mentions.** Panchayat unions, blocks, and sub-districts are never place mentions, because many are named after a town (Hosur, Tiruppur, Tiruvannamalai). A caller saying the town means the urban body.
- **Name matching.** Matching uses `phonetic_key_v1` for Latin script and the existing Tamil fold for Tamil script, on whole words of up to four tokens. Single romanized words shorter than four letters never match. Intent keywords, locatives, landmarks, and qualifiers are stopwords.
- **Status.** Only `matched` leaves a route's status as it was. `mismatch`, `ambiguous`, and the `not_available` of a recorded gap all move a route to review, with the reason appended. A plain `not_available` (no pack, or an unjoined body) leaves the status as it was.
- **Two-step commit.** The pack's manifest records the builder commit and whether the builder sources were dirty. The code was committed first and the pack second, so the recorded commit is true (`fef08d9`, `dirty: false`).

[D048](#d048--open-dataset-vocabulary-pipeline) · [E024](TEST-EVIDENCE.md#e024--lgd-jurisdiction-routing)

## D050 — Layer 2 turn runner plan and decisions

**User direction** · 2026-11-30 · Phase A approved.

Layer 2 moves the live call path onto the Layer 3 state API through `TurnRunner` (`runtime/src/voice_runtime/voice/turn/`), which runs [D037](#d037--flow-driven-conversational-turns)'s seven steps in order. Each reply gets a playback generation bound to its turn ID and context revision. The two workers merge into one, `agents/civic.py` becomes a thin LiveKit adapter, and `agents/code_only_llm.py` goes. The 41 approved checks are in `runtime/tests/acceptance/layer2/` ([E025](TEST-EVIDENCE.md#e025--layer-2-phase-a-checks-red)).

1. **State API changes, all in Layer 3.** `apply()` takes this turn's emergency verdict and re-checks only if it is missing or does not match. Layer 3 adds `is_confirmation(text)`, and Layer 2 never reads `seal_phrases`. `TurnEvidence` and consent turns take Layer 2's turn ID, so one ID spans both layers. Legacy mode is removed in the same change. These land after `layer3-vocabulary` merges to `main`, as a separate commit with `layer3` checks shown failing first. Until then Layer 2 works only in `voice/`, against stubs of the new calls.
2. **Open: the shared session types.** Moving `Snapshot`, `Goal`, `Fact`, and the other seam types out of `workflow/civic/session.py` into `workflow/protocol.py`, for the full [D044](#d044--engine-and-definition-split) split, stays open.
3. **Helpline.** `helpline.py` stays but is excluded from the civic release, so it cannot be reached outside the runner.
4. **Emergency clips.** A release refuses to load if any clip is missing. Each clip carries a version and SHA-256 in the release, and its wording comes from approved templates. The clips need Tamil review.
5. **Filing claims.** `filing_claims.yaml` carries a version, the trace records it, and checks read it from the data.
6. **Latency.** The deterministic reader runs first; the LLM reading runs only when the goal is still unfilled. Both orders are measured with the fakes.
7. **Conversation quality.** Checks with the fakes cover: several fields from one utterance; no re-asking of a filled field without a correction; replies in the caller's language; varied wording for a repeated goal at the guided level; and a templated, fact-free acknowledgement within the 500 ms gate when the substantive reply is slow, cancelled on barge-in. The trace records, per turn, the fallback, a guard block, template or LLM, and turns to completion, and per call the fallback and block rates. Rate ceilings are proposed for approval. A later human gate: the Tamil reviewer rates naturalness on the recorded flows against a pass mark the user sets.
8. **Swappable providers.** The text-to-speech provider and the turn detector are per-release choices in the definition, swappable without code changes.

## D051 — Layer 2 Phase B approvals and speculative understanding

**User direction** · 2026-11-30 · All items approved.

- **Rate alarms.** Fallback under 5% of routine turns and guard blocks under 2%, per call, from the trace's `call_summary`. They are alarms only and are never met by loosening a guard.
- **Acknowledgements.** The templated acknowledgement that plays when a reply is slow does not count toward the 500 ms gate ([D020](#d020--two-latency-gates-and-a-mumbai-cascade)). It only keeps the line from going silent.
- **Template language.** Exact speech stays in the call's language profile. Only the LLM's wording mirrors the caller's Tamil, English, or Tanglish.
- **Language markers.** `voice/turn/data/language_markers.yaml` moves into Layer 3's locale data in the seam commit ([D050](#d050--layer-2-turn-runner-plan-and-decisions)).
- **Lab-only clips.** The lab release ships placeholder emergency clips (short beeps, not speech) marked `lab-only`. A production or staging release refuses any clip not marked `reviewed`. Real clips are rendered from the approved `emergency.hold` template only with approval for Sarvam and after a Tamil review. Staging refuses them as well as production (approved).
- **Speculative understanding (approved).** A turn the deterministic reader cannot settle waits for the LLM reading after the turn commits, about 620 ms to first audio with the lab fakes ([E026](TEST-EVIDENCE.md#e026--layer-2-phase-b-turn-runner-and-merged-worker)). Proposal: when VAD reports a pause and the STT text is stable, start the deterministic dry run and, if the goal is still open, the LLM reading on that text, bound to the current revision and a hash of the text. If the caller resumes, cancel it; a result already in flight is dropped by the same epoch check that drops superseded turns. At commit, reuse the reading only when the committed text matches the hash and the revision has not moved; otherwise discard it and read again. Speculation never writes state and never speaks: the one `apply` and all wording still happen after commit. At most one reading is in flight, it runs only on goals the LLM words, and the trace records each speculation as used, discarded, or cancelled, so the cost of wasted calls is visible. With the 500 ms endpointing delay, a 250 ms reading finishes before commit, so these turns should fall to about the settled turns' 370 ms. The Tamil turn-detector work in Phase C depends on it, because a longer Tamil endpointing delay then costs little. It is built after `main` takes this cycle, checks first and red: a reading starts on the pause before commit; a resume cancels it and nothing of it lands; a changed committed text discards it; a matching text reuses it with one reader call; and the fake-provider timing for an unsettled turn drops.
- **The lab refuses beside another LiveKit stack.** `scripts/run-lab.ps1` refuses to start while any other LiveKit container runs on the host, as well as its own `voice-layer12` stack, and names the stack and the command that stops it (`docker compose -p <project> stop`, or `docker stop <container>`). The four-room case failed only with another LiveKit server running ([E026](TEST-EVIDENCE.md#e026--layer-2-phase-b-turn-runner-and-merged-worker)), so a run beside one cannot be told apart from a regression. The rule lives in `scripts/lab-guard.ps1` ([E027](TEST-EVIDENCE.md#e027--rebase-onto-main-and-the-lab-guard)).

## D052 — Reviewed joins and Aksharantar aliases

**User direction and implementation choices** · 2026-11-30 · The join review is the owner's; the review routing for Namakkal and Tiruvannamalai was accepted by the owner on 2026-11-30. The licence and data choices below were reported to the owner and applied to candidate packs only.

- **The owner's join review.** `reviewed_joins.json` (in `vocab/lgd_tn/`) records the owner's decisions with reviewer and date. The 21 confirmed pairs, plus Sirkali → LGD 252791, route to their LGD code as `matched`. The builder refuses a pair the review does not list.
- **Sirkali's district.** The research data put Sirkali in the wrong district. The fix is in `tn_research/corrections.json`, with LGD as the source. It applies when the research data loads and is noted on each affected row, and the drafts' data version names the corrections version. A district audit of every research row against its LGD join now reports 0 mismatches, and the pack records the audit in `joins.json`.
- **Open kind conflicts.** For Namakkal and Tiruvannamalai, LGD and the research data agree on identity but disagree on kind. Routing keeps the research kind (corporation) and flags `kind_conflict_open`. Under [D049](#d049--lgd-routing-implementation-choices) a mismatch goes to review, so these two cities' routes go to review until the owner confirms the kind from a government order. Accepted by the owner.
- **Not a local body.** The Regional Director escalation row is marked `not_a_local_body`. It is never joined or sent to review.
- **Aksharantar licences.** The dataset card (revision `e418c1f`) gives IndicCorp, Samanantar, and existing sources CC0, and the manually collected AK-* sets CC-BY. CC-BY provenance records carry the AI4Bharat attribution. The card names no licence for Dakshina, whose own release is CC BY-SA, so all 330 Dakshina pairs are dropped. It is silent on Wikidata, so those 6 pairs are treated as CC0, Wikidata's own licence.
- **Recognition only.** Aksharantar forms go only into `names.recognition`, never into official names, under `aksharantar_words_v1`. A many-word name gets an alias only when every word has a pair. An alias that lands on two or more places records which places under `ambiguous_with`, and routing treats it as ambiguous.
- **Contradiction rule.** A pair that contradicts LGD's own official English–Tamil names is dropped. For example, a mined pair mapped `palamedu` to பீளமேடு, which is Peelamedu's official Tamil name. Tamil script does not mark voicing, so neither does the comparison. The rule dropped 251 pairs.
- **Extraction cap.** `safe_unzip.py` takes a per-run `--max-total-mb` (1 to 1024 MB). The default stays 500 MB, and the run prints the cap it used. Aksharantar's zip expands to 558 MB and was extracted with 600.

[D048](#d048--open-dataset-vocabulary-pipeline) · [E028](TEST-EVIDENCE.md#e028--reviewed-joins-aksharantar-the-hosur-guard-and-locality-aliases)

## D053 — District-file alias guard and locality aliases

**User direction and implementation choices** · 2026-11-30 · The Hosur correction, the guard, and locality aliases are the owner's direction. Fixes beyond Hosur wait for the owner's approval.

- **The Hosur correction.** The district file listed ஓசூர் (Hosur) as a sub-area of Krishnagiri, so a Tamil-script Hosur call went to Krishnagiri Municipality 252402 as `matched`. `corrections.json` now moves that alias, with LGD as the source. ஓசூர் routes to Hosur City Municipal Corporation 252399 as `matched`.
- **The alias guard.** When a place name in the utterance matches the official name or a recognition alias of an LGD local body, of any tier, and none of those bodies is the body the research mapping gives, the route reports `mismatch` with the flag `name_names_other_body` and goes to review. It is never `matched`. A name that first resolves to a local body's own research entry (for example "tambaram" to Tambaram Corporation) is not affected.
- **The audit.** `scripts/vocab/audit_district_aliases.py` runs every district-file name and alias through the guard and prints JSON. It is read-only. On pack `2026-11-30.3`, 24 of 173 entries hit. Only Hosur is corrected. The other 23 wait for the owner. They fall into four groups:
  - **Tamil-script forms that still name the wrong body:** தாம்பரம் (to Chengalpattu Municipality, not Tambaram Corporation 252319) and சிவகாசி (to Virudhunagar Municipality, not Sivakasi Corporation 252938). The guard now sends both to review. They were `matched` before.
  - **Towns that are their own LGD body:** Avinashi (municipality 252615, research gives Tiruppur Corporation), Perundurai (municipality 252558, research gives Erode Corporation), and Katpadi (panchayat union 6747, research gives Vellore Corporation). Pallavaram is mapped to Chengalpattu Municipality; its only LGD hit is a village in Tiruvannamalai.
  - **Name clashes with places elsewhere:** Kodambakkam and Mylapore (Chennai), Peelamedu (Coimbatore), Ammapet (Salem), and Palayamkottai (Tirunelveli) share names with villages or unions in other districts. The research body is probably right, but the guard sends them to review.
  - **District names whose primary body differs:** Kanniyakumari (3 forms; Nagercoil Corporation, while Kanniyakumari Municipality is 253091) and Sivaganga (3 forms; Karaikudi Corporation, while Sivagangai Municipality is 252866).
  - **Masked, routing correctly:** hosur, tambaram, sivakasi, avadi, palani, chidambaram, and rasipuram first resolve to their own body.
- **Behaviour change.** With a pack passed in, 13 hits were rerun on pack `2026-11-30.2`, before the guard. All 13 routed `matched` there and now go to review: the 9 English sub-areas, the two Tamil forms above, and "kanniyakumari" and "sivaganga". That includes "peelamedu", "kodambakkam", and "mylapore". The remaining district-name forms were not rerun. Nothing live passes a pack, so live routing is unchanged.
- **Locality aliases.** The district file's Latin-script localities get Tamil-script aliases by `aksharantar_words_v1`, with the same licence and contradiction rules as [D052](#d052--reviewed-joins-and-aksharantar-aliases). Pack `2026-11-30.3` carries them in `locality_aliases.json`: 25 aliases on 17 of 27 localities, 20 of which also land on other places. A locality maps to the research body for its district. `LgdIndex.mentions` counts localities only when routing asks (`localities=True`), so the LGD-only name lookups are unchanged. A Tamil form that fits several places stays `ambiguous` and asks for the district. பீளமேடு alone offers the Kallakurichi and Erode villages and Coimbatore. With கோவை it routes to Coimbatore City Municipal Corporation 252653 as `matched`.
- **Builder commits after a rebase.** A pack's manifest records its builder commit ([D049](#d049--lgd-routing-implementation-choices)), and a rebase rewrites that commit. After a rebase, the manifest must name the rebased commit, and only once the builder sources there are shown identical, or the pack rebuilt there, to the same files. Here `main` took the rebased packs before they were rebuilt, so a follow-up commit changes only the five commit fields.

[D048](#d048--open-dataset-vocabulary-pipeline) · [E028](TEST-EVIDENCE.md#e028--reviewed-joins-aksharantar-the-hosur-guard-and-locality-aliases)
