---
id: voice-agent.state
version: 23
content_sha256: 2e456837082fb50b9f16ed6e3b3daec7527ae675a4b720b7580133f8b2af15be
type: checkpoint
title: Current state
description: Active scope and the first open gate for the next session.
active_scope: Layer 3 cycle for the civic grievance workflow, alongside the open Layer 1 gates
checkpoint: All four layers are planned for the civic grievance agent platform. React calls survive link drop, jitter, and burst loss in the lab. A 64 kbit/s cap and burst loss show open delay findings. TURN/TLS, devices, the 10 s retry state, and the hosted agent are open. The nammakural-studio code is ported into the layer packages on main, and publishing is blocked until new eval suites exist. The flow-driven conversational design and Sarvam baseline are decided. Layer 3 is on main and lab-complete for its deterministic checks (176 green, stable over 10 runs, clean health review); uploads, retrieval, Postgres, and the tool ledger are open. The Layer 1 four-room case fails intermittently with no cause assigned. The live call path must not be demoed until Layer 2's flow-driven turns, which are next.
read_first: where-to-resume
sections:
  where-to-resume: Latest result, staging gates, blockers, and next action.
  open-choices: What launch planning settled and the choices that remain open.
  other-layers: Implementation and verification status outside the active scope.
  layer-completion: Each layer's level: built, lab-complete, or production-complete.
  constraints-to-carry-forward: User directions that still apply.
---

# Current state

[Notebook home](README.md) · [Decisions](DECISIONS.md) · [Test evidence](TEST-EVIDENCE.md)

**Last updated** — 2026-11-30. **Active scope** — The Layer 3 cycle for the civic grievance workflow, alongside the open Layer 1 gates.

## Where to resume

Planning for all four layers closed on 2026-11-30. The launch product is a versioned agent platform whose first agent turns a Tamil, English, or Tamil–English voice call into a civic grievance draft for internal review. Each layer file now carries its launch rules: [Layer 1 exit criteria](01-media-and-audio-front-end.md#launch-exit-criteria), [Layer 2 launch decisions](02-call-runtime-and-voice-engines.md#launch-decisions), the [Layer 3 civic workflow](03-shared-context-workflow-and-actions.md#civic-grievance-launch-workflow), and the [Layer 4 agent platform](04-security-observability-and-release.md#agent-platform-and-studio). See [D018](DECISIONS.md#d018--layer-1-launch-exit-criteria) through [D031](DECISIONS.md#d031--canary-alerting-and-security-baseline). Layer 1 is close to lab-complete, and Layer 3 is lab-complete for its deterministic checks. Layers 2 and 4 are ported and unverified (see [Layer completion](#layer-completion)). The next layer step is Layer 2's flow-driven turns: move `voice/agents/civic.py` onto the Layer 3 state API so that consent and screen confirmations come from Layer 3, with red-first gates per [D040](DECISIONS.md#d040--layer-order-cycle-and-completion-levels).

The paired clean and link-drop run through the React Call flow and deterministic responder now passes in the local impair gate. An 8 s caller-only media outage recovers in 320–450 ms after the link returns. The old reply stays silent, one track per direction remains, and the next exchange works. The SDK alone left the caller on **Connected** over 17–45+ s of dead air, so the console now has a media watchdog. It shows **Reconnecting audio** within 3.4 s and ends a lost call with a retry message after about 20 s. See [E011](TEST-EVIDENCE.md#e011--react-call-link-drop-before-the-watchdog), [E012](TEST-EVIDENCE.md#e012--react-call-media-watchdog), and [D017](DECISIONS.md#d017--watch-for-dead-air-in-the-app).

The impair gate now also shapes the caller's media with pinned bandwidth, jitter, and burst-loss profiles. Jitter and burst loss keep two-way audio in order with no stall. Two delay findings are open. At 64 kbit/s, the agent-to-caller leg holds a standing queue of about 1.2 s, and one run's queue drops broke replies apart. Under repeated burst loss, caller audio reached the Python responder about 0.9 s late on later exchanges. See [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss) and [D034](DECISIONS.md#d034--pinned-shaping-profiles-and-in-order-replies).

The first open gate is to shorten the watchdog's lost-call threshold so **Retry** or **End call** appears by 10 s, then run the same cases over direct WebRTC and forced TURN/TLS. Alongside it, choose a supported minimum link bandwidth, and test whether dropping RED or capping the Opus bitrate removes the 64 kbit/s queue. Collect receiver jitter-buffer statistics from the Python RTC SDK to confirm or rule out the burst-loss delay, which would add directly to agent turn latency. The lab has no TURN server yet, so this needs one or a staging route. Keep the unexplained stale-reply burst from E011 under watch with inbound retransmission evidence. Then repeat the device and acoustic cases on physical iOS Safari and Android Chrome behind staging HTTPS, and confirm the watchdog thresholds on mobile links. Rerun the same faults with the hosted ASR, LLM, and TTS cascade to separate transport silence from provider or playback silence. [Architecture crosswalk](01-media-and-audio-front-end.md#architecture-diagram-crosswalk) · [Readiness matrix](01-media-and-audio-front-end.md#app-calling-production-readiness)

The nammakural-studio prototype's code from commit `58a8f0f` now sits in the layer packages on `main` (`4ecf827`, [E018](TEST-EVIDENCE.md#e018--main-after-merging-the-port)), unchanged apart from imports and paths. Its tests and eval suites were not ported, so the Studio publish check blocks every publish until new suites exist. Lint, imports, and the default Layer 1 gate pass after the port. The Studio API, post-call outbox, civic agents, studio worker, and Studio UI are unverified. Each layer file lists its open items from the port. The Layer 3 cycle is committed on branch `layer3-workflow` (code and checks, then the notebook). `GrievanceSession` now owns consent, typed fields, revisions, confirmations, routing from the imported research data, the emergency verdict, and Aadhaar redaction. The orchestrator delegates to it, and the FSM-only turn, tool, and subagent modules are removed. All 151 `layer3` checks pass, stable over 10 runs, after an architecture audit's corrections; each was shown red first ([E019](TEST-EVIDENCE.md#e019--layer-3-checks-red-on-the-ported-code), [E020](TEST-EVIDENCE.md#e020--layer-3-checks-green), [E021](TEST-EVIDENCE.md#e021--layer-3-audit-corrections), [D041](DECISIONS.md#d041--the-layer-3-state-api-and-the-rules-it-owns), [D042](DECISIONS.md#d042--layer-3-implementation-choices)). The Layer 1 gate's four-room case also fails on `main` on this host (3 of 3), so it predates the branch. On `layer3-followups`, a sealed draft now reopens only on an explicit correction: a correction verb or a negation from locale data, plus a value that differs from the sealed one ([D042 amendments](DECISIONS.md#d042--layer-3-implementation-choices)). The `layer3` checks are at 176 green. With the `nammakural-studio` stack stopped, the four-room case failed 2 of 4 attempts. It logs no per-call timing, so no cause is assigned yet. The next step there is per-direction timestamps ([E020](TEST-EVIDENCE.md#e020--layer-3-checks-green)). The locales are at `2.3.0` (Tamil–English) and `1.2.0` (English). Checks read data versions, including the research `imported_on`, from the data. No data-version literal is left in the `layer3` checks. That follow-up work is now on `main` at `4042f59`. A codebase-health review of `main` found only a trailing blank line, now removed, and the 176 checks passed on 10 of 10 runs, so Layer 3 is lab-complete for its deterministic checks ([E022](TEST-EVIDENCE.md#e022--layer-3-health-review-on-main)). The four-room flake stays open on Layer 1. Its next step is still per-call, per-direction timestamps for subscribe and the first tone frame, before any fix. The live path must not be demoed until Layer 2 ([D047](DECISIONS.md#d047--audit-corrections-to-the-layer-3-seam)). Next Layer 3 follow-up: the open-dataset vocabulary pipeline, LGD first, to fill `lgd_code` ([D048](DECISIONS.md#d048--open-dataset-vocabulary-pipeline)). Next layer: Layer 2's flow-driven turns, which move `voice/agents/civic.py` onto the state API so its consent and screen-confirmation rules come from Layer 3. Layer 4 follows. See [D037](DECISIONS.md#d037--flow-driven-conversational-turns) through [D040](DECISIONS.md#d040--layer-order-cycle-and-completion-levels). The demo target is 5 to 9 recorded flows, which needs every layer lab-complete plus a hosted run of each flow. See [D035](DECISIONS.md#d035--reuse-the-nammakural-studio-code), [D036](DECISIONS.md#d036--pin-and-lint-exceptions-for-the-ported-code), and [E016](TEST-EVIDENCE.md#e016--studio-code-port-verification).

Repository tooling: run the `codebase-health` skill after each layer stage and before a commit. Ruff and ESLint must exit clean, and the lab runs for one session at a time. See [D032](DECISIONS.md#d032--review-codebase-health-after-each-layer-stage), [D033](DECISIONS.md#d033--run-one-lab-at-a-time), [E013](TEST-EVIDENCE.md#e013--lint-gate-and-console-hooks-fix), and [E014](TEST-EVIDENCE.md#e014--lab-in-use-refusal). The console's Vite 7.3.6 dev-server advisory is open, with 7.3.8 as the fix.

The notebook checkpoint now includes the portable project-notebook skill. Resume from this file's YAML header and keep using the voice-agent notebook's existing version checker. See [D012](DECISIONS.md#d012--use-the-installed-skill-with-the-existing-notebook) and [E005](TEST-EVIDENCE.md#e005--notebook-tooling-verification).

| Step | Status |
|---|---|
| Local browser, WebRTC, and SIP regression gate | The latest joint media run passed nine cases, including the standalone probe and two Layer 2 regressions. The four-room case timed out on the preceding run and passed on rerun. See [E006](TEST-EVIDENCE.md#e006--standalone-media-probe-and-local-regression). |
| Cloud media smoke test | Passed through the India realtime endpoint from a single test host. Both SDK receivers decoded their expected markers. See [E007](TEST-EVIDENCE.md#e007--india-livekit-cloud-smoke-test). |
| Cloud SIP loopback | Passed through the India SIP endpoint with an authenticated test trunk. Verified two-way RTP, DTMF, and far-leg hang-up. See [E008](TEST-EVIDENCE.md#e008--india-livekit-cloud-sip-loopback). |
| India browser direct and TURN/TLS | Passed on one Windows host with no failures across 20 pairs. Marker round-trip p95 was 310 ms direct and 350 ms relayed. See [E009](TEST-EVIDENCE.md#e009--india-browser-direct-and-turntls-comparison). |
| Network and device acceptance | Started. The local impair gate passes a caller-only link drop, a lost link, jitter, and burst loss from the React Call button, with the dead-air watchdog. A 64 kbit/s cap is an expected failure while its standing queue is open. See [E012](TEST-EVIDENCE.md#e012--react-call-media-watchdog) and [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss). Forced TURN/TLS, Wi-Fi-to-mobile handoff, full rejoin, and physical microphone and speakerphone behavior are pending. |
| Phone release acceptance | Provider/PSTN call testing is paused. Carrier qualification belongs to the later phone release. See [D015](DECISIONS.md#d015--pause-provider-call-testing). |
| Capacity and operations | Pending. The provisional load gate is 50 sustained calls for 30 minutes and a 100-call burst, with 100 and 200 connected participants budgeted. See [D018](DECISIONS.md#d018--layer-1-launch-exit-criteria). Test queue bounds, production room access, durable traces, alerts, draining, and rollback. |
| End-to-end app call | Manual browser audio, controls, trace export, and hang-up passed. Hosted turn-taking, interruption, ASR/LLM/TTS failure handling, the civic grievance workflow, and the 500 ms and 900 ms p95 caller-side gates are open. See [E010](TEST-EVIDENCE.md#e010--react-call-console-and-manual-audio). |

The pinned Python RTC SDK sends `track_unsubscribed` without necessarily ending the old stream iterator. Close that reader explicitly and validate audio on its replacement. See [E004](TEST-EVIDENCE.md#e004--track-unsubscribe-and-reader-lifetime).

## Open choices

Launch planning settled the workflow ([D025](DECISIONS.md#d025--tamil-nadu-civic-grievance-launch-workflow)), the primary and secondary language profiles, the provisional peak and transport budgets ([D018](DECISIONS.md#d018--layer-1-launch-exit-criteria)), the media platform ([D019](DECISIONS.md#d019--responsive-web-on-livekit-cloud-india)), and the worker region ([D020](DECISIONS.md#d020--two-latency-gates-and-a-mumbai-cascade)). The rollout still targets India first and the US later ([D013](DECISIONS.md#d013--india-first-with-us-expansion)).

Still open:

- A traffic forecast to replace the provisional 50-call capacity.
- The minimum supported link bandwidth. The impair gate's 64 kbit/s case fails delay budgets with the current audio settings ([E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss)).
- Live qualification of the Sarvam baseline for speech-to-text, the LLM, and text-to-speech ([D038](DECISIONS.md#d038--sarvam-as-the-provider-baseline)). Deepgram, OpenAI, and Cartesia are alternatives.
- The embedding choice, local or Mumbai-hosted.
- Privacy review outcomes for the notice, the eligibility check, provider handling, the 30-day replay window, and the 7-day pilot audio limit.
- Any cross-region fallback for the India media region.
- The staging carrier for the later phone release.

## Other layers

| Layer | State |
|---|---|
| [Layer 2](02-call-runtime-and-voice-engines.md) | Earlier work left a hosted-cascade worker and lab coverage for controlled playback and a spoken correction with scripted STT. Launch decisions are planned: two latency gates, the Mumbai worker, stage ceilings, interruption timing, the filing guard, and pinned agent configuration. Hosted provider calls and all of these rules remain unimplemented. The studio port added a second worker on Sarvam with the civic and helpline agents, unverified, and the two workers merge in the redesign. The speech-native challenger is post-launch. |
| [Layer 3](03-shared-context-workflow-and-actions.md) | On `main` and lab-complete for its deterministic checks: the [state API](03-shared-context-workflow-and-actions.md#layer-3-state-api) owns consent, revisions, confirmations, routing, emergency, and redaction, with 176 checks green ([E022](TEST-EVIDENCE.md#e022--layer-3-health-review-on-main)). Open: uploads, retrieval, photo-GPS conflicts, the tool ledger, Postgres, and the post-call outbox's Layer 4 dependency. **Do not demo the live path:** `voice/agents/civic.py` still decides consent and screen confirmations itself, bypassing the new rules, until Layer 2 calls the state API. |
| [Layer 4](04-security-observability-and-release.md) | The staging console has role access codes, media diagnostics, and bounded in-memory trace export. Studio, the four roles, retention, alerting, canary, and the security baseline are planned. Production identity, durable telemetry, Studio, alerting, canary, and rollback remain open. The studio port added the prototype's Studio API and UI, unverified, and publishing is blocked until new eval suites exist. |

## Layer completion

Levels are defined in [D040](DECISIONS.md#d040--layer-order-cycle-and-completion-levels).

| Layer | Level | What is missing for the next level |
|---|---|---|
| 1 Media | Close to lab-complete | The 10 s retry state, TURN in the lab, the Emergency view, the draft card, and a cause for the intermittent four-room failure. Production-complete needs devices, staging, and sample sizes. |
| 2 Voice | Partly built, unverified | The merged worker, flow-driven turns, guards, the fallback, and their gates |
| 3 Workflow | Lab-complete for its deterministic checks: 176 green on `main`, stable over 10 runs, clean health review ([E022](TEST-EVIDENCE.md#e022--layer-3-health-review-on-main)) | Still open: uploads, retrieval, photo-GPS conflicts, the tool ledger, and Postgres; Layer 2 calling the state API. Production-complete needs its staging and human gates. |
| 4 Platform | Ported, unverified | Publisher separation, eval suites for the publish gate, Postgres, trusted proxy and bounded rate limit, and its gates |

## Constraints to carry forward

- Treat this as a standalone project. The NammaKural Studio prototype's code from `58a8f0f` is reused under [D035](DECISIONS.md#d035--reuse-the-nammakural-studio-code), which revises D001's exclusion. Read that repository only.
- Reuse open-source infrastructure and upstream code. Use hosted LLMs. Sarvam is the provider baseline awaiting live qualification ([D038](DECISIONS.md#d038--sarvam-as-the-provider-baseline)); the Deepgram, OpenAI, and Cartesia adapters remain as alternatives.
- Don't demo the live call path until Layer 2 moves `voice/agents/civic.py` onto the Layer 3 state API: until then it bypasses the new consent and screen-confirmation rules.
- Use real audio and receiver-side assertions. State which path ran and what remains open. The 500 ms p95 whole-agent target is distinct from any local playback sample and from media-only production budgets.
- The product is an agent platform. Each call pins a published agent version and a runtime release, and the runtime enforces the same deadlines and safety rules for every configuration.
- Emergency guidance never depends on retrieval, the LLM, live TTS, or a network request.
- Keep one Markdown document per layer. For the user's update command, follow [Update md file system](README.md#update-md-file-system) and apply the session's new material to the existing notebook.
