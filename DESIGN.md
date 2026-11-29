---
id: voice-agent.web-design
version: 2
content_sha256: 7e558a58b7450a4863925be0abe8747f6800f9b846c3432f0504c845c957bebe
type: design
title: Voice Call Console design
description: Visual and interaction guidance for the React calling client.
sections:
  visual-system: Palette, typography, composition, accessibility, and motion.
  emergency-view: Always-available emergency guidance and its offline rendering.
---

# Voice Call Console

## Visual system

A calm, legible voice console for callers and operators. Warm paper, dark ink and a rust call control give it the feel of a physical desk intercom. A simple signal-bar display reflects real local microphone activity during a call.

Use Barlow for headings and controls, with a system fallback and a monospace stack for trace values. Keep the caller actions together and give connection health its own compact column. On narrow screens the caller controls come first, followed by audio settings and diagnostics. Use solid edges, visible keyboard focus, and text labels for each state. Motion is limited to the live level meter and disabled for reduced motion.

## Emergency view

An accessible **Emergency** button stays visible before sign-in and throughout the call. It opens a view rendered from the already-loaded app with no network request. The view shows 112 and 108 as large, readable text on every device, adds tap-to-dial where supported, and keeps **Call emergency services** and **End call** prominent. Only the caller can choose to return to the draft. [D026](DECISIONS.md#d026--emergencies-bypass-the-agent)
