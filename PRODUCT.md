---
id: voice-agent.web-product
version: 1
content_sha256: d889a1a7d41b229e36c73e68b8014d3fd4f838f4d91da10dc3266b5e0c8ea4a1
type: product
title: Voice Call Console
description: Audience, platform, and functional constraints for the call console.
sections:
  platform: Desktop and mobile web scope.
  users-and-jobs: Caller, operator, and engineer tasks.
  constraints: Media and observability limits.
---

# Voice Call Console

## Platform

Responsive web for desktop and mobile browsers. The initial call flow uses React and the existing LiveKit room and voice runtime.

## Users and jobs

- Callers start an audio call, understand its state, control the microphone, and end it.
- Authorized operators inspect a live call and can join a manual audio test. Hosted agent calls use the configured voice worker.
- Engineers use a shared call ID and timing events to locate delays across the browser, media connection, and worker.

## Constraints

Keep the media path in the browser's WebRTC stack. Measure call setup separately from the 500 ms p95 whole-agent goal. Use real devices to qualify microphone behavior and acoustic echo. The launch workflow and production sign-in system remain open.
