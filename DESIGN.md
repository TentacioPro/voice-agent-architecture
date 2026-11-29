---
id: voice-agent.web-design
version: 1
content_sha256: b7eab2b9694138b09fe2e8177ab02030079425857357779797c6cd46872a1aa9
type: design
title: Voice Call Console design
description: Visual and interaction guidance for the React calling client.
sections:
  visual-system: Palette, typography, composition, accessibility, and motion.
---

# Voice Call Console

## Visual system

A calm, legible voice console for callers and operators. Warm paper, dark ink and a rust call control give it the feel of a physical desk intercom. A simple signal-bar display reflects real local microphone activity during a call.

Use Barlow for headings and controls, with a system fallback and a monospace stack for trace values. Keep the caller actions together and give connection health its own compact column. On narrow screens the caller controls come first, followed by audio settings and diagnostics. Use solid edges, visible keyboard focus, and text labels for each state. Motion is limited to the live level meter and disabled for reduced motion.
