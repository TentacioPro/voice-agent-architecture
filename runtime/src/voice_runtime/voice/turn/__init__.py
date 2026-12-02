"""Layer 2 flow-driven turns (D037): the flow decides what, the LLM decides how.

One caller turn runs these steps in order. Every Layer 3 call is on the public state API
(`SessionProtocol`, `GrievanceSession`); nothing here keeps its own copy of consent, the ledger, or fields.

1. Safety, in code.
   - Before consent: `session.answer_consent(text)` (emergency rules run first inside it).
   - After consent: `await session.evaluate_emergency(text)`, then `session.snapshot()`.
   - `snapshot.emergency.triggered` -> the gate opens an emergency generation that preempts any
     reply and plays the prerecorded clip for `emergency.guidance_id` from `EmergencyAudio`.
     No reader, worder, synth, or network call is made on that turn.
2. Understanding, on the revisioned state.
   - `snap = session.snapshot()`; the reader (LLM) runs when `snap.next_goal.speech == "llm"`, and on a
     `confirm` or `closing` goal only when the text holds a word from the locale's `correction_verbs` or
     `reopen_negations` (Layer 3 reopens a sealed draft only on a reading with a differing value; it still
     decides). It never runs before consent or on an emergency goal. It returns an `LLMReading` bound to
     `snap.revision` and this turn's ID.
   - `await session.apply(TurnEvidence(text, confidence, reading.slots), expected_revision=reading.revision)`.
     `StaleRevision` drops the reading and re-applies the text alone at the current revision.
     Readings never outlive their turn.
3. The contract: `build_contract(snap, pin.definition, session.fallback_prompt(snap.next_goal))`.
4. Wording. `template` goals, the scripted level, and every emergency or safety goal speak
   `session.fallback_prompt(goal)` exactly. `llm` goals at the guided or open level stream from the worder.
5. Guards on each complete clause before TTS: `FilingGuard`, then `GroundingGuard` against
   `snap.speakable_facts` with `grounding=True`. A failure drops the clause and plays the fallback.
6. The seal, in code. On a `confirm` goal, `session.is_confirmation(text)` (Layer 3's seal words) gives
   `session.confirm(snap.revision, "spoken")`. A screen tap gives `session.confirm(revision, "screen")`
   and a screen consent `session.grant_consent("screen")`. `StaleRevision` and `NotReady` speak the
   current goal's template; nothing claims a seal the session did not record.
7. Fallback. If the worder's first speakable phrase misses `release.deadlines.llm_first_phrase_ms`,
   the worder is cancelled and `session.fallback_prompt(goal)` plays. Late text stays silent.

Every reply gets a playback generation tied to (turn ID, context revision). Barge-in or a newer turn
supersedes it; the gate drops its late LLM text, TTS chunks, readings, and completions.
"""
