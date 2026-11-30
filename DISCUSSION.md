---
id: voice-agent.discussion
version: 9
content_sha256: 4cc3af268f7876be90186a622043abdeedc810737ede23b26c14d433cac29d3e
type: discussion-notes
title: Discussion notes
description: Subject index of brainstormed designs, use cases, and examples.
sections:
  product-and-conversation: Caller jobs, flow rules, prompts, and conversation repair.
  media-speech-and-voice-engines: WebRTC, SIP, audio front end, barge-in, and both engines.
  recognition-vocabulary-and-normalization: WER, fillers, code-switching, accents, and vocabulary sources.
  live-context-memory-and-tools: Typed context, sourced knowledge, tools, and the Wednesday correction.
  latency-observability-and-testing: Response budgets, call tracing, and synthetic regression design.
  reliability-governance-and-releases: Fallbacks, identity, privacy, and operator release controls.
---

# Discussion notes

[Notebook home](NOTEBOOK.md) · [Current state](STATE.md) · [Decision log](DECISIONS.md)

This is a topic index of the conversation. Use the layer documents for detailed design and the test evidence for verified results.

## Product and conversation

- Start with one caller job. Booking and support were early examples. The launch job is a Tamil Nadu civic grievance draft for internal review. [D025](DECISIONS.md#d025--tamil-nadu-civic-grievance-launch-workflow)
- Positioning against integrated voice-agent platforms such as ElevenLabs: competing head-on on voice quality and time to market is unrealistic. The design can win on correctness (exact readbacks, revision-bound confirmations, idempotent actions), on Indian code-switching and data residency, and on vendor control. Those strengths are less visible to buyers than voice quality and turn-taking.
- Identify the automated assistant, collect several details from one answer, ask focused repair questions, and use the caller's language preference. State the outcome or next step. Transfer with verified context when needed.
- The workflow defines prerequisites, allowed tools, transitions, and confirmation. The dialogue policy chooses wording and question order. Turn-taking decides when the agent listens, speaks, pauses, or yields.
- Use system prompts for general behavior, flow prompts for the current objective, and flow config for enforced rules. Tune eagerness, semantic endpointing, interruption policy, and generation temperature independently. Log the effective settings per turn.

## Media, speech and voice engines

- Browser or mobile uses WebRTC. Phones use PSTN, a SIP trunk, and RTP. The transport needs support for inbound and outbound calls, DTMF, transfer, and hang-up. Warm handoff passes verified context and keeps the caller connected until the transfer succeeds.
- Launch app calling first and qualify carrier calls for the phone release. Start relay qualification with LiveKit Cloud TURN. Consider Cloudflare TURN if staging data gives a reason to change providers. [Launch scope](DECISIONS.md#d014--ship-app-calling-first)
- Poor-link and interruption failures can look alike to a caller. Start with a deterministic audio responder to isolate media drops. Repeat with the hosted cascade and record whether silence came from the link, turn detection, ASR, the model, TTS, or canceled playback. Include speaker echo, a genuine interruption, and a late canceled reply in the same failure sequence. [Interaction checks](02-call-runtime-and-voice-engines.md#app-calling-under-interference)
- Prepare timestamped audio frames for STT and voice activity detection. Evaluate resampling, browser echo cancellation, optional suppression and gain changes against speech preservation. Keep listening during playback. Measure at the receiving endpoint and test phones on speaker.
- Barge-in takes the floor. A short “no” can be a correction. “Mm-hmm” can be a backchannel and carries no booking confirmation. A cough or false interruption may justify resuming once. The agent can give sparse listening feedback. Use audio timing and partials for speed, and finals for meaning.
- The two voice engines share a playback gate. Exact readbacks, confirmed outcomes, and fallbacks use controlled speech. The cascade offers direct control over STT, LLM, and TTS. The hosted native challenger must show measurable benefit in latency, naturalness, or cost with equivalent correctness. Test both on the same media, workflow, and backend.

- Signaling can stay up while media dies. The LiveKit client then waits for ICE to fail before reconnecting, which can leave a caller on dead air under a **Connected** label for half a minute. The console now watches inbound transport bytes and says so within a few seconds. An open question is whether the stall threshold false-triggers on weak mobile links, and whether the app should also hasten SDK recovery. [D017](DECISIONS.md#d017--watch-for-dead-air-in-the-app)
- One lab outage replayed a short burst of a reply that had finished before the link returned. If retransmitted packets can play after a gap, the Layer 2 playback gate must also be able to discard stale agent audio after reconnect, not only on barge-in. [E011](TEST-EVIDENCE.md#e011--react-call-link-drop-before-the-watchdog)

- On a 64 kbit/s link, the agent's speech audio with RED nearly fills the link and nothing adapts its bitrate, so a standing queue adds about a second to every reply. Options to test include dropping RED or lowering the Opus bitrate when the client measures a weak link, and refusing or warning below a supported minimum. [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss)
- Under repeated burst loss, caller audio reached the Python RTC receiver about 0.9 s late, while the browser's receive leg stayed fast. If the agent's own receiver buffers this way, the agent hears the caller late, and turn latency grows without any visible network problem. Confirm it with receiver statistics before tuning anything. [E015](TEST-EVIDENCE.md#e015--shaped-caller-media-bandwidth-jitter-and-burst-loss)

## Recognition, vocabulary and normalization

- Give providers a common STT event contract for speech start and end, partials, stable segments, errors, and closure. Carry segment and revision IDs and audio timestamps. Treat confidence, word timing, and endpoint hints as optional capabilities. A final segment can arrive before the caller has finished the turn.
- Preserve fillers and false starts when emitted. Derive pauses, overlap, hesitation, and backchannels from audio and context. Preserve corrections, negation, and hedges during normalization. For “Tuesday at two—actually, Wednesday, around three,” mark Tuesday superseded and Wednesday approximate.
- Measure raw and normalized word error rate with a shared scoring policy. Score critical entities and negation separately, along with partial latency, revision churn, and downstream task success. Document how script variants and romanization are scored.
- Test code-switching within a sentence, authentic regional accents, regional number words, and mixed-script names. Check that TTS pronounces them naturally. Tamil, English, and Tamil–English are now the primary launch profiles. Hindi–English, Kannada–English, and Telugu–English are secondary profiles, each with its own fixtures.
- Use AI4Bharat IndicVoices for speech and spoken variants, Wikidata's CC0 labels and aliases for public entities, and the first-party catalog for domain terms. Version canonical IDs, source provenance, native script, romanized aliases, and useful pronunciations. For example, Thiruvanmiyur, Tiruvanmiyur, and திருவான்மியூர் can resolve to one place ID. Promote verified corrections only after paired tests show a gain without increasing similar-sounding false matches. [IndicVoices](https://huggingface.co/datasets/ai4bharat/IndicVoices/blob/main/README.md) · [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata%3ALicensing)

## Live context, memory and tools

- Run extraction and validation alongside the dialogue. Send fresh context back to the runtime as fields change. Wait for context when the response depends on it. Ask for a precise clarification, offer actual alternatives from a tool, or read back the exact value before acting.
- Separate recent conversation and playback history, typed working state, and sourced knowledge or live tool results. Keep verified fields and committed actions in structured state when summarizing. Prefetch likely knowledge where safe. Tag results with source, retrieval time, and the state revision they used.
- Tools can fetch knowledge, use a read-only browser, run business actions, and manage calls. End a call after goodbye playback. Handle a late read by canceling or discarding stale results. For an uncertain write, reconcile the original idempotency key before retrying. Pass a concise verified handoff.
- Key regression scenario. During a Tuesday readback, the caller says “mm-hmm” and later “Actually, Wednesday” or “No, Wednesday.” Yield on the correction, clear old playback, invalidate the Tuesday confirmation, ignore a late Tuesday lookup, and only book Wednesday after explicit confirmation. Check behavior, receiver audio, and one backend write.

## Latency, observability and testing

- Keep audio cut-off and prepared acknowledgments available in the runtime. Warm model connections, overlap safe work, and cancel obsolete drafts. Measure first useful audible response and substantive answer independently. Avoid masking bad turn-taking with an acknowledgment or an aggressive end-of-turn threshold.
- The planning examples used 440 ms for a fast turn and 1,100 ms when media, endpointing, model generation, and synthesis were all slower. These were illustrative totals. Use paired browser runs to measure the relay delta, and use the hosted workflow test to measure the full response distribution. [Layer 1 next steps](01-media-and-audio-front-end.md#next-steps-for-app-calling)
- Trace media, network quality, STT revisions, VAD decisions, typed state changes, LLM first token and speakable phrase, tool queue and result, TTS first chunk, and actual receiver playback. Use OpenTelemetry spans for duration and events for state decisions. Join by call ID, turn ID, and context revision. Measure p50, p95, p99, and deadline misses by channel and turn type. Count timeouts as misses.
- A useful debugger aligns the audio timeline with decisions, context, tool outcomes, and playback. Preserve redacted failure fixtures. Replay recorded or sandbox tool outcomes so debugging cannot repeat a live action.
- Run fixed replays and adaptive callers with goals, corrections, interruptions, accents, realistic timing and noise. Discover failures, save audio and seeds, promote cases to regression, and compare the same calls against the current release. Keep a holdout set. Score task correctness, exact entities, naturalness, turn-taking, deadline misses, and cost per successful call.

- Launch risks raised in planning, still unmeasured:
  - The 200 ms device-inclusive media budget may miss on lower-end Android, where output buffering alone can use much of a leg.
  - The stage timeouts of 300, 400, and 200 ms sum to the 900 ms gate, so they work only as ceilings. Typical stage p95s must sit far below them.
  - A filing guard that holds complete clauses costs more in verb-final Tamil than in English. It needs per-language latency and miss rates.
  - A hosted query embedding from Mumbai may use most of the 150 ms retrieval deadline. A local embedding model is the alternative.
  - UDP-blocked networks may push setup past 5 s while the connection falls back to TURN over TCP or TLS.
  - Proving 0.1% one-way audio needs about 3,000 clean connected calls, so the sample has to be automated.

- Planning estimates from 2026-11-30, not commitments: about 2 to 3 weeks to a recorded demo of 5 to 9 flows on the ported code, with Layer 2 latency as the gate for everything after it. Application code at launch is expected around 10,000 to 13,000 lines plus 6,000 to 9,000 lines of tests. Two ported modules already exceed a reviewable size: `studio_platform/studio/app.py` (982 lines) and `workflow/civic/core/orchestrator.py` (848). Size limits per module and per layer, and porting the prototype's `dead_code.py`, were proposed for the codebase-health skill but not decided.
- Loop engineering was deferred. Unattended agent loops need executable checks: rules written as Given/When/Then, asserted at the boundary the caller sees, run against a faked world (fake clock, scripted providers), with a binary threshold and proof that the check fails on its bug. Acceptance checks stay read-only to the implementing agent, and a holdout set catches tuning to visible examples.
- The prototype's tests were not ported because they would pull the redesign back toward the finite-state flow. Checks that survive a redesign assert routes, slots, state, and side effects, never reply wording.

## Reliability, governance and releases

- Bound dependency waits and concurrent calls. Use prepared fallback audio, warm backup providers where applicable, and handoff or callback. Restore verified state after reconnect, re-ask interrupted confirmations, and reconcile writes. Drain on deploy and route overflow deliberately.
- Verify caller identity, authorize the action, and confirm exact details as separate checks. Treat caller ID as a hint. Use a call-scoped verification result. Scope tools and web browsing, defend against untrusted input, restrict destinations, and enforce rate limits and opt-outs. Keep sensitive values out of model context and telemetry where possible.
- Abuse test examples include account probing, a retrieved page trying to trigger an unauthorized transfer, and a caller correcting a detail during confirmation. Check what the caller heard and what the backend denied, disclosed, or committed.
- Map data sent to each provider, provider retention and region, and requirements for disclosure, consent, recording, opt-out, access and deletion by market and use case. Scope recording/transcript access and audit sensitive operations. The India launch follows the DPDP Act and Rules, subject to the privacy owner's review. [D027](DECISIONS.md#d027--caller-access-consent-and-honest-closing)
- Put live health, audio and trace debugging, replay, release diffs, review, canary, rollback, and audit in the operator studio. Pin each call to an immutable pipeline release. Version event schemas independently. Record model revision when available because hosted aliases can change. Keep audited emergency controls available on active calls.
- The developer loop is edit, call, inspect, replay, release. Review changes to write permissions, confirmation policy, and retention. Compare canaries by channel, workflow, and language. Roll back new calls while active calls stay pinned, subject to emergency controls.
