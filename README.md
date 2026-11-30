# NammaKural Voice · நம்ம குரல்

**Report a civic problem in Tamil, Tanglish or English by voice, and get a complete grievance draft routed to the right office.**

You say, in your own words, *"அண்ணா நகர் டவர் பார்க் பின்னாடி தெருவிளக்கு ரெண்டு நாளா எரியல"* (the streetlight behind Anna Nagar Tower Park has been out for two days). The agent works out:
- the issue: a streetlight;
- the district: Chennai;
- the local body: Greater Chennai Corporation, by its official LGD code;
- the department: Electrical.

It asks only for what's missing and reads the draft back. The draft is sealed after two confirmations, one spoken and one on screen. A person reviews every draft. The agent never files on anyone's behalf.

**Demo video (2:49):** [youtu.be/4clPzcirlBQ](https://youtu.be/4clPzcirlBQ) · **Deck:** [pitch/round2/NammaKural-Voice-Round2.pdf](pitch/round2/NammaKural-Voice-Round2.pdf) · **Team:** Abishek M · [LinkedIn](https://www.linkedin.com/in/abishek-maharajan/) · [Instagram](https://www.instagram.com/_abishek.m_/) · [GitHub](https://github.com/TentacioPro)

---

## Run it: one command, no keys

```
docker compose up --build
```

| Open | What you get |
|---|---|
| http://localhost:8000/call?agent=civic-grievance | **The caller app**: a voice call in Tamil with a live draft card. The EN / தமிழ் switch is at the top right. |
| http://localhost:8000 | **Studio**, the operator console: agents, versions, calls with their conversation, and the event log. Sign in as **admin / nammakural**. |

- **The app starts and opens without any key or `.env` file.** LiveKit runs inside the stack, and Studio's internal tokens are generated on first start.
- **Voice calls need one key, `SARVAM_API_KEY`.** It covers Tamil speech-to-text, the LLM and Tamil text-to-speech. Without it, the caller page shows "SARVAM_API_KEY is not set". To turn voice on, copy [`.env.example`](.env.example) to `.env`, add the key, and run the command again.
- **Use a browser on the same machine.** Browsers only allow the microphone on `localhost` or HTTPS. If ports 8000 or 7880 are taken, set `DEMO_HTTP_PORT` and `DEMO_LIVEKIT_PORT` in `.env`.
- **Checks need no keys:** `cd runtime`, then `uv sync --locked --python 3.11`, then `uv run pytest`. 391 pass.

---

## How it's built: four layers, each owning its own checks

| Layer | Owns | Code |
|---|---|---|
| 1 · Media | Browser WebRTC through LiveKit, capture settings, a reconnect watchdog, network-impairment tests | `runtime/src/voice_runtime/media`, `runtime/web` |
| 2 · Call runtime | One worker per call: speech-to-text, a turn runner (understanding, filing and grounding guards, sentence-level TTS), offline emergency audio, and a release pinned per call | `runtime/src/voice_runtime/voice` |
| 3 · Workflow | The grievance session: consent, fields, corrections, double confirmation, and routing by LGD code with Tamil-script aliases | `runtime/src/voice_runtime/workflow` |
| 4 · Studio | Versioned agents, publish gate, rollback, call log, event log, QA review | `runtime/src/voice_runtime/studio_platform`, `runtime/studio` |

An LLM reads free speech, but **code decides** the workflow, the fields, the route, and when a draft is complete. Emergency guidance plays from recorded clips, with no network, LLM or TTS needed. Aadhaar numbers and phone numbers are scrubbed before anything is stored, and raw audio isn't recorded.

---

## Status on 30 Nov 2026

| Works | Not yet |
|---|---|
| A Tamil voice call end to end in Docker with Sarvam. The first audio arrives about 0.3–0.5 s after the caller stops on LLM turns. | The agent replies in Tamil only; English replies are on the roadmap |
| Routing to **13,221 Tamil Nadu local bodies**: 23 corporations, 147 municipalities, 480 town panchayats and 12,571 village panchayats, from 33,079 LGD places | Speech-to-text sometimes splits one answer into two turns |
| A live draft card, follow-up questions, and double confirmation | No public deployment yet; it runs locally |
| Studio: agents, versions, calls with their conversation and providers, and the event log | Role separation, eval suites and the reviewer queue are built on a branch, not merged. The demo publishes the seed agent with the gate marked as bypassed. |
| **391 automated checks**. Each new check was shown failing before its fix. | No calls from real callers yet: tested with a synthetic Tamil caller and our own calls |

### Our own Tamil turn detector

LiveKit's turn detector doesn't support Tamil, so we trained our own on Smart Turn, a Whisper-encoder classifier exported to INT8 ONNX. Then we audited it.

| Version | What we measured | What we decided |
|---|---|---|
| v1 | tamil-eot telephony audio: dev AUC 0.93, but it cut about 13% of mid-turn pauses | Shadow scoring only |
| v2 | 0.98 AUC on 180 IndicVoices clips, and 106 ms p95 on 2 CPU threads. The audit found leaking speakers, a fade that gives the label away, and non-commercial noise. FLEURS gives 0.73 AUC, and 64% of three-pause turns get cut. | It makes no decisions. Today the agent uses speech-to-text endpointing. |
| v2.1 | Speaker-disjoint splits, no fade, right-aligned input, commercial-safe noise | It may decide only after ≤10% false interruptions and ≤10% missed turns on our own Tamil and Tanglish test set, and then only to extend a wait |

- **Weights, ONNX exports and audit reports:** [huggingface.co/abizhek/tamil-turn-detector-ckpt](https://huggingface.co/abizhek/tamil-turn-detector-ckpt)
- **Training notebooks on Kaggle:** [v1, fine-tune-turn-detector](https://www.kaggle.com/code/geek02/fine-tune-turn-detector/notebook) · [v2, tamil-turn-detector-v2](https://www.kaggle.com/code/geek02/tamil-turn-detector-v2/)

---

## From research to a running build (25–30 Nov 2026)

The notebook's first decision is dated 25 Nov. The build below landed by the evening of 30 Nov, in this order:

1. **Research:**
   - inspected six Tamil Nadu grievance portals live: GCC, CM Helpline, CMWSSB, TWAD, TANGEDCO and TNPDS;
   - set latency budgets: 500 ms to first audio, 900 ms to the answer;
   - studied the turn-detection gap for Tamil;
   - picked Sarvam and LiveKit, and designed the four layers.
2. **Media and runtime:**
   - the Layer 1 media lab, with bandwidth, jitter and burst-loss profiles and a reconnect watchdog;
   - Layer 2's turn runner, with deadlines, fallbacks, the filing guard and offline emergency audio.
3. **Workflow and data:**
   - Layer 3's grievance session, with consent, corrections and double confirmation;
   - a vocabulary pipeline that builds and audits LGD packs for all of Tamil Nadu, with Tamil-script aliases from Aksharantar.
4. **Studio and the turn detector:**
   - Studio ported, with versions, publish gate, rollback and call log, and Phase B built on a branch;
   - turn detector v1 and v2 trained on Kaggle, then audited.
5. **Integration on 30 Nov:** the first calls in Docker found 11 defects, each fixed with a failing check first:
   - the worker couldn't start in Linux containers;
   - garbled TTS;
   - three conversation loops;
   - empty Studio views;
   - an unpublished agent;
   - draft-card rows with no labels;
   - and more.

   Then the one-command keyless start, this README and the deck.

**By the numbers:**
- **53 recorded decisions** and **28 evidence entries** in the project notebook ([NOTEBOOK.md](NOTEBOOK.md)).
- **About 11,700 lines** of Python and **2,500 lines** of web UI.
- **About 6,100 lines** of tests across **391 checks**.
- Every layer was developed on its own branch: `layer1-*`, `layer3-*`, `claude/layer4-*`, and more.

---

## Roadmap to the finale (13 Dec)

| By | Step | Done when |
|---|---|---|
| 3 Dec | Merge Layer 2's seam work and Layer 4 Phase B (roles, eval suites, reviewer queue, Postgres). Point Studio's trace views at the new events. | The publish gate passes on real eval runs |
| 6 Dec | Seven end-to-end scenarios: water, garbage in Tanglish, streetlight, a mid-call correction, fire emergency, declined consent, reconnect. Run them with fake providers first, then Sarvam. Fix the split-turn endpointing. | All seven pass, with latency per stage |
| 9 Dec | Staging in Mumbai: a GCP VM and LiveKit Cloud India, with a public HTTPS link. Tested on real phones. English replies. | Staging gates pass |
| 11 Dec | Turn detector v2.1 in shadow mode on staging calls. Tamil review of prompts and emergency clips. Calls from consenting test speakers. | Reviewer sign-off; detector numbers from our own test set |
| 13 Dec | Finale: a hosted demo with measured numbers | |

---

## More

- [NOTEBOOK.md](NOTEBOOK.md): the project notebook, with decisions, test evidence, the design for each layer, and current state
- [runtime/README.md](runtime/README.md): lab commands, gates and the hosted worker
- [runtime/NOTICE](runtime/NOTICE): third-party notices. LGD data is from the Government of India's Local Government Directory, and the Tamil aliases come from AI4Bharat's Aksharantar.
