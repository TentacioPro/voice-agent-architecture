---
id: voice-agent.layer-02-runtime
version: 6
content_sha256: 5db216d4de41a9437c255e55a16035afb42323933810af4a6d862bed28361805
type: layer
title: Layer 2 — Call runtime and voice engines
description: Streaming cascade, speech-native challenger, turn-taking, and controlled playback.
sections:
  scope-and-voice-engines: Responsibilities and the three speech paths.
  launch-decisions: Latency gates, cascade budget, provider routes, interruption, stage timeouts, failure behavior, filing guard, and pinned agent configuration.
  flow-driven-conversational-turns: The per-turn order, the turn contract, reply classes, guards, and the scripted fallback.
  prior-evidence-from-the-prototype: Sarvam latency, barge-in, and recognition measured by the prototype, with their limits.
  code-to-reuse: SDK hooks, VAD, provider adapters, and reference code.
  integration-contract: Layer boundaries and hosted engine admission criteria.
  runtime-invariants: Turn ownership, playback cancellation, confirmation, and stale work.
  turn-and-playback-transitions: Observable state changes and recovery from interruptions and stalls.
  regression-cases: Audio and state failures to inject.
  first-test-and-merge-gate: Fixture criteria, rollout checks, and implementation order.
  implementation-details: SDK integration points and conditions for playing each reply class.
  end-to-end-harness: Caller-side evidence and the readback-correction fixture.
  app-calling-under-interference: User overlap, stale playback, and individual ASR, LLM, and TTS failures from the React call path.
  local-verification: What the worker image and local audio tests actually proved.
---

# Layer 2 — Call runtime and voice engines

[Notebook home](README.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 1](01-media-and-audio-front-end.md) · [Layer 3](03-shared-context-workflow-and-actions.md)

**Status** — Standalone hosted-cascade worker and executable local media regressions. The launch decisions below are planned, not implemented. Hosted-provider calls, controlled workflow integration, the filing guard, and pinned agent configuration still require implementation and acceptance. The speech-native challenger is post-launch.

[Runtime and test commands](runtime/README.md) · [Worker](runtime/src/voice_runtime/voice/worker.py) · [Studio worker](runtime/src/voice_runtime/voice/studio_worker.py) · [Media integration tests](runtime/tests/test_media_call.py)

## Scope and voice engines

Layer 1 supplies live audio and publishes playback. This layer decides when a turn commits, which reply can play, and what to cancel when the caller interrupts. Layer 3 owns typed state and tool authorization. Both engines use the same workflow policy and playback boundary.

- **Streaming cascade baseline** uses STT → hosted text LLM → streaming TTS. Reuse the STT transcript in Layer 3.
- **Hosted speech-to-speech challenger** receives live audio, turn signals, and scoped state. Run streaming STT alongside it to supply evidence for shared typed state.
- **Controlled speech** renders exact readbacks, backend-confirmed outcomes, and fallback prompts from verified values or approved text.

## Launch decisions

Planned on 2026-11-30 for the India app launch. [D020](DECISIONS.md#d020--two-latency-gates-and-a-mumbai-cascade) · [D021](DECISIONS.md#d021--ship-the-cascade-first) · [D022](DECISIONS.md#d022--interruption-stage-timeouts-and-failure-behavior) · [D028](DECISIONS.md#d028--guard-filing-claims-before-speech)

| Area | Launch rule |
|---|---|
| **Latency gates** | 500 ms p95 from the caller's last word to the first useful audible response, and 900 ms p95 to the start of the substantive answer on ordinary turns. An approved acknowledgment counts for the first gate only when it says what is actually happening, such as “I'll check Tuesday's availability”, and plays when the tool gateway confirms the lookup started. A model proposal alone does not trigger it. Generic “one moment” and listening sounds such as “mm-hmm” do not count. Tool-dependent results have their own workflow deadline. Release acceptance uses caller-side fixtures. Production monitors estimated speech-to-playback timing. Timeouts count as misses. |
| **Cascade allowance** | Plan on about 300 ms for turn detection, remaining ASR, LLM time to the first speakable phrase, and TTS first audio until the acoustic media measurements return. Attribute each part on one caller-side trace. The stages must overlap: streaming ASR, semantic turn detection tuned on launch-language fixtures, and cancellable generation from stable partials. Keep workers and supported provider connections warm and report cold first turns separately. Stage p95s do not add up to the end-to-end p95. |
| **Region and providers** | Run the worker in LiveKit Cloud's India agent region, `ap-south` (Mumbai). Prefer India endpoints for ASR, LLM, and TTS. Sarvam is the provider baseline ([D038](DECISIONS.md#d038--sarvam-as-the-provider-baseline)). Each configured route still has to pass measured latency and data-handling requirements, including verified zero-retention terms. Deepgram, OpenAI, and Cartesia are alternatives. An endpoint outside India qualifies only if policy permits it and the full cascade meets its gates under load. [Turn-taking tuning](https://docs.livekit.io/agents/logic/turns/tuning/) |
| **Engines** | Ship the cascade first. Keep hosted speech-to-speech as a post-launch challenger, compared on the same receiver-side tests for latency, interruption, exact readbacks, and tool correctness before agent creators can select it. |
| **Interruption** | 200 ms p95 from genuine caller speech onset to the pause or clear command. With Layer 1's 150 ms clear-to-silence gate, measure onset-to-audible-stop directly against about 350 ms. Pause early, then classify. Resume the same reply for a backchannel when safe. Cancel it for a correction and block late LLM text and TTS chunks. Include Tamil–English clips with “aama”, “seri”, and “illa”. |
| **Stage timeouts** | ASR finalization 300 ms, LLM first speakable phrase 400 ms, and TTS first audio 200 ms. These are safety ceilings, and hitting one is a stage failure. They sum to the 900 ms substantive gate, so typical stage p95s must sit well below them. Measure the 500 ms and 900 ms gates independently. |
| **Failure behavior** | ASR or LLM fallback is allowed only before the affected output is committed. If the primary LLM misses its deadline, play the prepared repair prompt and use the qualified backup on the next turn with the same committed context. Once a reply is audible, keep its TTS voice fixed. If TTS fails mid-reply, end that reply and play a prepared repair prompt in the configured voice and language. After one failed turn, offer a repair prompt. After two consecutive failures, hand off if configured or end gracefully. [LiveKit fallback behavior](https://docs.livekit.io/agents/logic/fallback-strategies/) |
| **Filing guard** | Before TTS, hold each complete clause of generated speech that could imply a government filing. Tamil clauses are usually verb-final, so such a claim surfaces at the clause end. Closing and status turns use approved templates selected from verified workflow state and skip the guard. On a guard failure, play approved recovery audio. Evaluate unseen paraphrases and claims split across stream chunks. Report fixture counts, false-negative and false-positive rates, and added p95 time to first audible speech separately for Tamil, English, and Tanglish. |
| **Emergency priority** | Approved prerecorded emergency guidance takes priority over the current reply at the playback gate. It needs no retrieval, LLM, or live TTS. Layer 3 owns detection. |
| **Agent configuration** | Resolve and pin the published agent version and the runtime release at call start. Enforce deadlines, playback cancellation, permissions, and confirmation rules the same way for every configuration. Render tables, URLs, abbreviations, and numbers for speech. Layer 3 keeps the exact typed values. |
| **Retrieval on the voice path** | Start one scoped lookup from a stable partial transcript in parallel with turn detection, under a 150 ms hard deadline that includes query embedding. Cancel it when the caller corrects themselves. Layer 3 owns sources and scope. |

## Flow-driven conversational turns

The flow decides what happens; the LLM decides how to say it. [D037](DECISIONS.md#d037--flow-driven-conversational-turns)

| Step | Owner | What happens |
|---|---|---|
| 1. Safety | Layer 3 code | The safety guard checks the turn. A hit plays prerecorded guidance at the playback gate with no LLM. |
| 2. Understand | Layer 3 | The LLM reading and the deterministic NLU, gazetteer, and validators update revisioned typed state. |
| 3. Contract | Layer 3 flow | The goal (ask for a field, disambiguate places, answer a help question, read back, close), the facts the reply may mention, the language mix, a length cap, and forbidden claims. |
| 4. Word the reply | Layer 2 | Routine replies and clarifications come from the LLM under the contract. Consent, read-back, the seal step, the receipt, and emergency guidance use fixed templates with exact values. |
| 5. Guard | Layer 2 | The filing-claim guard and a grounding check: any place, number, or office named must exist in state, as the prototype's helpline number check does. |
| 6. Seal | Layer 3 code | Two confirmations bound to the same draft revision. |
| 7. Fallback | Layer 2 | When the LLM misses its 400 ms first-phrase deadline, play the flow's scripted prompt for the same goal. |

To keep step 4 inside the latency gates: stream the first clause, keep the contract prompt short and cacheable, and measure a faster model early. The first end-to-end flow decides whether this design holds.

## Prior evidence from the prototype

The prototype measured these on its self-hosted stack with a synthetic caller. They are planning inputs, not evidence for this repository. [D038](DECISIONS.md#d038--sarvam-as-the-provider-baseline)

- Server-side reply time, from user stop to agent speech: p50 707 ms and p90 1,359 ms over 28 turns. On civic turns, 500 ms of it is the fixed end-of-turn wait. Turns that call `sarvam-105b` took 1.2 to 1.4 s. The clock is the server's, not the caller's.
- Barge-in: agent audio stopped 859 ms (civic) and 828 ms (helpline) after the caller started talking over it with `min_words: 0`, and 1,828 to 3,390 ms with `min_words: 1`. The target here is about 350 ms from speech onset to audible stop.
- No Tamil turn-detection model exists, so end of turn is Sarvam's endpointing plus a fixed 0.5 s, and backchannels can interrupt in VAD mode.
- Short Tamil words are weak: “உறுதி” was misheard in most synthetic tries.

## Code to reuse

| Pick | Reuse |
|---|---|
| [LiveKit Agents Python](https://github.com/livekit/agents) | Make `AgentSession` the session scheduler. Reuse its turn handling, speech lifecycle, and model hooks. Read [`agent_activity.py`](https://github.com/livekit/agents/blob/main/livekit-agents/livekit/agents/voice/agent_activity.py) for orchestration and [RoomIO](https://github.com/livekit/agents/tree/main/livekit-agents/livekit/agents/voice/room_io) for the I/O boundary. Add application policy through supported hooks. Keep a single active playback scheduler. |
| [Silero VAD plugin](https://docs.livekit.io/agents/logic/turns/vad/) | Start with local CPU speech-activity detection. Evaluate semantic endpointing separately and tune it on the target languages and channels. The LLM stays hosted. [Turn-taking options](https://docs.livekit.io/agents/logic/turns/) |
| [Realtime model adapters](https://docs.livekit.io/agents/models/realtime/) | Start with one hosted speech-to-speech candidate. Check that the adapter can suppress automatic replies, cancel output, synchronize provider history with played audio, and submit tool results. OpenAI Realtime over WebSocket is one candidate with documented manual generation and truncation controls. [Realtime conversation controls](https://developers.openai.com/api/docs/guides/realtime-conversations) |
| [Pipecat](https://github.com/pipecat-ai/pipecat) | Use as a reference for composing frame processors. Revisit it if LiveKit's supported hooks cannot provide the output control needed by the playback policy. |

## Integration contract

| Boundary | What the adapter provides |
|---|---|
| Layer 1 → runtime | Timestamped input frames, participant and track lifecycle, and playback observations. A track replacement resets frame identity while retaining call identity. |
| Runtime ↔ voice engine | Start a response on a committed turn, supply scoped context, receive audio and tool proposals, cancel a response, and synchronize provider conversation history where supported. Tag arrivals with the response identity even if the provider reports them after cancellation. |
| Runtime ↔ Layer 3 | Publish transcript and audible-readback events. Receive validation changes and authorized tool results tagged with a context revision. A new critical-field revision invalidates queued speech that depends on an older value. |
| Runtime → Layer 1 | Publish, pause, clear, or resume the active output. Carry reply identity through playback completion so an old completion cannot release the next reply's slot. |

Use `AgentSession` events such as `user_input_transcribed`, `speech_created`, `agent_state_changed`, and `agent_false_interruption` for observations. Reuse RoomIO and the `AudioOutput` completion contract. Distinguish frames written to the transport from audio verified at the receiver. [Session events](https://docs.livekit.io/reference/agents/events/) · [Playback contract](https://docs.livekit.io/reference/python/livekit/agents/voice/io.html)

### Hosted engine admission

Before putting a native engine behind the shared workflow, show that it can run a session where the application controls reply creation, suppress native speech for an exact readback, deliver a tool result without an unwanted reply, and interrupt an active response without leaving unheard content in subsequent context. Verify these capabilities with the adapter and configured model together. For OpenAI Realtime over WebSocket, test manual response creation, cancellation, and `conversation.item.truncate` against the actual item and played offset. If a model cannot honor the output contract, keep that workflow on the cascade. [Realtime conversation controls](https://developers.openai.com/api/docs/guides/realtime-conversations)

## Runtime invariants

1. **One turn authority.** Provider VAD can supply signals. Configure controlled response creation where supported so provider and runtime cannot independently launch replies. Separate eagerness from interruption thresholds. Give a short “no” a chance to take the floor and a likely “mm-hmm” a chance to remain a backchannel.
2. **One owner for playback.** Give each reply a turn ID, context revision, and playback generation. On confirmed barge-in, invalidate that generation, clear local playback immediately, cancel generation, and align provider history to the played boundary where supported. Late audio and completion events from the canceled generation cannot affect the next reply. Use receiver audio to validate the played boundary in tests. A server queue offset is an estimate in production unless the receiver reports playback.
3. **One path for exact speech.** Reserve the output before rendering a controlled readback or result. Suppress native generation for that turn and verify that returning tool output cannot trigger competing speech. Allow caller interruption during the readback. Layer 3 accepts confirmation only for the active readback and its exact values. [Realtime scripted-speech limitations](https://docs.livekit.io/agents/models/realtime/)
4. **Background work follows the turn.** Prepare replies speculatively where it helps. Release them only after the turn commits and the required context is current. Cancel reads when safe or discard their stale results. If a write may have committed, let Layer 3 reconcile it. [LiveKit tool interruption semantics](https://docs.livekit.io/agents/logic/tools/definition/)

Allow callers to supply multiple details, ask targeted repair questions, and follow code-switching. Keep routine acknowledgments and explicit confirmations distinct. Schedule prepared progress audio through the same playback path and cancel it when a substantive reply is ready.

## Turn and playback transitions

These are observable transitions to exercise in `AgentSession` and its hooks.

| When | Expected transition |
|---|---|
| Caller pauses mid-thought | Keep listening. If speculative generation has started, hold its audio while the turn is unresolved. |
| Turn commits | Allow speech from the current response if its required context is ready. Ask a focused clarification if validation reports ambiguity. Play a specific progress prompt if a dependency is still pending. |
| Caller overlaps agent audio | Hold or continue playback according to interruption policy. If the runtime paused on a false interruption, resume the same response once. |
| True barge-in or a relevant correction | Invalidate the old response, clear output, and accept the new turn. Drop subsequent chunks and callbacks from the old response. |
| Provider stalls before playback | After the stage deadline, cancel and use an admitted fallback or prepared response. |
| Provider stalls after partial playback | Preserve what the caller already heard. Recover with a continuation or short repair, and reconcile any submitted write before stating its outcome. |
| Caller or operator ends the session | Close pending speech and ignore late provider events. Let Layer 3 finish reconciling committed or uncertain writes. |

Use explicit deadlines for first transcript, first model output, first TTS audio, and pending tools. Keep progress audio cancellable. A fallback that switches providers can change voice, cost, and timing, so log the effective provider and whether the switch happened before or after playback. [LiveKit model fallback behavior](https://docs.livekit.io/agents/logic/fallback-strategies/)

## Regression cases

| Break | Assert at the receiver and in state |
|---|---|
| Mid-sentence pause, filler, or late STT correction | No premature reply. A pre-generated response is discarded when its transcript or context changes. Score missed turns and premature cutoffs separately. |
| “Mm-hmm,” cough, then “No, Wednesday” during a readback | A backchannel or noise does not end the readback. The correction stops old audio within budget, invalidates the old confirmation, and permits the next turn. |
| Canceled response delivers chunks or finishes late | Old audio stays silent, the next reply still plays, and history contains no unplayed claims. Repeated interruptions cannot leave the session stuck in a speaking state. [Historical LiveKit interruption report](https://github.com/livekit/agents/issues/3418) |
| Native audio races with a controlled readback or result | Only the chosen audio source reaches the caller. No uncontrolled success speech plays while a protected action is pending. |
| Tool result arrives late, or STT, LLM, TTS, or native audio stalls | Short, accurate progress or fallback audio follows the deadline. A late result tied to a superseded turn stays silent. A submitted write remains reconcilable. |
| False interruption lands as a tool result becomes ready | Resume the paused reply once or move directly to the selected result. The result and resumed audio never overlap. |
| Provider disconnects or the caller hangs up during generation | Release playback and generation resources, ignore late callbacks, and retain the write status for reconciliation when applicable. |
| Concurrent calls and cold workers | Measure first-turn latency and verify one call's cancel, queue, or audio never affects another session. |

## First test and merge gate

1. Reuse the Layer 1 browser probe, then repeat through SIP. Play a timestamped readback with distinctive markers or speech segments. Replay caller WAV clips for a backchannel followed by a correction while the readback is playing.
2. Drive the real `AgentSession` through record/replay model adapters. Return one old audio chunk and one old tool result after cancellation. Capture receiver audio, the playback-generation trace, and the resulting context. Assert the stale markers never play and the next response does. Intentionally allow old audio through once to prove the test fails.
3. On each pull request, run deterministic audio replays with pinned fixtures and scripted provider timing. Use hosted models in nightly and pre-release calls. Run both engines on paired scenarios with the same routes, backends, caller audio, and recorded fault schedule. [LiveKit testing modes](https://docs.livekit.io/testing/overview/)

Measure last word to first useful audio against **500 ms p95**, along with time to substantive audio, genuine interruption to audible stop, false stops, premature cutoffs, exact bilingual field accuracy, task completion, and cost per completed call. Break results down by engine and by browser or phone. Use acoustic speakerphone runs and blind listening alongside deterministic audio assertions.

### Fixture and pass criteria

Each fixture needs caller WAV files, their timing relative to reply playback, a scripted adapter event schedule, expected spoken markers, forbidden markers, expected typed-state transitions, and a deadline profile. Use a synchronized receiver recording to judge audio and trace events to locate failures. Save the input, received audio, response IDs, and a trace excerpt when a case fails. Run an explicit race case where the provider sends an old completion after a new response has started.

| Gate | Evidence required |
|---|---|
| **Pull request** | Both browser and SIP fixture calls pass invariants. Zero stale playback markers, overlapping reply sources, wrong success statements, or duplicate writes in the replay set. Deadline misses fail separately from correctness. |
| **Nightly** | Paired runs use real hosted engines under repeatable network and provider delays. Compare deadline misses, p95 response and interruption times, and missed or premature turn commits. Include warm and cold calls. |
| **Release and canary** | For app calling, check the held-out speech set on direct and relayed WebRTC. Add real-carrier calls for the phone release. Keep the native engine a challenger until it meets the same correctness checks and shows a measured benefit on latency, naturalness, or cost. |

Tune endpointing against false-cutoff rate as well as latency. Reuse [LiveKit eot-bench](https://github.com/livekit/eot-bench) for a detector comparison, then validate on separate code-switched, overlapping, and noisy call fixtures. Report the sample count and count failed or timed-out turns as misses. Measure caller-perceived response end to end. Stage timings diagnose misses and may overlap.

For the hosted cascade, stream ASR as the caller speaks and use stable partials for cancelable speculative generation. Commit speech after turn and context checks. Keep provider connections warm and feed the first safe, speakable phrase into streaming TTS. Attribute response time to end-of-turn, remaining ASR, model time to first speakable phrase, TTS first audio, and receiver playback on the same call trace. Track verified tool results and false cutoffs alongside first useful audio. [Layer 1 browser handoff](01-media-and-audio-front-end.md#next-steps-for-app-calling)

### Implementation order

1. Wire the cascade into Layer 1's browser probe with scripted providers.
2. Establish generation cancellation and controlled playback in browser calls. Keep deterministic SIP regression coverage and qualify the hosted phone path for its release.
3. Measure the hosted cascade on real app calls. Add the native adapter after its output-control checks pass, then run the paired comparison.

## Implementation details

| Component | Implementation seam |
|---|---|
| Session bootstrap | Start one `AgentSession` per call with RoomIO, a pinned engine and turn profile, and a call-scoped context client. Preload voice activity detection and the approved fallback audio. Keep Layer 1 responsible for transport. |
| Cascade | Configure streaming STT, a hosted text LLM, and streaming TTS with the SDK's supported adapters. Add `stt_node`, `llm_node`, or `tts_node` hooks only where the application needs to publish evidence, enforce a response boundary, or instrument provider timing. Use `on_user_turn_completed` to supply the current context needed for the reply. Keep slow retrieval and parsing off the commit path. |
| Controlled speech | Format readbacks and outcome statements from Layer 3 values. Schedule them with `session.say()` and keep the returned speech handle. Use `session.say(text, audio=...)` for a pre-synthesized fallback when TTS is unavailable. Associate playback completion and interruption with the corresponding readback ID. |
| Native audio | Configure the native adapter for application-controlled response creation. Fan caller audio out to the STT sidecar through a bounded queue. Enforce the same playback authorization on the native output pathway. Use `realtime_audio_output_node` where the pinned adapter exposes that hook and verify through tests that no audio path bypasses the gate. |
| Interruption | Update the active playback generation and clear output before waiting for provider cancellation. Route generation and output controls through the session scheduler. Async callbacks carry the identity they started with, so an old chunk or completion can be dropped before it changes active state. |

Use public SDK hooks and validate them against the pinned version. Keep provider-specific control messages inside adapters. [LiveKit pipeline hooks](https://docs.livekit.io/agents/logic/nodes/) · [Speech handles and prepared audio](https://docs.livekit.io/agents/multimodality/audio/) · [Fallback audio on TTS failure](https://docs.livekit.io/reference/agents/events/)

### Which replies can play

| Reply class | Release condition |
|---|---|
| Routine reply | The turn has committed and the reply uses the active context. |
| Clarification | A required field is absent or ambiguous. Phrase the question using the evidence or candidates from Layer 3. |
| Progress | Work is still pending and a substantive reply has yet to start. Clear progress playback when its work is superseded. |
| Exact readback | The runtime reserves output for the readback and binds it to the context revision. Publish completion evidence only for that readback. An interrupted readback needs repair before accepting confirmation. |
| Action outcome | Layer 3 confirms the backend outcome. Render the corresponding approved text through controlled speech. |

## End-to-end harness

Run the production-shaped path from the Layer 1 browser and SIP callers through real RoomIO and `AgentSession`. In deterministic CI, replace external models with streaming adapters driven by a fixture. Match events to specific input frames, playback markers, or session events. Keep the real output queue and capture decoded audio at the far end. The browser probe can tap the remote track. The SIP probe needs a receiving RTP endpoint that decodes and records, alongside the SIP signaling driver. Hardware playback and acoustic echo are checked in separate speakerphone tests.

### Anchor fixture — correction during a readback

| Trigger | Harness action or assertion |
|---|---|
| Tuesday readback starts at receiver | Capture the first readback marker and play the caller clip “mm-hmm.” Assert that a following readback marker still plays and no booking request fires. |
| Following readback marker arrives | Play “No, Wednesday.” Capture the correction onset and end of the old audio on the same test timeline. Assert playback stops within the fixture's barge-in budget. |
| Old reply is invalidated | Inject a late Tuesday audio frame and a Tuesday lookup result tagged with the old revision. Assert that neither can generate audible output. |
| Wednesday response begins | Deliver the old response's completion callback. Assert the Wednesday response still finishes and the runtime remains able to handle another turn. |
| Exact Wednesday readback finishes | Play explicit confirmation. Assert the sandbox records one Wednesday booking and the success phrase plays only after backend success. |

Run the fixture once per supported channel and engine. The Layer 2 isolation run can use a scripted Layer 3 service for context revisions and outcomes. The cross-layer release run uses real Layer 3 authorization with a sandbox backend to check the final booking. Prove the harness catches regressions by removing the generation check in the test environment. The stale marker assertion should fail.

### How to score failures

- **Correctness** — Use marker detection or decoded-audio correlation for deterministic fixtures. Check event order and sandbox records separately. A success trace with missing receiver audio fails.
- **Timing** — Use receiver timestamps for first useful reply and interruption-to-audible-stop. Keep provider and server timings as diagnostics. Report the count of attempted turns, missed deadlines, and timeouts.
- **Human sound** — Use hosted-provider runs with spoken clips and adaptive callers to surface rushed endpointing, awkward pauses, or code-switching problems. Do not compare hosted output waveforms byte-for-byte.
- **Failure evidence** — Save caller and receiver audio, the smallest relevant trace slice, release and provider IDs, and the fault schedule. Include expected and actual playback generations and the backend result.

Add independent fixtures for STT silence, a TTS failure before first audio and during playback, native output during a controlled readback, and two simultaneous calls. On the first implementation pass, get the anchor case red and green on one channel before applying the same assertions to the next channel and engine.

Treat acoustic echo cancellation warmup as its own cold-call case. The digital voiced fixture disables that warmup so it can isolate turn-taking. Real speakerphone acceptance must measure whether the first reply remains interruptible with the deployment's actual echo processing configuration.

## App calling under interference

Start from the real React Call control. First use a scripted provider schedule so each failure can be reproduced, then run the same turns with the hosted baseline. The [Layer 1 media matrix](01-media-and-audio-front-end.md#app-calling-production-readiness) supplies the clean, constrained, and interrupted routes.

| Failure or overlap | What must happen in the browser and runtime |
|---|---|
| **Speaker echo, cough, or “mm-hmm” during a reply** | Play from a real speaker and score agent self-triggering and false barge-in. When the caller says a genuine correction, the old reply stops at the receiver, the correction becomes the current turn, and the next reply addresses it. |
| **ASR stalls, disconnects, or finalizes a stale partial** | The runtime deals with the missed transcript deadline, asks for the missing speech where needed, and releases the caller to continue. A late transcript from an earlier turn cannot trigger a reply or a confirmation. |
| **LLM is slow, throttled, or finishes after cancellation** | Cancel the expired response, play an approved fallback when the deadline requires one, and keep later text from the canceled generation out of TTS and tool execution. |
| **TTS stalls before audio or fails mid-reply** | Invalidate queued audio for that response. Confirm fallback audio can play without the failed TTS connection, and confirm a late chunk from the canceled generation is inaudible. |
| **Network drops during an answer or a new user turn** | Test reconnect and full rejoin. Clear playback for the old track or generation, recover the current turn or explicitly ask the caller to repeat, and keep superseded answers and confirmations silent. |

Correlate the same call and turn with caller audio, selected ICE path and rejoin events, ASR finalization, turn commit, LLM first speakable phrase, TTS first audio, cancellation, and receiver playback. A browser `playing` event is a useful startup signal. Measure first useful speech and interruption-to-audible-stop with receiver audio. Count timeouts and track false cutoffs and stale audio independently of the 500 ms p95 fast-response target. Hosted deadlines, controlled fallback, and these combined impairment cases remain open. [Local controls and trace evidence](TEST-EVIDENCE.md#e010--react-call-console-and-manual-audio)

## Local verification

The local suite exercised the real session scheduler and media queues. One test interrupted controlled playback and detected replacement audio at the receiver. Another sent a synthetic spoken correction through WebRTC and Silero VAD, used a scripted STT result, and detected the next turn at the receiver. The non-root Linux worker image built and loaded Silero.

```text
receiver heard replacement 141 ms after interrupt request
5 passed in 15.70s
PASS non-root worker dependencies and Silero startup
PASS worker configuration validation
```

The 141 ms result is one local interrupt-to-replacement measurement. The 500 ms p95 target needs hosted-provider calls and caller-side measurements. The hosted cascade worker is wired for Deepgram, OpenAI, and Cartesia. Production credentials and staging measurements are pending. The speech-native engine and the cross-layer booking fixture remain unimplemented.

The [studio port](DECISIONS.md#d035--reuse-the-nammakural-studio-code) added a second worker, `voice/studio_worker.py`, with its factory, recorder, and civic and helpline agents on Sarvam. The two workers merge into one in the redesign. Open from the port: `voice/factory.py:79` still reports the old class path `runtime.agents.code_only_llm.CodeOnlyLLM` in the provider summary, and the ported agents use httpx while the cascade worker uses aiohttp. Unverified, because the prototype's tests were not ported: both civic agents' turn behavior, and the studio worker and recorder on a live Sarvam call ([E016](TEST-EVIDENCE.md#e016--studio-code-port-verification)).
