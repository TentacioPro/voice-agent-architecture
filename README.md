---
id: voice-agent.notebook
version: 14
content_sha256: b2346f41123616f72360ce5a0173e828044014bba98d223e5034515657eaef02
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

## Run the demo

NammaKural Voice is a Tamil, Tanglish and English voice agent that turns a civic complaint into a confirmed, correctly routed grievance draft for human review. From the repository root:

```
docker compose up --build
```

- It needs no keys to start. Studio is at http://localhost:8000. Read its sign-in token with `docker compose logs secrets`.
- The caller page is at http://localhost:8000/call?agent=civic-grievance. Use a browser on the same machine and allow the microphone.
- Voice calls need Sarvam. Put `SARVAM_API_KEY=...` in a `.env` file at the root (git-ignored) and run the command again. Without the key, calls fail with a clear error.
- The checks need no keys: `cd runtime`, then `uv sync --locked --python 3.11` and `uv run pytest`.
- If ports 8000 or 7880 are taken, set `DEMO_HTTP_PORT`, `DEMO_LIVEKIT_PORT`, `DEMO_RTC_TCP_PORT` and `DEMO_RTC_UDP_PORT`.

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
