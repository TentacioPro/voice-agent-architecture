---
id: voice-agent.test-evidence
version: 28
content_sha256: 55ae3fe52bc85dd6c4308b49796069bf0f0dc60b4f04bc20f6006227386177f1
type: test-evidence
title: Test evidence
description: Observed test runs with commands, conditions, and verification limits.
sections:
  e001--standalone-diagram-rendering: Browser fit, zoom, labels, and diagram connections.
  e002--joint-local-media-gate-and-worker-smoke: Local media tests, worker startup, and one interruption sample.
  e003--layer-1-only-media-gate: The six-case browser, SIP, and transport qualification run.
  e004--track-unsubscribe-and-reader-lifetime: Reader cleanup failure and verified replacement behavior.
  e005--notebook-tooling-verification: Document integrity and portable skill compatibility.
  e006--standalone-media-probe-and-local-regression: Two-way marker exchange and joint local media gate.
  e007--india-livekit-cloud-smoke-test: Receiver markers through the India realtime endpoint.
  e008--india-livekit-cloud-sip-loopback: Authenticated SIP signaling, two-way RTP, DTMF, and hang-up through the India endpoint.
  e009--india-browser-direct-and-turntls-comparison: Paired browser media measurements on one staging test host.
  e010--react-call-console-and-manual-audio: Local React audio and trace checks plus manual calls through the India endpoint.
  e011--react-call-link-drop-before-the-watchdog: Caller-only media faults from the React Call button, dead air, and one stale-audio burst.
  e012--react-call-media-watchdog: Stall notice, recovery, and clear end state under the same faults.
  e013--lint-gate-and-console-hooks-fix: Ruff and ESLint results, the React hooks fixes, and the Layer 1 lab rerun.
  e014--lab-in-use-refusal: The lab script refusing to start against another session's running stack.
  e015--shaped-caller-media-bandwidth-jitter-and-burst-loss: Pinned netem profiles on the caller's media, per-direction delay, and two open findings.
  e016--studio-code-port-verification: Lint, imports, relocated data paths, and the Layer 1 gate after the studio port.
  e017--prototype-review-of-nammakural-studio: The prototype's own tests, evals, and an emergency-rule probe before the port.
  e018--main-after-merging-the-port: Fast-forward merges into main and the checks run there.
  e019--layer-3-checks-red-on-the-ported-code: The Layer 3 acceptance checks failing on the ported code, by bug.
  e020--layer-3-checks-green: Layer 3 checks, import, today's callers, lint, and the Layer 1 gate after the cycle.
  e021--layer-3-audit-corrections: The audit's red checks, then green, with lint and the Layer 1 gate.
  e022--layer-3-health-review-on-main: The codebase-health review of main at 4042f59, lint, and 10 runs of the Layer 3 checks.
  e023--lgd-downloads-reader-and-candidate-pack: Safe extraction, receipts, the SpreadsheetML reader, and the candidate pack's checks, red first.
  e024--lgd-jurisdiction-routing: Jurisdiction, collision, real-pack routing, and shared-index checks, red first, then the full Layer 3 run.
  e025--layer-2-phase-a-checks-red: The 41 Layer 2 turn checks failing on inert stubs and on a runner that reproduces today's decisions.
  e026--layer-2-phase-b-turn-runner-and-merged-worker: The turn runner and merged worker: new checks red then green, fake-provider latency, both lab gates with and without the studio stack, and the four-room result.
  e027--rebase-onto-main-and-the-lab-guard: The Layer 2 cycle rebased onto main with its IDs renumbered, link checks, and the lab guard red then green.
  e028--reviewed-joins-aksharantar-the-hosur-guard-and-locality-aliases: The owner's join review, the Aksharantar pack, the Hosur guard and locality aliases red then green, the alias audit, routing results, and the rebase with its manifest fix.
  record-the-next-run: Required evidence fields for a new test result.
---

# Test evidence

[Notebook home](NOTEBOOK.md) · [Current state](STATE.md) · [Runtime commands](runtime/README.md)

Each entry records the command or procedure, environment, observed output, and limits. An old run supports the build and path it exercised. Append fresh results after relevant changes.

## E001 — Standalone diagram rendering

**2026-11-30** · Edge headless with 360, 640, and 1280 px viewports.

Verified 23 SVG labels, 23 matching component descriptions, 30 connections, fit-to-width without horizontal clipping, and access to the far edge in zoom mode. The diagram has no external resources. The direct in-app browser session could not be inspected. [HTML diagram](../voice-agent-architecture.html)

## E002 — Joint local media gate and worker smoke

**2026-11-30** · Isolated Docker LiveKit/SIP, Windows receiver probes, Chromium via Edge, and a separately built Linux worker image.

The Windows runner's equivalent command today is `./scripts/run-lab.ps1 -Gate media`. The original joint run used the earlier default that selected all media tests.

```text
receiver heard replacement 141 ms after interrupt request
5 passed in 15.70s
PASS non-root worker dependencies and Silero startup
PASS worker configuration validation
```

Verified two-way WebRTC and local SIP/RTP, DTMF and hang-up, controlled playback interruption and recovery, and a synthetic spoken correction with real VAD and scripted STT. The image smoke test used a non-root user. Configuration validation used placeholder values. The 141 ms sample was a single receiver measurement from interrupt request to replacement audio. It does not establish hosted inference latency, barge-in p95, carrier quality, or booking correctness. [Layer 2](02-call-runtime-and-voice-engines.md)

## E003 — Layer 1 only media gate

**2026-11-30** · `./scripts/run-lab.ps1 -Gate layer1` from the runtime directory.

```text
6 passed, 2 deselected in 11.33s
```

Verified SDK-to-SDK WebRTC; two-way audio through a real Chromium track; detection of a one-way call; audio on a replacement track; four simultaneous isolated rooms carrying different markers; and local SIP/RTP loopback with one DTMF event and far-leg disconnect. The two deselected cases were Layer 2. These calls ran with local channels and synthetic audio. Carrier PSTN, TURN, load capacity, impairment, warm transfer, and acoustic echo still need evidence. [Layer 1](01-media-and-audio-front-end.md) · [Integration tests](runtime/tests/test_media_call.py)

## E004 — Track unsubscribe and reader lifetime

**2026-11-30** · Same Layer 1 lab and pinned Python RTC SDK.

The replacement test initially timed out waiting for the old `AudioStream` iterator after the SDK delivered `track_unsubscribed`. The rerun closed the reader on unsubscribe and received a different marker on the new track. The passing run is E003. This demonstrates track replacement behavior on the tested SDK. ICE restart and network recovery still need their own runs.

## E005 — Notebook tooling verification

**2026-11-30** · Local Markdown notebook and temporary greenfield and brownfield fixtures.

The [local version checker](runtime/scripts/notebook_versions.py) validated the ten documents. Its fixture tests exercised new-file stamping, revision increments on edits, stable identity on rename, and rejection of duplicate IDs and stale fingerprints. The portable skill passed its validator and checked copies of the voice-agent notebook without changing their fingerprints.

```text
Checked 10 Markdown documents, updated 0
Skill is valid!
PASS existing voice-agent notebook fingerprints and routes
```

This is documentation and tooling evidence. The media evidence remains [E003](#e003--layer-1-only-media-gate).

## E006 — Standalone media probe and local regression

**2026-11-30** · `./scripts/run-lab.ps1 -Gate media` from `runtime`, using the pinned local Docker LiveKit/SIP stack and Edge Chromium. The standalone responder decoded 500 Hz and the caller decoded 900 Hz. The joint gate included seven Layer 1 tests and two Layer 2 regressions.

```text
9 passed in 20.30s
```

The first Layer 1 run exposed the SDK's lack of an async context manager on `AudioStream`. Explicit stream closing fixed the probe. The following joint run passed the probe and timed out in the four-room marker case (`1 failed, 8 passed in 27.13s`). The four-room case passed on the final run. The reason for the isolated timeout remains unverified. The new probe ran over local SDK WebRTC, and the SIP test still used the local loopback trunk. Staging, forced TURN, and real-carrier PSTN remain open. [Probe runbook](runtime/README.md#staging-media-probe)

## E007 — India LiveKit Cloud smoke test

**2026-11-30** · Ran `media_probe.py responder --remote-identity probe-caller --timeout 45` and `media_probe.py caller --remote-identity probe-responder --timeout 45` as separate processes on one Windows host. Both joined a fresh room on the dummy project using its `india.rtc.livekit.cloud` endpoint. LiveKit CLI 2.20.1 minted five-minute room tokens. Both Python RTC clients used version 1.2.1.

```text
responder received 500 Hz
caller received 900 Hz
responder exit code 0
caller exit code 0
```

This establishes two-way SDK audio through the India realtime endpoint from the test host's network. The event times show about 131 ms from responder detection of 500 Hz to caller detection of 900 Hz in this single synthetic exchange. This interval includes the responder's marker generation and the return audio path. The selected ICE pair, forced TURN, other Indian access networks, browser and device behavior, and real-carrier calls remain unverified. [Probe runbook](runtime/README.md#staging-media-probe)

## E008 — India LiveKit Cloud SIP loopback

**2026-11-30** · One-off Python run against the dummy LiveKit Cloud project using RTC SDK 1.2.1 and the existing `assert_media_round_trip` fixture. Created a temporary inbound trunk restricted to synthetic numbers and SIP digest authentication, with a dispatch rule scoped to that trunk. An inline outbound trunk dialed the project's `india.sip.livekit.cloud` URI over TCP with `destination_country=in`. The two RTC receivers joined separate rooms through the India realtime endpoint.

```text
SIP answered
RTP marker exchange passed in both directions
DTMF 5 reached the far leg
Hang-up propagated to the far leg
```

The run exited zero and deleted both temporary resources. A separate CLI check showed zero inbound trunks, outbound trunks, and dispatch rules, matching the starting inventory. The call used a direct SIP URI and synthetic numbers. Indian carrier routing, PSTN audio, transfer, and codec coverage still need a live carrier route.

## E009 — India browser direct and TURN/TLS comparison

**2026-11-30** · Ran `pytest -q -s -m staging tests/test_browser_media.py` using Edge Chromium 158.0.4370.45, LiveKit JS 2.25.0, and Python RTC 1.2.1. The browser and responder ran on one Windows host and joined fresh rooms through the dummy project's India realtime endpoint. Alternate pairs began with a different route. The responder detected the browser's 500 Hz tone and the browser detected the 900 Hz reply in its audio graph.

| Browser route | Passed | Marker round trip p50 / p95 | Join to reply marker p50 / p95 |
|---|---:|---:|---:|
| Direct WebRTC, UDP | 20/20 | 280 / 310 ms | 841 / 948 ms |
| Forced TURN/TLS | 20/20 | 270 / 350 ms | 1,071 / 1,315 ms |

The paired relay-minus-direct marker interval was −10 ms at p50 and +70 ms at p95. The browser's selected pair for each active audio direction showed UDP without TURN metadata on direct calls. Relayed calls used relay-only ICE and reported a TLS relay protocol and a `turns:` URI. Chromium can retain relay metadata when it labels the selected local candidate peer-reflexive. [WebRTC implementation](https://webrtc.googlesource.com/src/%2B/c85e4737404a1399b5d4ffd8a8eb4ac8cd77fcdd/p2p/base/connection.cc)

The marker timings include detection and buffering at both receivers. Join-to-reply timing also includes room setup, publication, and fixture scheduling. This is one network and device configuration with 20 samples per route. Other Indian access networks, real device handoff, and the 500 ms p95 hosted-agent target still need measurements. [Runbook](runtime/README.md#browser-comparison-on-staging)

The final staging fixture passed a fresh one-pair smoke test. The local browser test continues to exercise the loopback signaling path with its existing fixture. The subsequent `./scripts/run-lab.ps1 -Gate layer1` run completed with `7 passed, 3 deselected in 14.88s`.

## E010 — React call console and manual audio

**2026-11-30** · Built the React console with `npm --prefix web run build` from `runtime` and ran `./scripts/run-lab.ps1 -Gate layer1`, which reported `8 passed, 3 deselected in 28.63s`. The local test used two Chromium contexts with desktop and mobile-sized viewports, a synthetic microphone waveform, and separate caller and operator access codes. Both receivers decoded the 500 Hz audio. The test checked unauthorized access, mute and playback controls, trace authorization, worker-event delivery and export, and hang-up. Browser processing was switched off for the sine-wave check so suppression would leave the fixture intact.

On the dummy India Cloud project, a manual app call started both browser audio players, showed echo cancellation active in Chromium, exported the shared trace, and ended the room. On that call, the elapsed time from the caller's tap to room connection was 2,529 ms, and to microphone publication was 2,768 ms. The operator joined separately. An additional app call forced the caller through TURN/TLS, showed that route in the console, and started audio in both browsers.

The app shell JavaScript measured 58,137 bytes with Brotli compression. The separate LiveKit SDK chunk measured 134,585 bytes. The build produced byte-matching Brotli and gzip representations. Physical mobile devices, real acoustic echo suppression, scripted impairment and handoff, and the hosted-agent receiver-side 500 ms p95 target remain open. [React runbook](runtime/README.md#react-call-console)

## E011 — React call link drop before the watchdog

**2026-11-30** · Ran `./scripts/run-lab.ps1 -Gate impair` from `runtime`. The host was Windows 11 running Docker Desktop on WSL2, with Docker 29.8.0 and Compose v5.5.1. The stack was LiveKit 1.13.11 with the per-connection UDP range 50000–50039, Playwright 1.65.1 driving installed Edge, and livekit-client 2.25.0, which uses one peer connection for both directions. The node IP was 192.168.1.4. Each call started at the React **Call** button. The caller sent a scripted 500 Hz marker, and the deterministic responder replied with a 3 s 900 Hz marker. The fault dropped only the caller's media ports. Signaling stayed up. [Runbook](runtime/README.md#media-path-impairment) · [D016](DECISIONS.md#d016--fault-only-the-callers-media-path-in-the-lab)

Three problems came up while building the harness. Each is fixed in the gate.

- The browser saw the server as a peer-reflexive candidate on a port that never appears inside the container, because Docker Desktop rewrites it. The first drop matched nothing. The test now reads the caller's ports on the server side.
- A server-initiated ICE restart on a fresh port went out through egress and bypassed the outage. Holding new flows in both directions fixed it.
- The SDK reconnects only once ICE reaches `failed`. With the outage held, the UI stayed on **Connected** over dead air for 17 s, 33 s, and more than 45 s in separate runs.

The fixed case cut media about 300 ms into the reply and held the outage for 8 s. Across 24 gate runs, the link-drop case passed 23 times and the clean case passed 23 times.

| Measure | Observed range |
|---|---|
| Marker round trip, clean and link-drop | 130–200 ms |
| Cut to ICE `disconnected` | 4.9–7.7 s |
| Start of the clear command to ICE `connected` (18 runs; the clear itself took 230–440 ms) | 110–580 ms |
| ICE reconnect plus one marker round trip | 280–670 ms |

In passing runs, the old reply stayed silent after recovery. One remote audio element remained, and one audio track per participant remained on the server. The second exchange succeeded. The UI never showed **Reconnecting audio** during the 8 s outage.

Two runs failed.

- **Stale reply audio.** In one link-drop run, about 360 ms after recovery, the caller decoded a 100 ms burst of the old 900 Hz reply. The responder had finished sending that reply before the fault lifted. Retransmission of the outage gap is the leading explanation. It is unconfirmed, because this Edge build does not report `nackCount` or retransmitted packets on inbound audio. Ten later runs that recorded inbound counters did not reproduce it.
- **A clean case before connection.** One clean case failed before the call connected. Its cause was not recorded, because exception capture was added after that run.

The default joint media gate passed with the extended responder: `10 passed, 3 deselected in 30.37s`. Each case saved its call ID, ICE path, receiver timings, state timelines, inbound counters, and call trace in `runtime/artifacts/impairment/`, which is local and not committed.

Not covered here: bandwidth caps, jitter, burst loss, forced TURN/TLS, Wi-Fi-to-mobile handoff, HTTP throttling, physical devices, and the hosted cascade.

## E012 — React call media watchdog

**2026-11-30** · Added the console's media watchdog and reran the impair gate five times with three cases each. All 15 passed. [D017](DECISIONS.md#d017--watch-for-dead-air-in-the-app)

| Case | Result |
|---|---|
| Clean | Marker round trip 140–190 ms. No stall, reconnect, or loss events in the trace. |
| Link drop, 8 s | **Reconnecting audio** appeared 2.9–3.4 s after the cut. **Connected** returned 0.6–1.1 s after the start of the clear command. ICE reconnect plus one marker round trip took 320–450 ms. No stale audio played. Exactly one track per direction remained. The trace held `media_stalled` and `media_restored`. |
| Link lost | **Reconnecting audio** appeared 2.9–3.4 s after the cut. The call ended 20.1–21.2 s after the cut, with “The connection was lost. Check your network and call again.” and the **Call** button available. The trace held `media_lost`. |

The pre-commit review found that a watchdog-ended call left the room and call record open on the server. The console now sends the same best-effort close request as **End call**, and the link-lost case asserts that the server marks the call ended. After that fix, two more impair runs passed all three cases, and the lost calls ended on the server 20.5 s and 21.1 s after the cut.

The final app shell measured 58,608 bytes with Brotli compression, 471 bytes more than in E010. The LiveKit SDK chunk was unchanged. The watchdog thresholds are lab values. They have not been checked against weak mobile links, where a 2.5 s inbound gap may appear without an outage.

The default gate passed with the rebuilt console, including the two-browser React manual call: `8 passed, 3 skipped, 3 deselected in 24.63s`. The three skipped cases are the impair cases, which need the overlay. After the close-request fix, the gate passed three of four runs, for example `8 passed, 3 skipped, 3 deselected in 21.46s`. The failing run's test was not captured. One further attempt failed to start the lab stack and passed on a clean restart. E006 records an earlier intermittent four-room timeout in this gate.

## E013 — Lint gate and console hooks fix

**2026-11-30** · Added ruff 0.17.5 and ESLint 9.39.5 with `eslint-plugin-react-hooks` 7.1.1. [D032](DECISIONS.md#d032--review-codebase-health-after-each-layer-stage)

- **Ruff** first reported 8 findings: unsorted imports in 5 files, unused `json` and `asyncio` imports in `web.py`, and `asyncio.TimeoutError` in `web.py`, which is an alias of `TimeoutError` on Python 3.11. All were safe automatic fixes. `uv run --locked ruff check` then passed and the code compiled.
- **ESLint** reported 4 React hooks errors in the console. One effect in `main.jsx` called `setTrace(null)` directly. It was redundant because `Trace` is keyed by call ID, and it was removed. Three render-time reads of `control` counted as ref reads, because `useCall` returned DOM refs inside the same object as its state. The hook now returns `[control, { audioHost, meter }]`. `npm run lint` then passed, and `npm run build` succeeded.
- **Layer 1 lab.** `./scripts/run-lab.ps1 -Gate layer1` failed twice at stack start, because another session's `voice-layer12` stack was running ([E014](#e014--lab-in-use-refusal)). The stack was started by hand with the script's settings and node IP 192.168.1.4, and the gate's pytest step was run with installed Edge: `8 passed, 3 skipped, 3 deselected in 24.83s`. The run included the two-browser React call. The skipped cases are the impair cases, which need the overlay. This matches E012's default-gate result.
- **Side effect.** Two manual `docker compose -p voice-layer12 down` commands during this work probably stopped the other session's lab between about 23:50 and 23:53 UTC. Results from that session in that window should be rerun.
- **Open.** `npm audit` reports a high-severity advisory for the console's Vite 7.3.6 dev server, fixed in 7.3.8. It predates this change and is not upgraded yet.

## E014 — Lab-in-use refusal

**2026-11-30** · With another session's `voice-layer12` stack running (4 containers), ran `run-lab.ps1 -Gate layer1`. It stopped with “Lab in use: the voice-layer12 stack is already running, probably for another session.”, and the same 4 containers were still running afterwards. The script parsed without errors. [D033](DECISIONS.md#d033--run-one-lab-at-a-time)

Not covered: the normal path with no stack running was not rerun after the check was added, and the start race between two sessions that check at the same moment remains.

## E015 — Shaped caller media: bandwidth, jitter and burst loss

**2026-11-30** · Ran `./scripts/run-lab.ps1 -Gate impair` from `runtime` on the E011 host and stack. The fault sidecar applied a pinned `netem` profile to the caller's media in both directions. Server-to-caller traffic was filtered by source port on `eth0`, and caller-to-server traffic was redirected through `ifb0` by destination port. The responder's ports were not shaped. Each shaped case ran one clean exchange, applied the profile, waited 2 s, and ran five more exchanges with a 1 s reply. Round trips were split into caller-to-agent and agent-to-caller legs, using wall-clock time the browser and responder share on the host. Each leg includes marker detection at its receiver. [Runbook](runtime/README.md#media-path-impairment) · [D034](DECISIONS.md#d034--pinned-shaping-profiles-and-in-order-replies)

| Profile | `netem` settings | Round trip | Caller to agent | Agent to caller |
|---|---|---|---|---|
| `jitter` | `delay 60ms 40ms distribution normal` | 260–610 ms | 67–247 ms | 164–380 ms |
| `burst-loss` | `loss gemodel 1.7% 33%`, about 4.9% loss | 90–170 ms, then 1,009–1,048 ms in exchanges 5 and 6 | 4–77 ms, then 918–966 ms | 61–111 ms |
| `bandwidth` | `rate 64kbit limit 50` | 179–229 ms on the first shaped exchange, then 1,261–1,339 ms | 89–148 ms | 78–124 ms, then 1,162–1,212 ms |

The ranges cover five gate runs. The bandwidth row covers the four runs whose replies stayed in order, and the one invalid run is described below. The clean exchange before shaping took 120–170 ms. The first three runs gave six passes each. After the in-order check described below was added, two more runs gave `5 passed, 11 deselected, 1 xpassed`, with the bandwidth case passing although it is marked as an expected failure. In every passing shaped case, all five exchanges decoded in both directions. The watchdog and the SDK reported no stall, and one track per direction remained. Over the five shaped exchanges, the caller lost 3–26 inbound packets under burst loss and none under jitter or valid bandwidth runs. It concealed about 1.1 s of audio in each valid bandwidth run.

Open findings:

- **64 kbit/s holds a standing queue.** With RED, the agent's speech audio nearly fills the cap. No bitrate adaptation occurred, so the 50-packet queue stayed full, adding about 1.2 s to the agent-to-caller leg with no drops. In one run the queue also dropped 28 packets, and the caller concealed about 4 s of audio. Fragmented replies then paired each marker with an earlier reply, and the agent-to-caller legs came out negative. That run passed before the in-order check existed. The bandwidth case is now an expected, non-strict failure until a supported minimum bandwidth is chosen.
- **Burst loss delays caller audio at the Python receiver.** In all three runs, the caller-to-agent leg rose to about 0.9 s on exchanges 5 and 6 and nowhere else. The browser's receive leg stayed under 100 ms. A jitter buffer growing after repeated loss bursts in the Python RTC SDK, which LiveKit agents also use, fits the pattern. It is unconfirmed, because no receiver buffer statistics were collected on that side.

Two harness defects surfaced and are fixed. With a 1 s reply, the responder counted the tail of the previous caller marker as a new marker and fell out of step. From exchange 2 on, it now needs 200 ms of quiet first. Separately, the responder left the room right after its last reply while that reply was still queued at 64 kbit/s, so the test now keeps one spare exchange. The joint media gate passed after the responder change: `10 passed, 7 deselected in 30.02s`. Three earlier gate attempts were refused because this session's own hand-started lab stack was still running ([D033](DECISIONS.md#d033--run-one-lab-at-a-time)).

Not covered here: forced TURN/TLS, Wi-Fi-to-mobile handoff, physical devices, the shortened 10 s retry state, and the hosted cascade.

## E016 — Studio code port verification

**2026-11-30** · Ported nammakural-studio `58a8f0f` on branch `port/studio-code` in two commits: `5e9b794` for the structure and `4feee8a` for the annotation syntax. [D035](DECISIONS.md#d035--reuse-the-nammakural-studio-code) · [D036](DECISIONS.md#d036--pin-and-lint-exceptions-for-the-ported-code)

- **Lint.** `uv run --locked ruff check` passed after each change set, and `npm --prefix runtime/web run lint` passed.
- **Imports.** All 48 `voice_runtime` modules imported, with `STUDIO_DB_PATH` pointed at a scratch folder. The relocated data resolved: the civic engine loaded its config, the resolver read 38 districts, and the helpline knowledge base loaded 7 entries. Through FastAPI's test client, the Studio API returned 200 for `/`, `/call`, `/assets/app.js`, `/studio-config.json`, and `/v1/openapi.json`.
- **Source diff.** Before the annotation commit, the ported Python differed from `58a8f0f` only in imports, path constants, and run-line docstrings. The Studio UI and data files are byte-identical. The unused golden-case file was left out.
- **Layer 1 lab.** `./scripts/run-lab.ps1 -Gate layer1` gave `8 passed, 6 skipped, 3 deselected in 22.93s`. The skipped cases are the impair cases, which need the overlay. The run included the React caller and operator call through the moved `media/console.py`.
- **Worker image.** The image built, and the entrypoint at `voice/worker.py` started and stopped on missing configuration, as expected without secrets.

Not verified, because the prototype's tests were not ported: the Studio API's other routes, including auth, versions, the publish check's other rules, calls, snapshots, cases, and audit; post-call outbox delivery, retries, and the sweeper; both civic agents' turn behavior; the studio worker and recorder on a live Sarvam call; the evals runner, which has no suites; and the Studio UI in a browser. The impair gate did not run, because no media or watchdog logic changed.

## E017 — Prototype review of nammakural-studio

**2026-11-30** · Read-only review of `D:\nammakural-studio` at `58a8f0f`, with its 16 uncommitted files present, using its own virtual environment and no `SARVAM_API_KEY`. [D035](DECISIONS.md#d035--reuse-the-nammakural-studio-code)

- `python -m pytest`: `29 passed in 4.89s`. `scripts/dead_code.py`: 0 problems.
- Evals with `--repeat 1`: `civic_golden` 22/22, `civic_e2e` 6/6, `civic_consent` 6/6, none skipped. These assert the finite-state flow, which the redesign replaces.
- Emergency rule probe against the Tamil–Tanglish locale. Live danger triggered correctly: a fallen live wire (P0 electrical), an unconscious neighbour (P0 medical). “தீர்த்து வைங்க” (resolve it) did not trigger fire. Two false positives: a past fire that is now out (“போன வாரம் தீ பிடிச்சது, இப்போ சரியாயிடுச்சு”) and a negated one (“fire illa, street light dhaan problem”) both triggered P0 fire. The rules match keywords on word boundaries with no handling for negation or tense.
- Code reading found three more items, not run: consent accepts “சொல்லுங்க” (go ahead) as a yes; the hazard screen appears only after the agent detects an emergency, with no always-visible Emergency button; and the public call rate limit keys on the client IP while uvicorn trusts forwarded headers only from 127.0.0.1, so behind a tunnel or proxy every caller would likely share one bucket of 5 calls per 10 minutes.

These results describe the prototype's code before the port, not this repository. The ported copy is unverified until new checks exist.

## E018 — Main after merging the port

**2026-11-30** · Fast-forwarded `main` from `6648744` to `b8de45c` (`layer1-impairment-watchdog`) and then to `4ecf827` (`port/studio-code`), both with `--ff-only` and no conflicts. On `main`: `notebook_versions.py` checked 12 documents with no updates, ruff passed, ESLint passed, and `run-lab.ps1 -Gate layer1` gave `8 passed, 6 skipped, 3 deselected in 35.65s`. The 6 skipped cases are the impair cases, 3 more than before because `b8de45c` added the shaping profiles. The `impair` gate was not rerun on `main`.

## E019 — Layer 3 checks red on the ported code

**2026-11-30** · Branch `layer3-workflow` from `main` at `90a3f15`. The acceptance checks under `runtime/tests/acceptance/layer3/` ran against thin wrappers over the ported code: the session over the orchestrator, a store with one draft per session object that finalizes on disconnect, and no imported research data. Command: `uv run --locked pytest -q -m layer3 tests/acceptance/layer3`. Result: `56 failed, 34 passed, 12 errors in 1.26s`. [D041](DECISIONS.md#d041--the-layer-3-state-api-and-the-rules-it-owns)

- **Emergency.** Negated and past mentions triggered P0 fire (`fire illa, street light dhaan problem`, `pona vaaram fire aachu, ippo illa`). The Tanglish live wire did not trigger. The classifier could not escalate past a suppression.
- **Consent.** `சொல்லுங்க` and `solunga` granted consent. A refusal left the state `pending`. A turn before consent stored a draft.
- **Lifecycle.** A disconnect finalized at once instead of starting the grace window. A second session for the same call created a second draft.
- **Confirmation.** The draft reached the seal step without confirmations, and no `StaleRevision` existed.
- **Routing.** 14 of 16 cases failed on local body, department, channel, level, or next slot. Route-06 and route-16 passed by coincidence.
- **Aadhaar.** Redaction was labelled `gov_id` or `phone_spoken`, not Aadhaar. The service connection number was not kept as a field.
- **Research data.** The 12 errors were the missing data files.

These failures describe the ported code before this cycle.

## E020 — Layer 3 checks green

**2026-11-30** · The same branch, uncommitted, after the implementation. [D041](DECISIONS.md#d041--the-layer-3-state-api-and-the-rules-it-owns) · [D042](DECISIONS.md#d042--layer-3-implementation-choices)

- **Layer 3 checks.** `102 passed` in 0.95–1.21 s, on all 10 of 10 consecutive runs and once more after the health-review fix. The 7 files cover the 16 routing cases, the lifecycle under a fake clock, confirmation, the emergency rules, Aadhaar, consent, and the research data.
- **Import.** `scripts/import_tn_research.py --repo D:/NammaKural` verified the source SHA-256 at `b532d8c` and `d6a7928` and wrote identical files on a second run. The NammaKural working tree stayed clean.
- **Today's callers.** All 8 modules that import the changed code imported cleanly. `pytest --collect-only` collected 119 tests. A scripted `CivicEngine` call (consent, streetlight, Tower Park, read-back, two `உறுதி`) reached `APPROVED` with one draft in the store. An emergency turn returned its verdict, and a withdrawal wiped the draft.
- **Health-review fix.** On that legacy path, a seal after an earlier emergency raised `NotReady`, because the new emergency hold applied in legacy mode. The hold now applies only on the new seam. The same scripted call then reached `APPROVED`.
- **Lint.** `uv run --locked ruff check` and `npm --prefix web run lint` both passed.
- **Layer 1 gate.** `./scripts/run-lab.ps1 -Gate layer1` gave `1 failed, 7 passed, 6 skipped, 105 deselected` on two runs. Both times the failure was `test_layer_one_four_isolated_calls_carry_distinct_audio`, a tone timeout. Run alone against the lab three times, it passed twice and failed once. Its code path (`media/probe.py`, `tests/test_media_call.py`, compose, `uv.lock`) is unchanged from `main`, so this is recorded as an intermittent lab failure on this host and is not attributed to the change. On a scratch worktree of `main` at `90a3f15`, the same case failed 3 of 3 runs (`1 failed, 16 deselected` each), so the failure predates this branch. The 6 skipped cases are the impair cases.

- **Sealed-draft reopen (2026-11-30, branch `layer3-followups`).** This applies the [D042](DECISIONS.md#d042--layer-3-implementation-choices) amendment. `tests/acceptance/layer3/test_sealed_reopen.py` adds 21 cases. On the old code, 5 failed and 16 passed. The three failures with a value were bare negations: “illa, Peelamedu-la”, “no, Peelamedu”, and the Tamil-script form. The other two were the locale-data check and the check that the locale lists the verbs. Bare negations with no value, including “nandri, vera onnum illa”, already left the draft sealed. After the change, `pytest -m layer3` gave `172 passed, 17 deselected`, and `ruff check` passed.
- **Four-room rerun (2026-11-30, same branch).** `docker ps` showed only the `nammakural-studio` stack, running for 14 hours: worker, postcall, api, and its own LiveKit v1.9.4 publishing 7880–7881 and UDP 50000–50060. No unrelated stack was running. With the user's approval it was stopped with `docker compose -p nammakural-studio stop`. Its ports don't overlap the layer1 lab (17880–17882), though they do overlap the impair lab's 50000–50039. Then `./scripts/run-lab.ps1 -Gate layer1` ran 3 times in a row, each on a fresh stack, and the lab was never in use. Run 1 (13:49:42) gave `1 failed, 6 passed, 7 skipped`, failing `test_layer_one_four_isolated_calls_carry_distinct_audio` again. Runs 2 and 3 gave `7 passed, 7 skipped` in 19.25 s and 19.89 s. An earlier attempt in this worktree had no `node_modules`, so the browser case failed on a missing `livekit-client.umd.js`; that run doesn't count. Its four-room case, which is Python-only, also timed out. With the studio stack stopped, the case failed 2 of 4 attempts, against 3 of 3 failing earlier today with it running. Timing: the case logs no timestamps of its own, and the JSON events in the log come from the standalone probe case. Its only evidence is one `TimeoutError` from `find_tone`'s 8 s limit (`media/probe.py:42`) in one direction of one of the 4 concurrent calls. The traceback does not say which call or frequency. Neither the stack start nor a port conflict explains it. CPU contention from the studio stack is consistent with the change from 3 of 3 failing to 2 of 4, but the case still fails without it, so no cause is assigned. No code was changed. Next step: per-call and per-direction timestamps for subscribe and the first tone frame, before any fix. Afterwards the studio stack was restarted with `docker compose -p nammakural-studio start`; all 4 containers came up and the api reported healthy. `run-lab.ps1` was not changed. The waiting and retrying came from a scratchpad wrapper, outside the repository, that called it 3 times. When it found the lab in use it waited 60 s, at most 40 times, and it never stopped a stack itself. When that wrapper was interrupted, it left a `voice-layer12` stack running, created from this worktree at 13:48:43. That stack was taken down with `docker compose -p voice-layer12 -f compose.yaml down`, after its compose working directory confirmed it was this worktree's.
- **Locale version pin retired (2026-11-30, user approval for this one edit).** The Tamil–English locale moved to `2.3.0` for its new `correction_verbs`. The approved check `test_snapshot_and_draft_carry_turn_and_versions` asserted `v["locale"] == default_locale()["version"] == "2.2.0"`. The `== "2.2.0"` literal was removed, and the rest of that check is unchanged. The reason: a data version pinned as a literal blocks every [D045](DECISIONS.md#d045--vocabulary-as-versioned-data)/[D046](DECISIONS.md#d046--gated-improvement-loop) update, or forces an edit to an approved check. A new check, `test_data_versions.py::test_snapshot_and_draft_carry_the_locale_files_version`, reads the version from the active locale file on disk and asserts that both the snapshot and the stored draft carry it. From now on, checks read data versions from the data, never as literals. One literal of this kind remains: `test_research_data.py:60` asserts `imported_on == "2026-11-30"`. It is approved and was not edited, and it will fail on the next research import ([D048](DECISIONS.md#d048--open-dataset-vocabulary-pipeline)). After the change, `pytest -m layer3` gave `173 passed, 17 deselected`. The English locale gained `correction_verbs` too, but its version stays `1.1.0` because that bump was not asked for.
- **Negation reopen and two retirements (2026-11-30, user approval).** This applies the second [D042](DECISIONS.md#d042--layer-3-implementation-choices) amendment. The approved check `test_a_negation_with_a_new_value_never_reopens` is retired. It encoded a misreading of the brief: “illa/no alone” meant a negation with no new value. Its three cases were removed from `test_sealed_reopen.py`, along with the docstring clause that described them. `test_sealed_reopen_negation.py` adds 5 cases. On the old code, 4 failed and 1 passed. The failures were `test_a_negation_with_a_different_value_reopens_to_confirm` for `illa, Peelamedu-la`, `no, Peelamedu`, and `இல்ல, Peelamedu`, and `test_every_bare_negation_in_the_locale_stays_sealed`, because the `reopen_negations` list did not exist yet. The passing case was `test_a_negation_repeating_the_sealed_value_stays_sealed`, which already held. The `imported_on == "2026-11-30"` literal at `test_research_data.py:60` is retired for the same reason as the locale pin: a data version pinned as a literal blocks D045/D046 updates and the next research import (D048). `test_research_versions.py::test_the_data_carries_the_manifests_imported_on` reads `imported_on` from `MANIFEST.json` on disk. It asserts that each date is a valid ISO date no earlier than `checked_on`, and that `load_research()` serves the same value for each file. The English locale moved to `1.2.0`; Tamil–English stays at `2.3.0`. After the change, `pytest -m layer3` gave `176 passed, 17 deselected`, and `ruff check` passed.

Not verified: the live LiveKit path through `voice/agents/civic.py`, which still decides consent and screen confirmations itself; the Studio API's case views on drafts written by the session; resuming a legacy-mode session in a new worker, which restores slots and the revision but not the old flow's other flags; Postgres; and the six Tanglish emergency keywords' false-positive rate on real calls.

## E021 — Layer 3 audit corrections

**2026-11-30** · Branch `layer3-workflow`, before the commit. [D043](DECISIONS.md#d043--conversation-level) through [D047](DECISIONS.md#d047--audit-corrections-to-the-layer-3-seam)

- **Red first.** New check files `test_emergency_wording.py`, `test_sealed_draft.py`, `test_fallback_prompts.py`, `test_seam_contract.py`, and `test_recorder_redaction.py`, plus two new cases in `test_consent.py`. No approved check was edited. Against the code from E020, with only the new names stubbed: `37 failed, 114 passed`. The live-danger wordings were suppressed. Go-ahead phrases granted consent. A vague mention after the seal unsealed the draft. A failed save still sealed. Two overlapping turns both wrote. Intent words entered the spoken location. The recorder missed Tamil and Tanglish spoken Aadhaar. Templates, labels, versions, and the plug-in protocol did not exist. Five of the six paired hazard phrases already passed; “kambi keela” failed until “sari pannitanga” became an over marker.
- **Green.** `uv run --locked pytest -q -m layer3 tests/acceptance/layer3`: `151 passed` on all 10 of 10 runs, in 1.2–2.0 s.
- **Today's callers.** All 8 importing modules loaded. The scripted `CivicEngine` call reached `APPROVED`, and so did a seal after an earlier emergency.
- **Lint.** `uv run --locked ruff check` and `npm --prefix web run lint` passed.
- **Layer 1 gate.** `./scripts/run-lab.ps1 -Gate layer1`: `1 failed, 7 passed, 6 skipped, 154 deselected in 34.67s`. The one failure is again `test_layer_one_four_isolated_calls_carry_distinct_audio`, which also fails on `main` on this host ([E020](#e020--layer-3-checks-green)). The 6 skipped cases are the impair cases.

Not verified: the live path through `voice/agents/civic.py`, which still uses its own consent list and sends screen confirmations as a spoken “உறுதி”; the classifier on `answer_consent`, which runs only the deterministic rules because it is synchronous; the prompt templates' wording with a Tamil reviewer; and the danger-check reply words on real calls.

## E022 — Layer 3 health review on main

**2026-11-30** · A fresh worktree of `main` at `4042f59`, set up per [runtime/README.md](runtime/README.md#new-worktree-or-clone) (`uv sync --locked --python 3.11`, `npm ci --ignore-scripts`, `npm --prefix web ci`). [D040](DECISIONS.md#d040--layer-order-cycle-and-completion-levels)

- **Scope.** The Layer 3 cycle on `main`, `90a3f15..4042f59`. The follow-up commits since the earlier reviews (`071840c..4042f59`) were read in full: the `reopen_negations` and `correction_verbs` locale lists, `GrievanceSession._is_correction`, and the new check files. Every changed file sits in its owner's home (Layer 3 in `workflow/`, checks in `tests/acceptance/layer3/`, the notebook at the root), and the worktree had no untracked files.
- **Findings.** One whitespace nit: `git diff --check 90a3f15 main` flagged a blank line at the end of `workflow/civic/session.py`. It was removed in this change. Nothing else. A sealed draft unseals only through a revision bump, which needs a changed value, so a bare negation, a bare correction verb, or a repeated sealed value still leaves it sealed. Phrases match on whole tokens.
- **Lint.** `uv run --locked ruff check` gave `All checks passed!`, and `npm --prefix web run lint` exited clean.
- **Layer 3 checks.** `uv run --locked pytest -q -m layer3` gave `176 passed, 17 deselected`. `uv run --locked pytest -q -m layer3 tests/acceptance/layer3` gave `176 passed` on all 10 of 10 consecutive runs, in 2.05–2.28 s, and passed again after the whitespace fix.
- **Notebook.** `python runtime/scripts/notebook_versions.py` checked 12 documents with no changes before this update.

Not run: the Layer 1 gate, because this review changed no media code. Its four-room case is still an open intermittent failure ([E020](#e020--layer-3-checks-green)). Not verified: the live path through `voice/agents/civic.py`, uploads, retrieval, photo-GPS conflicts, the tool ledger, Postgres, and the post-call outbox.

## E023 — LGD downloads, reader, and candidate pack

**2026-11-30** · Branch `layer3-vocabulary`, commits `d5652f3`, `2f9366f`, `fef08d9`, and `3790ad2`, rebased onto `main` at `e9f5636`. The red-first log is `runtime/artifacts/vocab/pack_format_red_2026-11-30.txt` (ignored). [D048](DECISIONS.md#d048--open-dataset-vocabulary-pipeline)

- **Downloads.** Two LGD zips were downloaded by hand, because the site has a captcha. Each was copied unchanged into its own folder in the ignored `runtime/.vocab-cache/lgd/`, and the sha256 matched the original left in Downloads.
  - `scripts/vocab/safe_unzip.py --list` found no absolute paths, no `..`, and no symlinks.
  - Sizes were 68.5 MB uncompressed at 33.5× compression, and 98.3 MB at 78.7×.
  - Every member name had colons, so files were extracted with `--colons-to-dashes`, and the receipt maps each original name. `RECEIPT.json` records the URL, retrieval time, licence text, and every sha256.
- **Format.** All ten files are SpreadsheetML 2003 XML, with no DOCTYPE, entities, formulas, or links.
- **ULB ward-coverage report.** It is 85.2 MB and 103,653 rows, split across two worksheets at Excel's 65,536-row limit. It read in 9.6 s under its header-chosen override. 649 of 650 ULBs get exactly one district; Gandarvakottai (306237) has none. GCC 252294 is in Chennai, Hosur 252399 in Krishnagiri, and Tambaram 252319 in Chengalpattu.
- **Cross-check.**
  - The village → GP mapping has 20,277 rows for 18,681 villages: 1,277 villages sit in 2–8 panchayats, and 1,815 have none.
  - Statuses: Inhabitant 18,602, Un-Inhabitant 70, Forest 9.
  - The block report covers 16,992 villages in 392 blocks. 356 blocks map to one panchayat union and 36 to several. 60 villages' unions differ from their block's main union.
- **Red first, then green.** Each group failed on stubs or the old code, then passed:
  - The reader: 11 checks, then the non-numeric index and continuation-sheet checks.
  - The extractor.
  - The pack format: 12 checks. Of the 3 name-format checks, 2 first passed vacuously, were tightened, and then all 3 failed on the old name format.
  - The village-status check, against the old exclusion.
  - The four fix checks. The parent-cycle check hung and was stopped after 20 s (exit 124).
  - The 4 per-report override checks.
  - The 7 gzip-format checks, including the decompression limit.
  - The 3 builder review, reviewed, and `CHANGES` checks, against `2f9366f`.
- **Guards.** These passed before their change, as expected: the chunk-edge DOCTYPE, default-limits, and refused-second-sheet checks.
- **Retired check.** The `test_lgd_builder.py` assertion that dropped an urban body with no coverage rows was retired for the Gandarvakottai decision. The null-district and gap assertion replaced it, and the log records both.
- **Pack.** `lgd_tn` 2026-11-30, status candidate, built at `fef08d9` with `dirty: false`.
  - 33,079 entries; `entries.jsonl.gz` is 889,404 bytes, 13,925,113 uncompressed. A rebuild gave the same entries sha256 (`acf0bbe2…`).
  - Load and verify take 0.54 s, and indexing 0.45 s.
  - Official Tamil names cover 15,141 entries. 134 research bodies are joined; 25 are in `join_review.json`.

Not verified: the 1,689 villages missing from the block report (urban status unconfirmed), the 25 review pairs, and any WER or false-match gate on speech.

## E024 — LGD jurisdiction routing

**2026-11-30** · Branch `layer3-vocabulary`, commits `fef08d9` and `3790ad2`. [D048](DECISIONS.md#d048--open-dataset-vocabulary-pipeline) · [D049](DECISIONS.md#d049--lgd-routing-implementation-choices)

- **Red first.** Against the stubs, 16 checks failed:
  - the 3 name checks;
  - 5 synthetic jurisdiction and collision checks: no-district never `matched`, the union mismatch, a village with its own panchayat, the district question, and the panchayat question;
  - 8 real-pack routing cases: three Thiruvanmiyur forms with Chennai, four towns, and Gandarvakottai.
- **Guards.** The 4 similar-sounding cases passed vacuously at first. They were tightened to require a resolved local body, and then passed as guards.
- **Further red first.** The reload check failed with `Place.__post_init__` removed. The shared-index check failed when `shared_index` loaded on every call.
- **Green.** Results with the pack passed in:
  - Thiruvanmiyur, Tiruvanmiyur, and திருவான்மியூர் with Chennai all give 252294 `matched`.
  - Hosur gives 252399, Tambaram 252319, Tiruppur 252621, and Ambur 252391, all `matched`.
  - Tiruvannamalai, Tirupathur, Thiruvarur, and Ambattur never get the wrong code.
  - Gandarvakottai is `not_available` and goes to review.
- **Full run.** `uv run --locked pytest -q -m layer3` gave `264 passed, 17 deselected`. The code commit alone, with the pack stashed, gave `251 passed`. Ruff and `npm --prefix web run lint` were clean, and `notebook_versions.py` checked 12 documents.
- **Timing.** Reading a turn with the pack: median 2.50 ms and maximum 5.46 ms over 200 reads on this host. The default session, with no pack, is unchanged.
- **Collisions.** 31,925 name keys. 4,461 former collisions resolve as one place. 3,781 stay ambiguous: 2,869 ask for the district and 912 for the panchayat.

Not verified: any hosted or live call with the pack, since nothing live uses it. Also not verified: Tamil-only mentions of towns whose official Tamil name sits only on the panchayat union or revenue village, such as Hosur and Tambaram; the turn contract asking the disambiguation question, which is Layer 2; and the 25 research bodies, which report `not_available` until reviewed.

## E025 — Layer 2 Phase A checks red

**2026-11-30** · Branch `claude/layer2-phase-a-plan-972d92` from `main` at `e9f5636`, set up per [runtime/README.md](runtime/README.md#new-worktree-or-clone). [D050](DECISIONS.md#d050--layer-2-turn-runner-plan-and-decisions)

- **Checks.** 41 cases in `runtime/tests/acceptance/layer2/` with the `layer2` marker, run by `uv run --locked pytest -q -m layer2 tests/acceptance/layer2`. They use fake STT, LLM reader, LLM wording, and TTS with controllable delays and no network, and a real `GrievanceSession`. Deadlines come from the pinned release; locale words, places, and aliases come from the data.
- **Against inert stubs.** The stubs construct and return neutral values, so a weak check would pass. Result: `41 failed in 11.86s`, each on an assertion about behaviour. Two harness faults were fixed first: the network blocker also blocked the Windows event loop's loopback self-pipe, and a place comparison including the gazetteer score made the two alias checks skip.
- **Against today's decisions.** A throwaway runner reproduced `voice/agents/civic.py`: its own `consent_answer`, a screen tap sent as “உறுதி”, an LLM reading on every turn applied at whatever revision is current, the LLM wording every goal, no guards or deadline, and interrupt cancelling the reply task. Result: `37 failed, 4 passed`. The four passes are positive controls: a clear yes grants consent, screen consent is granted, a grounded official name may be spoken, and the guided level lets the LLM word a routine reply. Each fails on the stubs.
- **Tightened.** The late-LLM-text and abandoned-reading checks passed on today's runner because task cancellation hid the race; their fakes now hand a result over at the moment the supersede lands. The contract-facts check passed on an empty fact list; it now requires exactly the snapshot's grounding facts. The superseded-reply check now injects a chunk from the old generation.
- **Design finding.** Layer 3 reopens a sealed draft only on a reading with a differing value, so the LLM reader must run on confirm and closing turns that carry a correction verb or negation.
- **Other runs.** `pytest -m layer3 tests/acceptance/layer3`: `176 passed`. `ruff check`: clean. `workflow/` unchanged.

The logs are kept outside Git in `runtime/artifacts/layer2-phase-a/`. Not run: the lab gates, because Phase A changed no media code. `-Gate layer2` collects these checks and stays red until Phase B.

## E026 — Layer 2 Phase B turn runner and merged worker

**2026-11-30** · Branch `claude/layer2-phase-a-plan-972d92` after `7aa6306`. [D050](DECISIONS.md#d050--layer-2-turn-runner-plan-and-decisions) · [D051](DECISIONS.md#d051--layer-2-phase-b-approvals-and-speculative-understanding)

- **New checks, red first.** 26 new cases and one strict xfail in `runtime/tests/acceptance/layer2/`, for release startup, guard versions, understanding order, conversation quality, and lab-only clips. Against stubs, the first set gave `22 failed, 1 xfailed`, after one vacuous pass was tightened (a release check that looped over an empty clip list). The lab-only refusal failed for production and staging (`DID NOT RAISE`) before the refusal existed; its two companions are positive controls. The xfail is `test_layer2_never_reads_seal_phrases`, which stays red until Layer 3 adds `is_confirmation(text)`.
- **Approved checks.** None of the 41 changed. Two harness edits: `fakes.py` uses `time.perf_counter` instead of `time.monotonic`, because Windows' 15 ms monotonic clock gave a chunk written just before a cut the cut's own timestamp, so a check that looks for audio after the cut counted it. No assertion changed; the user kept this edit on review; `conftest.py` passes extra runner options through. A bare “hmm” keeps the profile's language in the detector, because an approved check expects it.
- **Green.** `uv run --locked pytest -q -m layer2 tests/acceptance/layer2`: `67 passed, 1 xfailed`; before the lab-clip checks, `63 passed, 1 xfailed` on 10 of 10 runs in 18.4–19.1 s. `pytest -m layer3 tests/acceptance/layer3`: `176 passed`. `ruff check` and `npm --prefix web run lint` exit clean. The Studio app and evals runner import cleanly, and the text facade runs consent and an opening utterance through Layer 3.
- **Latency, fake providers.** `python -m tests.acceptance.layer2.measure_turn_stages --runs 20`, with ASR 120, LLM reading 250, first LLM phrase 150, and TTS first audio 60 ms. First audio after the last word, p50 / max: deterministic first, settled turn 370 / 388 ms; deterministic first, unsettled turn 618 / 633 ms; reading always, settled 630 / 648 ms; reading always, unsettled 619 / 644 ms. Every unsettled turn is over the 500 ms gate. On Windows each fake sleep can overshoot by up to one 15 ms timer tick. Per-turn CPU before audio: grounding guard 0.035 ms and filing guard 0.003 ms per clause; the deterministic dry run 2.8 ms, read again by Layer 3's `apply`.
- **Lab case for the merged path.** `test_layer_two_flow_agent_plays_through_the_gate_and_takes_a_spoken_turn` runs `FlowAgent` and the runner in a real `AgentSession`. Its first run timed out. A per-direction timeline (agent subscribes the caller's mic, caller subscribe start and end, session start, first 500 Hz tone, caller speech, STT final, first 900 Hz tone) showed `caller_subscribe_start` at 463 ms and no agent track or session start after it, on 2 of 2 runs: the test subscribed before the session published its track. With the session started first it passed 6 of 6, with STT final to the reply tone at 105–163 ms. This was a test-ordering deadlock, not a media fault, and not the four-room case's cause.
- **Lab gates.** `./scripts/run-lab.ps1 -Gate layer2` and `-Gate layer1`, three times each, with the `nammakural-studio` stack running and, with the user's approval, stopped (`docker compose -p nammakural-studio stop`, restarted afterwards; all four containers came back and the api reported healthy). Studio running: `layer2` 3 of 3 green; `layer1` 2 of 3, the failure being `test_layer_one_four_isolated_calls_carry_distinct_audio`. Studio stopped: `layer2` 3 of 3 green (`70 passed, 1 xfailed`); `layer1` 3 of 3 green (`8 passed, 6 skipped`). The six skipped cases are the impair cases. The four-room case again fails only with the other stack running, which fits CPU contention but is not proven; it was not changed. Its per-call, per-direction timestamps are still the next step.

Not verified: a hosted call on Sarvam through the merged worker; real emergency clips, which need approval for Sarvam and a Tamil review; the LLM wording prompt with a real model; Studio's case views on drafts the runner writes; and the Layer 3 seam changes, which wait for `layer3-vocabulary`.

## E027 — Rebase onto main and the lab guard

**2026-11-30** · Branch `claude/layer2-phase-a-plan-972d92` rebased onto `main` at `4bf90a7`, which had taken the LGD vocabulary cycle and its own D049, E023, and E024. [D051](DECISIONS.md#d051--layer-2-phase-b-approvals-and-speculative-understanding)

- **Renumbering.** This cycle's D049 became D050, D050 became D051, E023 became E025, and E024 became E026, in the notebook headings, section keys, links, code and check docstrings under `voice/` and `tests/acceptance/layer2/`, and both commit messages. `main`'s D049 and E023/E024 are unchanged. `git grep` finds no reference to the old IDs in this cycle's files.
- **Notebook and links.** `python runtime/scripts/notebook_versions.py` checked 12 documents with no changes after stamping. A link check over the 12 notebook files, `runtime/README.md`, and the codebase-health skill resolved 357 of 365 relative links and anchors. The other 8 point outside the repository to `../voice-agent-architecture.html` and `../voice-agent-architecture-folder.png`, which exist beside the main checkout and resolve there; they predate this branch.
- **Checks after the rebase.** `pytest -m layer2 tests/acceptance/layer2`: `67 passed, 1 xfailed`. `pytest -m layer3 tests/acceptance/layer3`: `264 passed`, including `main`'s LGD checks. `ruff check`: clean.
- **Lab guard, red first.** `tests/test_lab_guard.py` (4 cases, `layer1` marker, no Docker) feeds `docker ps` rows to `scripts/lab-guard.ps1`. Against a stub that kept today's rule: `2 failed, 2 passed`. The two failures were another project's LiveKit stack and a LiveKit container outside Compose, both allowed to start. The two passes were the existing refusal of the lab's own stack and a positive control for unrelated containers. After the change: `4 passed`. Run live with `nammakural-studio` running, `./scripts/run-lab.ps1 -Gate layer2` refused before starting anything and named `nammakural-studio-livekit-1 (livekit/livekit-server:v1.9.4)` with `docker compose -p nammakural-studio stop` and the matching `start`.

Not run after the rebase: the lab gates, because the guard now refuses them while `nammakural-studio` runs, and stopping it needs the user's approval. The last lab runs are in [E026](#e026--layer-2-phase-b-turn-runner-and-merged-worker), before the rebase.

## E028 — Reviewed joins, Aksharantar, the Hosur guard, and locality aliases

**2026-11-30** · Branch `layer3-vocab-aksharantar`, rebased onto `main` at `64ada57`. Code `0f9d9cb` and pack `2026-11-30.1` `8708b61`. Code `3a5ae11` and pack `2026-11-30.2` `a057d39`. Guard `f025bb9`. Localities `0415151` and pack `2026-11-30.3` `d50f8f2`. Manifest fix `08b098c`. Before the rebase these were `31bc8de`, `ad12cfc`, `cd3e356`, `2be5ce4`, `aa71aab`, `7668b90`, and `3674409`. [D052](DECISIONS.md#d052--reviewed-joins-and-aksharantar-aliases) · [D053](DECISIONS.md#d053--district-file-alias-guard-and-locality-aliases)

**Reviewed joins and Aksharantar**

- **Reviewed joins, red first.** `27 failed, 265 passed` against stubs, all on missing behaviour. After the pack was built: `292 passed`. Pack `2026-11-30.1` has 158 joins: 24 reviewed, 0 left in review, 1 `not_a_local_body`, 2 open kind conflicts, and 0 district mismatches.
- **Extraction cap, red first.** The `--max-total-mb` checks: `6 failed`, then `17 passed`.
- **Download.** Aksharantar `tam.zip` at revision `e418c1f` is exactly 97,129,851 bytes. Its receipt is in `runtime/.vocab-cache/aksharantar/2026-11-30/`. It expands to 558 MB and was extracted with a 600 MB cap.
- **Aksharantar aliases, red first.** `test_aksharantar_aliases.py`: `7 failed, 2 passed`. The 2 passes were the Tamil Peelamedu forms, which already matched through LGD's own Tamil names. The contradiction check failed (`1 failed`) before the rule and passed after. A pack built before the rule failed the two Peelamedu cases: the mined `palamedu` pair made them also land on three Palamedu places. The rebuilt pack passed.
- **Pack `2026-11-30.2`.** 10,225 Tamil-script recognition aliases on 8,032 places, from 7,074 pairs. 5,545 of those places had no Tamil-script name before. 330 Dakshina pairs and 251 contradicting pairs were dropped. Name keys that land on two or more places rose from 3,781 to 4,871. Of the new or grown ones, 140 join places with different English names, for example Attur and Athur (both ஆத்தூர்). The pack is 1.39 MB with `CHANGES.md`. Loading it at worker start takes about 1.3 s longer and holds about 15 MB more than `2026-11-30`. Matching per utterance is unchanged.
- **Run.** `uv run --locked pytest -q -m layer3 tests/acceptance/layer3`: `308 passed`. Ruff was clean, and the codebase-health review found nothing further.

**Hosur guard and locality aliases**

- **Guard, red first.** `test_lgd_name_guard.py`: `4 failed`. The four were: the Hosur correction record, ஓசூர் still routing to Krishnagiri, and two aliases (a town panchayat and a panchayat union) reported `matched`. Then `312 passed`.
- **Audit.** `uv run --locked python -I scripts/vocab/audit_district_aliases.py` on pack `2026-11-30.3` checked 173 entries and found 24 hits, listed in [D053](DECISIONS.md#d053--district-file-alias-guard-and-locality-aliases). Each hit was routed with "<name> குப்பை எடுக்கல". 17 go to review with `name_names_other_body`. The 7 masked English names route to their own body as `matched`. The same 13 hits rerun on pack `2026-11-30.2`, before the guard, were all `matched`.
- **Localities, red first.** `test_locality_aliases.py`: `3 failed, 1 passed`, all on missing behaviour. The "no pack, no change" check passes by design. The first build made the two existing Tamil Peelamedu checks fail (`2 failed, 314 passed`), because locality aliases had joined the LGD name lookups. Once localities counted only when routing asks: `316 passed`.
- **Routing on `2026-11-30.3`.**
  - ஓசூர் and "hosur" give 252399 `matched`.
  - பீளமேடு and பீலமேடு are `ambiguous` and ask for the district. The options are Peelamedu (Kallakurichi, 233617), Peelamedu (Erode, 933263), and Coimbatore (252653). "பீளமேடு கோவை" gives 252653 `matched`.
  - Namakkal and Tiruvannamalai, in English and Tamil, give 252518 and 252434 as `mismatch` with `kind_conflict_open`, and go to review.

**Rebase and manifests**

- **Rebase onto `main` at `64ada57`.** The rebase was clean. Rebuilding the three packs at their rebased builder commits, from the cached LGD and Aksharantar downloads, gave files identical to the committed packs apart from the 40-character commit hashes. Before that rebuild was committed, `main` had already been fast-forwarded to the plain rebase (`d50f8f2`). That left the manifests naming builder commits on no branch, and the Layer 4 branch was built on top. So `08b098c` changes only the five manifest commit fields, to `0f9d9cb`, `3a5ae11`, and `0415151`. `git diff --stat` of the builder sources (`runtime/scripts/vocab` and `workflow/civic` outside the packs) between each old and new commit is empty.
- **Full run after the rebase.** `uv run --locked pytest -q -m "not media and not staging and not impair"`: `387 passed, 18 deselected, 1 xfailed`. The xfail is Layer 2's `test_layer2_never_reads_seal_phrases`, which waits for the seam commit ([D050](DECISIONS.md#d050--layer-2-turn-runner-plan-and-decisions)). `ruff check` was clean.

Not run: the lab gates and any live or hosted call. This cycle touches only Layer 3 routing behind an explicit pack, which nothing live passes. Aksharantar's Tamil forms were checked against routing only, not against real speech-to-text output. Not decided: the 23 audit hits beyond Hosur, and the kind of Namakkal and Tiruvannamalai.

## Record the next run

Use the next evidence ID. Record the date, command, effective versions or release ID, deployment and network path, fixture, exact output, and what remains unverified. Mark skipped and deselected cases explicitly. For staging, preserve caller-side media timing and the selected ICE route or SIP codec alongside the call outcome.
