---
id: voice-agent.layer-03-context
version: 1
content_sha256: 7ef4dc3404c2d90194d81762612de40d6e1bf8c7d96191a84d495739c745c882
type: layer
title: Layer 3 — Shared context, workflow and actions
description: Typed speech evidence, conversation memory, workflow policy, and durable actions.
sections:
  context-shared-by-both-engines: Transcript evidence, normalization, validation, and memory.
  workflow-and-tool-policy: Permissions, exact confirmations, idempotency, and reconciliation.
  regression-targets: Stale lookups, uncertain writes, bilingual data, and handoff.
---

# Layer 3 — Shared context, workflow and actions

[Notebook home](README.md) · [Current state](STATE.md) · [Architecture diagram](../voice-agent-architecture.html) · [Layer 2](02-call-runtime-and-voice-engines.md) · [Layer 4](04-security-observability-and-release.md)

**Status:** Architecture outline. Code selection and detailed regression design are pending.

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
