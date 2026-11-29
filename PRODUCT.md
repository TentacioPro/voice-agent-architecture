---
id: voice-agent.web-product
version: 2
content_sha256: 2019cc7d2d52e85ee48313d17685ab2c01066080e0df62f71aa2316f7f2293f0
type: product
title: Civic grievance voice agent platform
description: Audience, platform, and functional constraints for the voice agent platform and its civic grievance launch agent.
sections:
  platform: Responsive web scope and the agent platform.
  users-and-jobs: Caller, creator, publisher, reviewer, operations, and engineer tasks.
  constraints: Media, latency, safety, privacy, and observability limits.
---

# Civic grievance voice agent platform

## Platform

Responsive web for desktop browsers, iOS Safari, and Android Chrome. The call flow uses React, LiveKit Cloud's India endpoint, and the voice runtime in Mumbai. Agents are versioned configurations created in an internal Studio, and each call pins a published agent version and a runtime release. The launch agent turns a Tamil, English, or Tamil–English voice call into a validated civic grievance draft for internal review. [D023](DECISIONS.md#d023--build-a-versioned-agent-platform) · [D025](DECISIONS.md#d025--tamil-nadu-civic-grievance-launch-workflow)

## Users and jobs

- **Callers** (adults in the pilot) sign in, hear a data-use notice, describe a grievance, upload photos or PDFs, correct details, and receive a draft reference. They can reach emergency guidance at any time, including before sign-in.
- **Creators** draft and test agent versions: prompt, voice, languages, presets, knowledge sources, workflow, schemas, and allowed tools.
- **Publishers** approve and publish the exact version that passed evaluation. They cannot publish a revision they edited.
- **Reviewers** review assigned grievance drafts, confirm routes, and resolve uncertain fields. Their approved corrections become regression fixtures.
- **Operations** watch call health, run canaries, handle incidents, and roll back to the last known-good approved version.
- **Engineers** use a shared call ID, both pinned versions, and timing events to locate delays across the browser, media connection, worker, and providers.

## Constraints

- Keep the media path in the browser's WebRTC stack. Layer 1 has a 200 ms p95 device-inclusive budget for both legs.
- Meet 500 ms p95 to first useful audio and 900 ms p95 to the substantive answer on ordinary turns.
- The app is an independent grievance-drafting service. It never presents itself as a government office and never claims a grievance was filed.
- Emergency guidance works without the network, ASR, the LLM, or TTS.
- Keep Aadhaar and unrelated third-party identifiers out of drafts and traces. Raw recording is off by default.
- Use real devices to qualify microphone behavior and acoustic echo.
