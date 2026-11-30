---
id: voice-agent.layer-03-context
version: 15
content_sha256: e2970ccfe0f355a9ac7b4be72b5c3f60bda4f9d0c6f087063e74dd8fbc8e56ff
type: layer
title: Layer 3 — Shared context, workflow and actions
description: Typed speech evidence, conversation memory, workflow policy, durable actions, and the civic grievance launch workflow.
sections:
  context-shared-by-both-engines: Transcript evidence, normalization, validation, and memory.
  workflow-and-tool-policy: Permissions, exact confirmations, idempotency, and reconciliation.
  regression-targets: Stale lookups, uncertain writes, bilingual data, and handoff.
  layer-3-state-api: GrievanceSession, the snapshot Layer 2 reads, its routing data, and how to run its checks.
  vocabulary-sources: The open-dataset pipeline, its licences and gate, and the candidate LGD pack with its jurisdiction rules.
  civic-grievance-launch-workflow: Language profiles, routing, typed fields, location, uploads, draft saving, and the closing receipt.
  emergency-path: Emergency button, detection, prerecorded guidance, and caller control.
  caller-access-and-data-rules: Service identity, adult pilot, sign-in, consent, Aadhaar, and third-party data.
  knowledge-and-retrieval: Source modes, pinned and live knowledge, the 150 ms lookup, pgvector, aliases, and untrusted text.
  acceptance-fixtures: The first workflow fixture and the combined emergency, reconnect, and location-conflict fixture.
  tamil-nadu-research-data: What the research data holds, its quality, and how each file is used.
  findings-from-the-prototype: Emergency false positives and the consent word list.
---

# Layer 3 — Shared context, workflow and actions

[Notebook home](NOTEBOOK.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 2](02-call-runtime-and-voice-engines.md) · [Layer 4](04-security-observability-and-release.md)

**Status:** Built, with its deterministic checks green on branch `layer3-workflow`, 2026-11-30. The [Layer 3 state API](#layer-3-state-api) owns consent, typed fields, the draft revision, confirmations, routing from the imported research data, the emergency verdict, and Aadhaar redaction. Drafts sit in SQLite behind a store interface, and the ported orchestrator delegates to the API. Still open: uploads and document extraction, retrieval, location conflicts from photo GPS, the durable tool ledger, Postgres, and the post-call outbox's dependency on Layer 4. [D041](DECISIONS.md#d041--the-layer-3-state-api-and-the-rules-it-owns) · [E020](TEST-EVIDENCE.md#e020--layer-3-checks-green)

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

## Layer 3 state API

`GrievanceSession` (`runtime/src/voice_runtime/workflow/civic/session.py`) is the only owner of a call's state. [D041](DECISIONS.md#d041--the-layer-3-state-api-and-the-rules-it-owns) · [D042](DECISIONS.md#d042--layer-3-implementation-choices)

```text
Layer 2 ── apply(TurnEvidence, expected_revision) ──▶ GrievanceSession ──▶ Snapshot
           confirm(revision, screen|spoken)            │  consent, fields, revision, ledger
           answer_consent / withdraw_consent           │  routing (research.py), emergency
           continue_after_emergency                    ▼
                                         DraftStore (SQLite now, Postgres with Layer 4)
                                         DraftLifecycle: disconnect → 10 s grace → finalize once
```

- **Snapshot.** Draft ID and revision; consent (pending, granted, refused); each field's status and source; the next goal (consent, emergency hold, ask a field, disambiguate, confirm, closing); place candidates; the facts allowed in speech, which leave out phone, name, and any redacted value; the routing result with its data references; the emergency verdict, including why a mention was suppressed; the confirmation count for the current revision; the lifecycle; and the redactions applied on the last turn.
- **Revisions.** Any change of field values bumps the revision. A reading or confirmation for an older revision raises `StaleRevision`. Confirmations are kept per revision, so a correction leaves the new revision unconfirmed. A seal needs two confirmations of one revision, at most one from the screen.
- **Consent.** Nothing is stored before consent. Only a short, clear yes grants it. “சொல்லுங்க” and “பண்ணுங்க” ask again, and so does an answer with both a yes and a no. A refusal deletes the draft and its revisions. Emergency rules still run before consent and after a refusal.
- **Lifecycle.** The draft row is unique per call. A disconnect starts the 10 s grace window once. A reconnect, or a new worker opening the same call, resumes the same draft and cancels finalization. **End call** finalizes at once. Finalizing is idempotent and records `ready_for_review` for a sealed draft, otherwise `incomplete`.
- **Routing.** `research.py` reads the utterance into an intent, a place, the spoken location, whether that location is more precise than a town, and the road class. Places are chosen local-body names first, then district names, then sub-areas, then by earliest mention. A route is `resolved` only when the intent route is confirmed and a confirmed, unflagged channel backs it; otherwise it is `review`. No result has an LGD code, and every result reports `jurisdiction_check: not_available`.
- **Next field.** A required identifier for the selected channel comes first, then a landmark when only the town was named, then the schema's other required slots. An issue with no maintained schema goes to general review.
- **Emergency.** Rules match on word boundaries and run first on every turn and every consent answer. A hit is suppressed as `negated` only when a negator sits next to the hazard word. It is suppressed as `past` only when a past marker shares its clause and an over marker sits in that clause or the next. A suppressed hit asks whether there is danger now (`check_danger`). A classifier can escalate but never suppress. A trigger holds the draft until the caller chooses to continue, which clears it. The wording is locale data ([D045](DECISIONS.md#d045--vocabulary-as-versioned-data)).
- **Speech.** Each goal says whether its speech is `template` or `llm` and names its `template_id` ([D043](DECISIONS.md#d043--conversation-level)). `fallback_prompt(goal)` renders that template from `assets/config/prompts/civic_prompts.yaml` in the call's language profile, filling the read-back from the session's own labels. It is the exact speech for consent, read-back, the receipt, and safety, and Layer 2's fallback when the LLM misses its deadline ([D037](DECISIONS.md#d037--flow-driven-conversational-turns)). Speakable facts carry per-language labels and a `grounding` flag, which is false for the caller's raw words.
- **Sealed drafts.** After the seal, only an explicit correction changes anything. A correction is a correction verb from the locale's `correction_verbs` (“thappu”, “maathunga”, “wrong”) or a negation from `reopen_negations` (“illa”, “no”, “இல்ல”), plus a value that differs from the sealed one. A bare negation, a repeat of the sealed value, and “nandri, vera onnum illa” leave the draft sealed. A correction bumps the revision and returns to the confirm step. The seal exists only once it is saved ([D047](DECISIONS.md#d047--audit-corrections-to-the-layer-3-seam), [D042 amendment](DECISIONS.md#d042--layer-3-implementation-choices)). This holds on the state API only. In legacy mode, the old flow's slot patch can still bump a sealed revision until Layer 2 removes that mode.
- **Provenance.** Each snapshot and stored draft carries `turn_id`, `agent_version`, and the locale, vocabulary, research data, overlay, and prompt versions ([D045](DECISIONS.md#d045--vocabulary-as-versioned-data)). `workflow/protocol.py` defines the generic `SessionProtocol` and `DomainPlugin`, with the civic workflow as the first plug-in ([D044](DECISIONS.md#d044--engine-and-definition-split)).
- **Legacy mode.** The orchestrator's sessions keep the ported flow's goals until Layer 2 moves to the seam. Layer 2 still decides consent with its own word list and still sends a screen confirmation as the spoken word “உறுதி”. So the consent and screen rules hold on the live path only after that move.

Run the checks from `runtime/`. They need no lab or providers:

```powershell
uv run --locked pytest -q -m layer3 tests/acceptance/layer3
```

Re-import the research data from a local NammaKural clone, which is only read:

```powershell
uv run --locked python scripts/import_tn_research.py --repo D:/NammaKural
```

## Vocabulary sources

Under [D048](DECISIONS.md#d048--open-dataset-vocabulary-pipeline). LGD is built as a candidate pack on `layer3-vocabulary`; the other sources are not started. An offline builder turns open datasets and the project's own calls into **candidate** vocabulary packs. A candidate becomes a versioned pack only through the gate below ([D045](DECISIONS.md#d045--vocabulary-as-versioned-data), [D046](DECISIONS.md#d046--gated-improvement-loop)).

| Source | What it gives | Licence |
|---|---|---|
| LGD (Local Government Directory) | Official codes for districts, local bodies, and villages, and their names. This fills `lgd_code` and lets routing report a real jurisdiction check. | LGD copyright policy: reproduce accurately, not in a derogatory way, and acknowledge the source |
| Wikidata | Labels and aliases for places, departments, and schemes, in Tamil and English | CC0 |
| AI4Bharat Aksharantar | Word pairs for transliterating between Tamil script and romanized Tamil | Per the dataset card: CC0 for IndicCorp, Samanantar, and existing sources, CC-BY for the AK-* sets; Wikidata pairs taken as CC0 ([D052](DECISIONS.md#d052--reviewed-joins-and-aksharantar-aliases)) |
| Google Dakshina | Tamil romanization pairs, as a second transliteration source | CC BY-SA; its pairs inside Aksharantar are dropped ([D052](DECISIONS.md#d052--reviewed-joins-and-aksharantar-aliases)) |
| AI4Bharat IndicVoices | Tamil speech for WER sets and spoken variants of place and issue words | Confirm before import |
| The project's own calls | Misheard words, reviewer corrections, and failures, through the [D046](DECISIONS.md#d046--gated-improvement-loop) loop | Project data under the privacy rules; redacted |

OpenStreetMap-derived data is ODbL share-alike, so it stays in a separate pack and is never merged into the others.

- **Provenance.** Every entry records its source, licence, version or retrieval date, and how it was transformed, as in the research data's manifest.
- **Uses.** Packs feed three things: per-call speech-to-text keyterms for the current goal, entity aliases for the router, and TTS pronunciations for place and office names.
- **Role.** Understanding stays LLM first. A pack only adds candidates and hints. It never blocks a field, a place, or a route, and safety lists stay recall first and escalate only.
- **Gate.** A pack ships only when its paired tests pass and a WER comparison on held-out speech shows a gain with no new false matches. It is then pinned per agent version, and the snapshot's `versions` records it.
- **Order.** LGD comes first, because it closes the jurisdiction-code gap. Wikidata aliases and transliteration follow, then IndicVoices WER sets, then call-derived candidates.
- **Built: the candidate LGD pack.**
  - **Pack.** `lgd_tn` 2026-11-30 lives in `workflow/civic/assets/data/vocab/lgd_tn/` with status candidate. It holds 33,079 entries, gzipped to 0.89 MB, built at `fef08d9`.
  - **Gaps and open items.** The manifest lists the gap (Gandarvakottai, no district), the union cross-check, and the open items: 1,689 villages not in the block report, 36 multi-union blocks, and 141 villages with no panchayat.
  - **Review list.** `join_review.json` held the 25 research bodies that waited for the owner's review. The owner's decisions are in `reviewed_joins.json`, and pack `2026-11-30.1` has 158 joins with none left in review. Namakkal and Tiruvannamalai keep an open kind conflict and go to review ([D052](DECISIONS.md#d052--reviewed-joins-and-aksharantar-aliases)).
  - **Newer versions.** `2026-11-30.2` adds 10,225 Tamil-script recognition aliases from Aksharantar. `2026-11-30.3` adds Tamil aliases for the research gazetteer's localities in `locality_aliases.json`. Both are candidates ([D052](DECISIONS.md#d052--reviewed-joins-and-aksharantar-aliases), [D053](DECISIONS.md#d053--district-file-alias-guard-and-locality-aliases)).
  - **Use.** A session uses the pack only through `CivicPlugin(lgd=shared_index(path))`. The default session and every live agent are unchanged.
  - **Evidence.** [E023](TEST-EVIDENCE.md#e023--lgd-downloads-reader-and-candidate-pack) · [E024](TEST-EVIDENCE.md#e024--lgd-jurisdiction-routing) · [E028](TEST-EVIDENCE.md#e028--reviewed-joins-aksharantar-the-hosur-guard-and-locality-aliases)
- **Jurisdiction check.** With a pack, routing reports one of four results:
  - `matched`: the LGD body's district and type agree with the place.
  - `mismatch`: they disagree, or the block report disagrees with the panchayat's union.
  - `ambiguous`: one name fits several places. The result names the options and says what to ask, the district first and then the panchayat.
  - `not_available`: no pack, an unjoined body, or a recorded gap.

  Only `matched` leaves the route's status unchanged ([D049](DECISIONS.md#d049--lgd-routing-implementation-choices)). A place name that names a different LGD local body than the research mapping gives is a `mismatch` (`name_names_other_body`), never `matched`. An audit of the district file found 24 such entries; only Hosur is corrected, and the rest wait for the owner ([D053](DECISIONS.md#d053--district-file-alias-guard-and-locality-aliases)).
- **Open: locality resolution.** The research gazetteer's 27 localities now have Tamil aliases (pack `2026-11-30.3`), so பீளமேடு with கோவை reaches Coimbatore; alone it is ambiguous and asks for the district ([D053](DECISIONS.md#d053--district-file-alias-guard-and-locality-aliases)). LGD has no locality level inside a town. A neighbourhood such as Thiruvanmiyur resolves only to its urban local body, GCC (LGD 252294). Localities will come from a separate pack later, with its own sources and licences ([D048 amendment](DECISIONS.md#d048--open-dataset-vocabulary-pipeline)).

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
- **Layer 3 acceptance checks.** `runtime/tests/acceptance/layer3/` covers the 16 routing cases, the draft lifecycle under a fake clock, revision-bound confirmation, the emergency rules in Tamil, English, and Tanglish, Aadhaar redaction, consent, and the research data's provenance. Each file's docstring names the bug it catches. [E019](TEST-EVIDENCE.md#e019--layer-3-checks-red-on-the-ported-code) · [E020](TEST-EVIDENCE.md#e020--layer-3-checks-green)
- **Open from the studio port.** `workflow/postcall/` imports the Studio database and case transitions from `studio_platform/studio/`, a Layer 3 to Layer 4 dependency. Move the case store into `workflow/` in the redesign. Post-call outbox delivery, retries, and the sweeper are unverified ([E016](TEST-EVIDENCE.md#e016--studio-code-port-verification)).
- **Research data.** Imported on 2026-11-30 into `assets/data/tn_research/2026-11-29/` with `MANIFEST.json`. See [Tamil Nadu research data](#tamil-nadu-research-data).

## Tamil Nadu research data

From NammaKural branch `voice/grievance-e2e-flow-v1`, assessed and imported on 2026-11-30 by `runtime/scripts/import_tn_research.py`. The manifest records each file's repository, commit, path, source and output SHA-256, `checked_on` date, and transforms. The data stays under the directory owner's review. [D039](DECISIONS.md#d039--tamil-nadu-research-data-as-layer-3-data) · [D042](DECISIONS.md#d042--layer-3-implementation-choices)

- **Districts.** The 47 spellings map to the 38 district names, and each row keeps `district_raw`. Theni-Allinagaram is a municipality's name; its 6 rows map to Theni. The 4 Tiruppattur rows are Ambur, Jolarpet, Tirupathur, and Vaniyambadi, all in Tirupathur district. The 44 statewide rows have no district.
- **Review.** The 35 unconfirmed channels and 17 unconfirmed routes go to review. The road-damage split turns the draft's 85 routes into 95. 26 of the 35 unconfirmed channels are district “Monday grievance day” rows that cite `tiruvallur.nic.in` for districts other than Tiruvallur; they are also flagged `source_mismatch`. The 60 of 132 form fields with no known `required` flag stay `unknown`.

| File | Contents | Quality | Use |
|---|---|---|---|
| Intent routing draft (`b532d8c`) | 17 intents with Tamil and English keywords; routes per local-body type (GCC, corporation, municipality, town and village panchayat); per-intent slot asks with `required_for` per channel; 19 channel contracts with 132 form fields | 17 of 85 routes are marked UNCONFIRMED. 60 of 132 fields have an unknown `required` flag. One intent, `live_wire_fallen_pole`, is P0. | Complaint schemas, routing rules, and the turn contract's next field to ask |
| Channel directory (`d6a7928`) | 358 public channels with source URL, `checked_on`, `open_without_login`, and `agent_use` (221 submit with mandate, 117 tell the citizen, 20 prefilled handoff) | 323 confirmed and 35 not. The district field has 47 distinct values for 38 districts, so names need normalizing. | The versioned routing directory and the honest closing |
| Routing golden cases (`194ab94`) | 16 cases, for example Madurai garbage is not Chennai, Hosur is a corporation, Tambaram is not GCC, no invented ward for a village, a live wire in Trichy is P0, and a ration complaint asks for no Aadhaar | They assert routes and slots, not wording | Seed acceptance checks |
| Live golden cases (20) and analytics golden cases (35) | Utterances from earlier calls | Slot and district expectations are reusable; `fsm_state` and spoken-text assertions are not | Utterances and slot expectations only |
| Telemetry events (2,129) | Redacted timing events from older builds | Partial build attribution | A latency baseline only |

## Findings from the prototype

Observed in the prototype before the port ([E017](TEST-EVIDENCE.md#e017--prototype-review-of-nammakural-studio)), so they apply to the ported `workflow/civic` code until fixed:

- The emergency rules matched keywords on word boundaries without negation or tense, so a past fire that is now out and “fire illa, street light dhaan problem” both triggered P0 fire. Layer 3 fixed this on 2026-11-30, with negated and past-tense checks in Tamil, English, and Tanglish ([E020](TEST-EVIDENCE.md#e020--layer-3-checks-green)).
- The consent word list accepted “சொல்லுங்க” (go ahead) as a yes. Layer 3's consent no longer does. Layer 2's own list still does until Layer 2 calls the session.
