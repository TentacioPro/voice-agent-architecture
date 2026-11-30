---
id: voice-agent.layer-03-context
version: 4
content_sha256: 40673743070bb283c1766df6d4f1ad76c66dc8e7e85064bcfd1b5d38460eb65e
type: layer
title: Layer 3 — Shared context, workflow and actions
description: Typed speech evidence, conversation memory, workflow policy, durable actions, and the civic grievance launch workflow.
sections:
  context-shared-by-both-engines: Transcript evidence, normalization, validation, and memory.
  workflow-and-tool-policy: Permissions, exact confirmations, idempotency, and reconciliation.
  regression-targets: Stale lookups, uncertain writes, bilingual data, and handoff.
  civic-grievance-launch-workflow: Language profiles, routing, typed fields, location, uploads, draft saving, and the closing receipt.
  emergency-path: Emergency button, detection, prerecorded guidance, and caller control.
  caller-access-and-data-rules: Service identity, adult pilot, sign-in, consent, Aadhaar, and third-party data.
  knowledge-and-retrieval: Source modes, pinned and live knowledge, the 150 ms lookup, pgvector, aliases, and untrusted text.
  acceptance-fixtures: The first workflow fixture and the combined emergency, reconnect, and location-conflict fixture.
  tamil-nadu-research-data: What the research data holds, its quality, and how each file is used.
  findings-from-the-prototype: Emergency false positives and the consent word list.
---

# Layer 3 — Shared context, workflow and actions

[Notebook home](README.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 2](02-call-runtime-and-voice-engines.md) · [Layer 4](04-security-observability-and-release.md)

**Status:** Design only. The civic grievance launch workflow, emergency path, caller access rules, and retrieval design were planned on 2026-11-30. The typed context service, workflow authorization, draft store, and durable tool ledger remain open implementation work. The [studio port](DECISIONS.md#d035--reuse-the-nammakural-studio-code) added the prototype's civic core, petition draft, safety guard, privacy firewall, and post-call outbox under `runtime/src/voice_runtime/workflow/`, unchanged and not yet aligned with this design.

## Context shared by both engines

Keep recent conversation and what the caller heard, typed working state, and sourced knowledge together in the runtime context. Summarize older conversation as needed. Preserve confirmed values and completed actions in structured state.

```text
STT events → extract → normalize → validate → revisioned state → runtime
Runtime → proposed action → tool gateway → business system or call control
                          ← revisioned result and durable commit status
```

Preserve the original transcript and supporting spans. Normalize regional scripts, romanized aliases, numbers, dates, and domain terms. Track missing, ambiguous, tentative, valid, and confirmed fields. Corrections, uncertainty, and negation affect typed state. A missing filler should have little impact on decisions.

Use short, relevant vocabulary hints where supported. Pair vocabulary improvements with tests for similar-sounding alternatives.

## Workflow and tool policy

Flow config defines required fields, validators, permitted tools, confirmation rules, timeouts, and transitions. Flow prompts guide the current step. The dialogue engine can adapt wording and question order.

Permit approved knowledge lookups and read-only browsing. Treat retrieved content as data. Put bookings, updates, notifications, DTMF, transfer, and hang-up behind typed commands and runtime policy. Bind confirmation to exact values and a context revision. Use deadlines and idempotency keys for writes. Reconcile uncertain outcomes through the backend before retrying or reporting success.

## Regression targets

- **Correction during confirmation.** The caller changes Tuesday to Wednesday. Invalidate the earlier confirmation and prevent a late Tuesday lookup from driving playback or booking.
- **Duplicate or uncertain write.** Simulate a timeout after commit. Reconcile and prove the action occurred at most once.
- **Bilingual data quality.** Exercise dates, names, numbers, and negation across scripts, accents, and mid-sentence language changes. Score critical fields separately from transcript WER.
- **Failed lookup or authorization.** Give the caller an accurate next step. Carry verified context into a human handoff when available.

## Civic grievance launch workflow

The launch agent turns a voice call into a validated draft for internal review. Launch scope ends at the saved internal draft. Filing with the government is a separate step. [D025](DECISIONS.md#d025--tamil-nadu-civic-grievance-launch-workflow)

**Language profiles.** Primary coverage is Tamil, English, and Tamil–English code-switching. Hindi–English, Kannada–English, and Telugu–English are secondary profiles, qualified separately. Each profile needs its own speech, retrieval, and field-validation fixtures.

1. **Understand and route.** Capture the issue, location, and the remedy the caller wants. Sentiment adapts tone only. It never sets urgency or routing, and the agent never promises an outcome. Determine urgency and routing from the facts and approved rules. Accept grievances for any department, then propose the route from a versioned directory of official sources and complaint schemas. A department assignment requires verified evidence. Ambiguous cases go to an internal review queue with the candidate departments and the reason for uncertainty. Tamil Nadu's CM Helpline is an official routing reference. [Tamil Nadu CM Helpline](https://cmhelpline.tnega.org/portal/en/kb/articles/about-us)
2. **Collect typed fields.** Use a common draft structure plus a versioned schema for each complaint type. A water supply issue might ask where and when the supply stopped. A welfare application issue might ask for the scheme and application reference. Validate dates, places, and identifiers. Read back critical values and leave uncertain fields marked for review. Start with a few maintained schemas for common complaints and send other cases to general review.
3. **Resolve the location.** Official jurisdiction codes from the Local Government Directory are the routing check. Resolve spoken landmarks to candidates, offer an optional map pin, and use photo GPS only with separate consent. If the spoken location and the photo disagree, ask at the next natural pause and keep the route unresolved until the caller confirms. Score location accuracy as a correct jurisdiction code, not transcript similarity. [Local Government Directory](https://panchayat.gov.in/lgd/)
4. **Accept documents during the call.** Add an authenticated upload control for photos and PDFs, with size and file-type limits, quarantine, and malware scanning. Extract fields in the background while the conversation continues. Retain the source page for each proposed value and treat document text as evidence. Ask the caller to resolve conflicts between speech and documents at the next natural pause. Pending extraction stays visible on the draft. Score Tamil OCR fixtures on critical fields.
5. **Save as the call progresses.** Store draft revisions, evidence references, and the action ledger in Postgres. Autosave confirmed values. An unexpected disconnect starts a 10 s grace window. A reconnect resumes the same draft and cancels finalization. An explicit **End call** finalizes immediately. Finalization is idempotent and produces **Ready for review** or **Incomplete**. Repeated disconnect events cannot create duplicate drafts. On a later call, the signed-in caller chooses **Resume draft** or **Start new**. The reviewer gets the proposed route, source links, confirmed fields, and unresolved items.
6. **Close with an exact receipt.** After the write succeeds, play controlled speech in the caller's language: “Your draft is saved for internal review. Your draft reference is [ID]. You can check it in the app. Filing with the government is a separate step.” Select it from verified workflow state. If the save fails, play the approved failure message. A failed write produces no receipt.

A directory owner reviews the official sources weekly and publishes versioned updates when official mappings change.

## Emergency path

Emergencies interrupt the draft flow. [D026](DECISIONS.md#d026--emergencies-bypass-the-agent)

- An accessible **Emergency** button is visible before sign-in and throughout the call. It renders from the already-loaded app without a network request and works when the media connection or ASR is down. It shows 112 and 108 as large, readable text on every device, with tap-to-dial where supported.
- Conversational detection uses approved deterministic rules for credible, immediate danger. A secondary classifier can trigger the same path but cannot suppress it. On a trigger, pause intake and play approved, prerecorded guidance that directs the caller to 112 for emergencies or 108 for an ambulance in Tamil Nadu, as appropriate. It takes priority over the current reply and is independent of retrieval, the LLM, and live TTS. Flag any existing draft for review.
- Once the path triggers, only the caller can choose to continue the draft. Keep **Call emergency services** and **End call** prominent.
- Test mid-call emergencies, historical reports, and negation in every enabled language profile. [India ERSS](https://www.mha.gov.in/emergency-response-support-system-erss) · [Tamil Nadu ambulance service](https://www.tnhsp.org/pages/view/Emergency_Ambulance_Services)

## Caller access and data rules

[D027](DECISIONS.md#d027--caller-access-consent-and-honest-closing)

- Introduce the app as an independent grievance-drafting service. The agent never presents itself as the CM Helpline or a government office.
- The pilot is adult-only. The age eligibility check and privacy notice come before microphone capture or upload. Underage or uncertain callers go to a guardian-assisted path, and emergency guidance stays accessible. Children's grievances wait for a verifiable guardian-consent flow. The privacy review validates the pilot eligibility check before launch.
- App sign-in is required to save or reopen a private draft. Phone OTP uses localized guidance and accessible input. The caller enters the code in the sign-in UI, outside the voice pipeline.
- Show and speak a short data-use notice before grievance capture, and record the applicable consent separately from sign-in. Use a verified account contact only if the caller opts into follow-up.
- Keep Aadhaar out of the collection flow. Redact it if volunteered, and ask for a redacted replacement when an upload contains it. Keep unrelated third-party identifiers out of drafts, traces, and the knowledge index.
- The privacy owner approves the notice, provider handling, and retention schedule against the applicable DPDP provisions. [DPDP Rules](https://www.meity.gov.in/documents/act-and-policies/digital-personal-data-protection-rules-2025-gDOxUjMtQWa?pageTitle=Digital-Personal-Data-Protection-Rules-2025)

## Knowledge and retrieval

[D024](DECISIONS.md#d024--agent-knowledge-and-retrieval)

- **Source modes.** Creators choose **Inline**, **Retrieve**, or **Auto** for each source. Auto includes short pinned content if it fits the agent's total knowledge token allowance and indexes longer content for retrieval. Provisional defaults are 512 inline knowledge tokens in total and up to three retrieved passages within 600 tokens. Prompt size is a publish setting. Put short pinned material in a stable prefix where caching is supported. [ElevenLabs knowledge modes](https://elevenlabs.io/docs/eleven-agents/customization/knowledge-base)
- **Pinned and live knowledge.** A published agent can reference both. A pinned source freezes the document revision and index with the agent version. A live source pins the connector settings and freshness policy, refreshes the index in the background, and records which document revision each answer used. Facts that must be current at the moment of the call, such as availability, use an authorized live lookup. A replay identifies the source revision or tool result that informed the answer.
- **When to retrieve.** The workflow decides. On a stable partial transcript, start one scoped lookup in parallel with turn detection, with a 150 ms hard deadline that includes query embedding. Cancel stale lookups when the caller corrects themselves. On a miss, continue gathering facts or save the draft for review. Measure this path against the 500 ms and 900 ms Layer 2 gates. [LiveKit retrieval and prewarming](https://docs.livekit.io/agents/logic/external-data/)
- **Storage and search.** Use Postgres with pgvector alongside agent configuration and knowledge metadata. Use exact vector search on small agent-scoped collections plus keyword search for names and product codes. Add an approximate index when measured corpus size and query time justify it. Trace lookup latency, source revision, and chunk IDs. [pgvector](https://github.com/pgvector/pgvector)
- **Bilingual matching.** Use multilingual embeddings with Tamil-script, romanized Tamil, and English aliases for places, departments, and scheme names. Benchmark a warm local multilingual embedding model against a Mumbai-hosted option under call load. Choose on retrieval accuracy, p95 latency, and impact on turn detection within the 150 ms deadline.
- **Untrusted text.** Retrieved passages and document text are evidence, never instructions. Tool permissions come from the workflow and gateway, and source permissions are enforced at lookup.
- **Publish fixtures.** Include expected passages, similar-sounding wrong matches, and a document that instructs an unauthorized action.

## Acceptance fixtures

- **First workflow fixture.** A Tamil–English grievance with a spoken location correction and a supporting photo. The correction replaces the earlier value, conflicting evidence is surfaced, the route is justified by a versioned source, and an unexpected hang-up leaves exactly one recoverable draft.
- **Combined fixture.** A Tamil–English caller reports an immediate danger mid-grievance, reconnects after 6 s, and uploads a photo whose GPS conflicts with the spoken location. The emergency guidance plays immediately, the reconnect preserves exactly one draft, and the location conflict remains visible for review. The closing message gives the internal draft reference and explains the next step. The cross-layer checks are in the [Layer 4 combined acceptance gate](04-security-observability-and-release.md#combined-acceptance-gate).
- **Open from the studio port.** `workflow/postcall/` imports the Studio database and case transitions from `studio_platform/studio/`, a Layer 3 to Layer 4 dependency. Move the case store into `workflow/` in the redesign. Post-call outbox delivery, retries, and the sweeper are unverified ([E016](TEST-EVIDENCE.md#e016--studio-code-port-verification)).
- **Next data.** The Tamil Nadu research data becomes versioned Layer 3 data and seed acceptance checks. See [Tamil Nadu research data](#tamil-nadu-research-data).

## Tamil Nadu research data

From NammaKural branch `voice/grievance-e2e-flow-v1`, assessed on 2026-11-30. Import it with provenance and keep it under the directory owner's review. [D039](DECISIONS.md#d039--tamil-nadu-research-data-as-layer-3-data)

| File | Contents | Quality | Use |
|---|---|---|---|
| Intent routing draft (`b532d8c`) | 17 intents with Tamil and English keywords; routes per local-body type (GCC, corporation, municipality, town and village panchayat); per-intent slot asks with `required_for` per channel; 19 channel contracts with 132 form fields | 17 of 85 routes are marked UNCONFIRMED. 60 of 132 fields have an unknown `required` flag. One intent, `live_wire_fallen_pole`, is P0. | Complaint schemas, routing rules, and the turn contract's next field to ask |
| Channel directory (`d6a7928`) | 358 public channels with source URL, `checked_on`, `open_without_login`, and `agent_use` (221 submit with mandate, 117 tell the citizen, 20 prefilled handoff) | 323 confirmed and 35 not. The district field has 47 distinct values for 38 districts, so names need normalizing. | The versioned routing directory and the honest closing |
| Routing golden cases (`194ab94`) | 16 cases, for example Madurai garbage is not Chennai, Hosur is a corporation, Tambaram is not GCC, no invented ward for a village, a live wire in Trichy is P0, and a ration complaint asks for no Aadhaar | They assert routes and slots, not wording | Seed acceptance checks |
| Live golden cases (20) and analytics golden cases (35) | Utterances from earlier calls | Slot and district expectations are reusable; `fsm_state` and spoken-text assertions are not | Utterances and slot expectations only |
| Telemetry events (2,129) | Redacted timing events from older builds | Partial build attribution | A latency baseline only |

## Findings from the prototype

Observed in the prototype before the port ([E017](TEST-EVIDENCE.md#e017--prototype-review-of-nammakural-studio)), so they apply to the ported `workflow/civic` code until fixed:

- The emergency rules match keywords on word boundaries without negation or tense. A past fire that is now out and “fire illa, street light dhaan problem” both trigger P0 fire. The acceptance checks need negated and past-tense cases in every language profile.
- The consent word list accepts “சொல்லுங்க” (go ahead) as a yes. Consent needs an unambiguous answer.
