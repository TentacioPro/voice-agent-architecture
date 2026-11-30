---
id: voice-agent.notebook
version: 15
content_sha256: d67ce18ab23ea8cbbdb5b202327ad0cb9e03dd292a12dfaa947ad5c82d4a1c73
type: index
title: Voice agent project notebook
description: Entry point for resuming and updating the fixed project notebook.
entrypoint: STATE.md
sections:
  where-to-look: Find the document that owns a topic.
  read-only-the-context-you-need: Read YAML headers first and select body sections by anchor.
  resume-from-the-current-state: Resume from a checkpoint in a new session.
  update-md-file-system: Apply the current conversation to the existing files.
  document-identity-and-versioning: Preserve stable IDs and verify document revisions.
---

# Voice agent project notebook

## NammaKural Voice

Tamil, Tanglish and English voice agent for civic grievances in Tamil Nadu. You describe a problem in your own words ("அண்ணா நகர் டவர் பார்க் பின்னாடி தெருவிளக்கு எரியல"). The agent finds the issue, the district, the local body by its official LGD code, and the department. It asks only for what's missing, reads the draft back, and seals it after two confirmations, one spoken and one on screen. A person reviews every draft. It never files on anyone's behalf.

Pitch deck: [pitch/round2/NammaKural-Voice-Round2.pdf](pitch/round2/NammaKural-Voice-Round2.pdf)

### Run it: one command

```
docker compose up --build
```

| What | Where | Needs |
|---|---|---|
| Caller page (the voice call) | http://localhost:8000/call?agent=civic-grievance | `SARVAM_API_KEY` for voice |
| Studio (agents, versions, calls, event log) | http://localhost:8000 | Sign in as **admin / nammakural** |
| Automated checks | `cd runtime`, `uv sync --locked --python 3.11`, then `uv run pytest` | Nothing |

### Keys

- **Starting the app needs no keys.** The stack runs its own LiveKit server with fixed local-only keys and generates Studio's internal tokens on first start.
- **Voice calls need one key, `SARVAM_API_KEY`.** It covers Tamil speech-to-text, the LLM and Tamil text-to-speech. Put `SARVAM_API_KEY=...` in a `.env` file next to `docker-compose.yml` (it's git-ignored) and run the command again. Without it, Studio and the caller page open, and a call fails with a clear error.
- Set `STUDIO_ADMIN_PASSWORD` in `.env` to change the Studio password. If ports 8000 or 7880 are taken, set `DEMO_HTTP_PORT` and `DEMO_LIVEKIT_PORT`.
- Everything binds to 127.0.0.1. Use a browser on the same machine, because the microphone needs `localhost` or HTTPS.

### Status (30 Nov 2026)

| Part | State |
|---|---|
| Layer 1 · Media | Browser WebRTC through LiveKit, with a reconnect watchdog. Lab-tested under bandwidth, jitter and burst-loss profiles. |
| Layer 2 · Call runtime | One worker runs every turn through a turn runner: understanding, guards, sentence-level TTS, and offline emergency audio. It works end to end in Docker against Sarvam. The first audio arrives about 0.3–0.5 s after the caller stops on LLM turns. Turns where the understanding step misses its deadline fall back to a scripted prompt. |
| Layer 3 · Workflow | The grievance session handles consent, fields, corrections, double confirmation, and routing to 13,221 Tamil Nadu local bodies by LGD code, with Tamil-script aliases from Aksharantar. |
| Layer 4 · Studio | Agents, versions, publish gate, rollback, calls and event log. Its role separation, eval suites and reviewer queue are on a branch, not merged yet. On this demo the seed agent is published with the gate marked as bypassed, because the eval suites arrive with that branch. |
| Checks | 391 automated checks pass. Each new check was shown failing before its fix. |
| Not yet | No public deployment. No calls from real callers yet; tested with a synthetic Tamil caller and our own calls. Studio's Conversation and Turn trace tabs don't read the new event format yet; the Event log does. |

### Tamil turn detector (our model, not used for decisions yet)

LiveKit's turn detector doesn't support Tamil, so we trained our own on Smart Turn, a Whisper-encoder classifier exported to INT8 ONNX.

- **v1** was trained on tamil-eot telephony audio. Dev AUC 0.93, but it would cut about 13% of mid-turn pauses. It's used only for shadow scoring.
- **v2** scored 0.98 AUC on 180 IndicVoices clips and took 106 ms p95 on 2 CPU threads. Our audit found three problems: training and test speakers overlap, a fade on negative examples leaks the label, and the noise data is non-commercial. On FLEURS it drops to 0.73 AUC, and long turns with three pauses are cut 64% of the time. **So the agent uses speech-to-text endpointing today, and the model makes no decisions.**
- **v2.1** fixes these: speaker-disjoint splits, no fade, right-aligned input, commercial-safe noise. It also has to pass our own wideband Tamil and Tanglish test set before it may decide anything: 10% or fewer false interruptions and 10% or fewer missed turns. Even then it may only extend a wait, never cut a caller off.

### Roadmap to the finale (13 Dec)

| By | Step | Done when |
|---|---|---|
| 3 Dec | Merge Layer 2's seam work and Layer 4 Phase B (roles, eval suites, reviewer queue, Postgres). Point Studio's trace views at the new events. | The publish gate passes on real eval runs |
| 6 Dec | Seven end-to-end scenarios: water, garbage in Tanglish, streetlight, a mid-call correction, fire emergency, declined consent, reconnect. Run them first with fake providers, then with Sarvam. | All seven pass, with latency per stage |
| 9 Dec | Staging in Mumbai: a GCP VM and LiveKit Cloud India, with a public HTTPS link. Tested on real phones. | Staging gates pass |
| 11 Dec | Train turn detector v2.1, then run it in shadow mode on staging calls. Tamil review of prompts and emergency clips. Calls from consenting test speakers. | Reviewer sign-off; the detector's numbers come from our own test set |
| 13 Dec | Finale: a hosted demo with measured numbers | |

---

Start with [Current state](STATE.md). The active work is the **Layer 3 cycle for the Tamil Nadu civic grievance launch**, alongside the open Layer 1 gates. All four layers are planned, the nammakural-studio code is ported into the layer packages, and the agent design is flow-driven and conversational on Sarvam. React calls survive link drop, jitter, and burst loss in the lab. [Architecture crosswalk](01-media-and-audio-front-end.md#architecture-diagram-crosswalk)

[Architecture diagram](../voice-agent-architecture.html) · [Folder picture](../voice-agent-architecture-folder.png) · [Runtime and test commands](runtime/README.md)

## Where to look

| File | Use it for |
|---|---|
| [Current state](STATE.md) | The work in scope, last verified result, blockers, and next step. |
| [Decision log](DECISIONS.md) | User directions, working architecture choices, and changes to earlier assumptions. |
| [Test evidence](TEST-EVIDENCE.md) | Commands and observed results, with the limits of each run. |
| [Discussion notes](DISCUSSION.md) | The design ideas, examples, and questions raised throughout the conversation. |
| [Layer 1 — Media and audio front end](01-media-and-audio-front-end.md) | Transport, audio I/O, local regressions, and production acceptance. |
| [Layer 2 — Call runtime and voice engines](02-call-runtime-and-voice-engines.md) | Turn-taking, both voice engines, controlled speech, and the call test design. |
| [Layer 3 — Shared context, workflow and actions](03-shared-context-workflow-and-actions.md) | Typed context, memory, validation, tools, and durable actions. |
| [Layer 4 — Security, observability and release](04-security-observability-and-release.md) | Identity, privacy, tracing, operator studio, evals, and release management. |
| [Codebase health skill](.claude/skills/codebase-health/SKILL.md) | The review to run after each layer stage or before a commit: ownership, structure, lint, budgets, and verification. |

## Read only the context you need

The YAML block at the top of each file provides its purpose and section anchors. When resuming, read the headers of this file and [Current state](STATE.md) first. Read the current checkpoint section, then inspect the headers of relevant files and open only the body sections that apply. For example, open Layer 1's `deployment-and-acceptance` for staging and its `local-verification` for test evidence. Use the full body when a cross-cutting change requires it.

To return only a document's header in PowerShell, run this from the notebook folder and set the path to the file you need.

```powershell
$notebookPath = (Resolve-Path -LiteralPath './STATE.md').Path
$notebookReader = [System.IO.File]::OpenText($notebookPath)
try {
    if ($notebookReader.ReadLine() -ne '---') { throw 'Missing YAML header' }
    while ($null -ne ($line = $notebookReader.ReadLine()) -and $line -ne '---') { $line }
} finally {
    $notebookReader.Dispose()
}
```

The notebook uses [OKF-style Markdown frontmatter](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md) with a local `sections` map. Keep headers short. The header guides retrieval and the body retains the details. Each section key is the corresponding Markdown heading anchor.

The installed `$project-notebook` skill recognizes both handoff commands. For this project, follow the files and version-check commands below. The portable skill's scaffold and backfill modes are available for other projects or an explicitly requested migration.

## Resume from the current state

In a new session opened in this project, say **“Resume from the current state.”** If the session starts elsewhere, include the path `D:/voice-agent-architecture/STATE.md`.

1. Start with the YAML header in [Current state](STATE.md). Read its checkpoint section, then use the selected layer or evidence headers to locate the relevant sections. Check linked code if the question is about implementation.
2. Continue from the saved checkpoint and its first open gate. Use the discussion notes to recover context. Leave unresolved choices open unless the user or new evidence settles them.

## Update md file system

When the user says **“Update md file system,”** reconcile the existing notebook with the conversation available in that session. Read the current files first. Carry forward prior decisions and evidence, then add the new material where it belongs.

1. Update [Current state](STATE.md) when the scope, outcome, next action, or blockers change.
2. Update the existing layer file and [Discussion notes](DISCUSSION.md) when the conversation adds design detail, examples, or unresolved options worth retaining.
3. Append to the [Decision log](DECISIONS.md) only for a new decision or direction. Link corrections to the earlier entry.
4. Append to [Test evidence](TEST-EVIDENCE.md) only for a run with observed results. Record what ran, what passed or failed, and what remains unverified.
5. Update the YAML header if the file's purpose, routing, or checkpoint changes. Run the [document version check](#document-identity-and-versioning), verify section routing and links, and report which files changed, the checkpoint, and the next action. If the conversation adds no material change, say so. Once the update is confirmed, the user can open a new session and resume from the updated state.

Keep using this same set of Markdown files across sessions. A new session, correction, or handoff uses the existing files. Add a Markdown file only when the user requests a new document or changes the notebook structure. Keep proposals, approved decisions, implementation, and verified results distinct. If prior session context is unavailable, use what the notebook records and flag any gap that matters.

Keep credentials, real caller audio, and unredacted transcripts out of this notebook. Record where approved evidence lives and what it establishes.

## Document identity and versioning

Every notebook Markdown file carries a unique `id`, a positive integer `version`, and a `content_sha256` in its YAML header. Keep the ID through renames and edits. The SHA-256 covers the full UTF-8 document with line endings normalized to LF and the hash line omitted.

When a new Markdown file is requested, open it with this header and replace the example ID and section with unique values. Initialize it at version 1.

```yaml
---
id: voice-agent.example
version: 1
content_sha256: pending
type: reference
title: Example
description: What this document owns.
sections:
  example-section: What this heading contains.
---
```

At the end of **Update md file system**, run both commands from the notebook folder. The first stamps new files and increments revisions only for documents whose content changed. The second checks IDs, required header fields, and fingerprints. The revision helper handles the numbers and hashes.

```powershell
python runtime/scripts/notebook_versions.py --update
python runtime/scripts/notebook_versions.py
```

These are document revisions, separate from runtime release IDs and the numbered entries in the decision and evidence logs.
