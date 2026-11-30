---
name: codebase-health
description: Codebase-health review for the standalone voice-agent repository. Run it after finishing a stage of a layer or a whole layer, before an authorized Git commit, or when asked for a health review. Checks layer ownership, folder structure, lint, readability, reuse, runtime cost against the agreed budgets, debuggability, and verification of the change.
---

# Codebase health

Review the work in scope against the four-layer architecture and run the smallest set of deterministic checks that can turn a regression red. Keep the review proportional to the change, and keep the notebook (`STATE.md`, the layer files, `DECISIONS.md`) as the source of truth for budgets and rules. This skill points to them rather than restating them.

## 1. Scope the change

Pick the diff that matches the trigger:

- **Stage or layer finished:** everything since the last commit, including untracked files: `git status --short`, `git diff --stat`, `git ls-files --others --exclude-standard`.
- **Commit:** the staged diff: `git diff --cached --stat`, `git diff --cached`, `git diff --cached --check`.
- **Requested review:** the diff or paths the user named.

Read the changed entry points, then the acceptance criteria for that stage in `STATE.md` and the owning layer file's launch section. When a file has staged and unstaged edits, keep apart what the checks exercised from what will be committed.

Done when every changed file is assigned to one owner: Layer 1, 2, 3, 4, the lab or test harness, or the notebook.

## 2. Check structure and ownership

Each rule has one authoritative home. Use this map; the layer files hold the full contract.

| Owner | Owns | Current home |
|---|---|---|
| Layer 1 | Transport, track lifecycle, reconnect, playback queues, the console's media client and watchdog | `runtime/src/voice_runtime/media/` (probe, console server), `runtime/web/src/call-client.js`, `runtime/web/src/use-call.js`, `runtime/infra/`, compose files |
| Layer 2 | Turns, provider calls, playback gate, deadlines, filing guard, pinning the agent version at call start | `runtime/src/voice_runtime/voice/` (cascade worker, studio worker, factory, recorder, agents) |
| Layer 3 | Typed draft state, routing, retrieval, uploads, emergency detection, tool authorization, action ledger | `runtime/src/voice_runtime/workflow/` (ported civic core, petition draft, safety guard, privacy firewall, post-call outbox) |
| Layer 4 | Studio, roles, access tokens, traces, retention, alerts, canary and rollback | `runtime/src/voice_runtime/studio_platform/` (Studio API, evals runner, console trace filter), `runtime/studio/` (Studio UI) |
| Harness | Lab gates, fixtures, impairment | `runtime/tests/`, `runtime/tests/fixtures/`, `runtime/scripts/` |

Folder rules:

- New runtime code lives in `runtime/src/voice_runtime/`. When a layer gains its second module, give it a subpackage named for the layer's job (for example `media/`, `voice/`, `workflow/`, `studio_platform/`) and move its first module in the same change.
- Tests sit in `runtime/tests/` with the layer's pytest marker from `pyproject.toml`. Shared fixture assets go in `runtime/tests/fixtures/`.
- Lab containers and configs go in `runtime/infra/`, one folder per sidecar.
- Generated output (`runtime/artifacts/`, `dist/`, caches) and `.env` files stay untracked. Confirm with `git ls-files --others --exclude-standard` and `git check-ignore -v <path>`.
- Notebook Markdown stays at the repository root under its existing files. New Markdown files appear only when the user asks for one.

Done when every changed file sits in its owner's home and every untracked file is either intended for the change or ignored.

## 3. Review the affected paths

Turn each finding into a concrete failure scenario and the smallest useful correction. Keep unrelated cleanup out of the change.

- **Readability.** Follow the normal entry point through the changed behavior. Each function does one job named by its name. Comments explain why, in one line.
- **Reuse.** Reuse LiveKit SDK primitives and existing repository helpers when their guarantees match. Extract shared logic when two callers need the same invariant. Keep single-use logic beside its caller.
- **Lightweight.** Each new dependency is pinned and justified by work the code would otherwise have to own. For console changes, compare the built app shell size with the last recorded value in `TEST-EVIDENCE.md`.
- **Runtime cost.** List what the change adds before the caller hears audio: round trips, per-frame work, polling, unbounded queues or retries. Compare against the budgets in [Layer 1 launch exit criteria](../../../01-media-and-audio-front-end.md#launch-exit-criteria) and [Layer 2 launch decisions](../../../02-call-runtime-and-voice-engines.md#launch-decisions).
- **Invariants.** Check the ones the change touches:
  - Stale audio, LLM text, TTS chunks, and tool results from a cancelled or superseded turn stay silent.
  - Confirmations and tool results bind to the current context revision.
  - Draft writes and finalization are idempotent, and one call produces one draft.
  - Emergency guidance runs without network, ASR, LLM, or live TTS.
  - Closing and status speech comes from approved templates, and generated clauses pass the filing guard.
  - Each call pins one runtime release and one agent version.
- **Debuggability.** A failure on the changed path can be found by call ID, turn ID, context revision, runtime release, and agent version, with enough timing and state to locate it. Secrets, Aadhaar, and unrelated personal data stay out of logs and traces.

Done when every changed path has been checked against every rule above that applies to it.

## 4. Lint and verify

Lint every changed language. Each linter must exit clean; a finding is fixed in the change or reported.

- **Python:** `uv run --locked ruff check` from `runtime/`. Rules and exclusions live in `pyproject.toml`. Apply `--fix` only to files in the change.
- **Console:** `npm run lint` from `runtime/web/`. Rules live in `eslint.config.js`, including the React hooks rules.
- **Other languages** (PowerShell, shell, YAML, the Playwright harness JS in `runtime/tests/fixtures/`) have no linter yet. Review them by reading, and propose a pinned tool in a separate change when they grow.

Run the deterministic gate that matches the change, from `runtime/` per `runtime/README.md`:

| Change | Check |
|---|---|
| Console (`runtime/web/`) | `npm ci` and `npm run build` in `runtime/web`, then the `layer1` gate, which includes the two-browser call |
| Media, reconnect, watchdog, stale playback | `./scripts/run-lab.ps1 -Gate impair`, plus `-Gate layer1` |
| Worker, turns, playback | `./scripts/run-lab.ps1 -Gate layer2` or `-Gate media` |
| Workflow, routing, actions | The correction, retry, or authorization fixture through the normal entry point |
| Notebook Markdown | `python runtime/scripts/notebook_versions.py` from the repository root |

A skipped suite or a run with zero applicable tests is missing evidence. Hosted-provider, physical-device, load, and latency qualification belong to staging. Name them as open when the change affects them. If a dependency or environment blocks a check, name the check and the blocker.

Done when every applicable check has run or is named as blocked.

## 5. Report

Report in this order:

1. Findings, most severe first, each with a `file:line` reference, the failure scenario, and the smallest correction.
2. Structure and ownership moves needed, if any.
3. Checks run and their outcomes, including lint, plus checks still open.
4. Measured latency, size, or timing changes, with their test conditions.
5. Whether the notebook needs an update. Recording new evidence or decisions is the user's **Update md file system** command.

Keep every claim within the evidence. Commit only when the user has authorized it, and only after the findings are resolved or the user accepts them.

## Git integration

A Git hook runs fast deterministic commands on staged content. This skill is the agent's review before an authorized commit or after a layer stage. CI holds the checks that must pass for every contribution. The skill stays outside the application runtime.
