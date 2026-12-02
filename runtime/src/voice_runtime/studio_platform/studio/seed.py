"""Revision 1 of the two built-in agents. The studio stores later revisions in the database."""

from __future__ import annotations

TURN_DEFAULTS = {
    # LiveKit voice/turn.py defaults, chosen explicitly so the studio shows and versions them
    "detection": "stt",  # Sarvam's streaming endpointing; "multilingual" = LiveKit turn detector
    "endpointing": {"mode": "fixed", "min_delay": 0.5, "max_delay": 3.0},
    "interruption": {
        "mode": "vad",
        "min_duration": 0.5,
        "min_words": 1,
        "resume_false_interruption": True,
        "false_interruption_timeout": 2.0,
        "backchannel_boundary": [1.0, 1.0],
    },
    "aec_warmup_duration": 1.0,
}

SEED_AGENTS = [
    {
        "id": "civic-grievance",
        "name": "NammaKural civic grievance",
        "description": "Tanglish-first civic complaint intake for Tamil Nadu. Deterministic flow; double-confirm seal in code.",
        "config": {
            "architecture": "civic_flow",
            # Scripted replies (D043): exact, fast speech; the LLM still reads free speech into slots.
            "level": "scripted",
            "language": "ta-IN",
            "stt": {"provider": "sarvam", "model": "saaras:v3", "mode": "transcribe", "keyterms": [], "high_vad_sensitivity": True},
            "tts": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "kavitha", "pace": 1.0},
            "turn": {**TURN_DEFAULTS, "preemptive_generation": False},
            "prompts": {
                "consent": "வணக்கம்! இது NammaKural, ஒரு AI உதவியாளர். உங்கள் புகாரை பதிவு செய்ய உங்கள் விவரங்களை குறித்துக்கொள்ளலாமா?",
                "after_consent": "கேக்குது, சொல்லுங்க — என்ன பிரச்சனை?",
                "consent_reask": "ஆமா அல்லது வேண்டாம் என்று சொல்லுங்க, இல்ல திரையில் சம்மதம் பொத்தானை அழுத்துங்க.",
                "consent_refused": "சரிங்க, எதுவும் பதிவு செய்யவில்லை. நன்றி.",
                "consent_unclear_end": "ஒப்புதல் கிடைக்கவில்லை, அதனால் எதுவும் பதிவு செய்யவில்லை. நன்றி.",
                "nudge": "கேக்குதா? ஆமா அல்லது வேண்டாம், இல்ல உங்க பிரச்சனையை சொல்லுங்க.",
                "goodbye_silent": "சத்தம் கேட்கவில்லை. மீண்டும் அழையுங்கள். நன்றி.",
            },
            # LLM reads free speech into checked slot hints; code still decides (runtime/agents/civic_understand.py)
            "understanding": {"llm": True, "model": "sarvam-105b", "timeout_s": 3.0},
            "eval_suites": ["civic_golden", "civic_consent", "civic_e2e", "civic_repair", "civic_understanding"],
            "publish_gate": {"min_pass_rate": 0.9},
            "delivery": {"mode": "sandbox"},
        },
    },
    {
        "id": "helpline-guide",
        "name": "Helpline guide",
        "description": "Tells callers which public helpline fits their problem. LLM replies, retrieval in code, number guard before speech.",
        "config": {
            "architecture": "rag_llm",
            "language": "ta-IN",
            "stt": {"provider": "sarvam", "model": "saaras:v3", "mode": "transcribe", "keyterms": []},
            "tts": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "kavitha", "pace": 1.05},
            "llm": {"provider": "sarvam", "model": "sarvam-105b", "temperature": 0.2, "max_tokens": 160},
            "turn": {**TURN_DEFAULTS, "preemptive_generation": True},
            "greeting": "வணக்கம்! எந்த பிரச்சனைக்கு எந்த helpline-னு சொல்றேன். என்ன பிரச்சனை?",
            "fallback": "சரியான எண் என்னிடம் இல்லை. முதல்வர் உதவி எண் 1100-க்கு அழையுங்கள்.",
            "nudge": "கேக்குதா? உங்க பிரச்சனையை சொல்லுங்க.",
            "top_k": 2,
            "eval_suites": ["helpline"],
            "publish_gate": {"min_pass_rate": 1.0},
        },
    },
]
