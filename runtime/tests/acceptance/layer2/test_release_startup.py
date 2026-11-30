"""What a release refuses at startup (D050): a missing or altered emergency clip, the helpline agent in the
civic release, an unknown text-to-speech provider, and a turn detector that does not support the call's language.
The TTS provider and turn detector are definition choices, so a swap is a data change.

Bugs caught: a release starts without the guidance it needs and goes silent on a hazard; a clip is swapped on
disk without the release noticing; the helpline's LLM-only agent is reachable outside the runner; changing the
voice needs a code change; LiveKit's turn detector, which lists no Tamil, is enabled for a Tamil call.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from voice_runtime.voice.definition import AgentDefinition, ClipRef, ReleaseRefused, RuntimeRelease, pin_call
from voice_runtime.voice.providers import build_tts, check_definition, turn_detection_for
from voice_runtime.voice.turn.emergency import EmergencyAudio, required_clips
from voice_runtime.workflow.civic.session import default_locale, prompts

from .conftest import write_clips

pytestmark = pytest.mark.layer2

LANGS = ("ta", "en")


def _release(directory: Path, needed: set[tuple[str, str]]) -> RuntimeRelease:
    write_clips(directory, sorted({g for g, _ in needed}), LANGS)
    refs = []
    for gid, lang in sorted(needed):
        rel = f"{lang}/{gid.replace('/', '__')}.pcm"
        refs.append(ClipRef(gid, lang, rel, "1.0.0", hashlib.sha256((directory / rel).read_bytes()).hexdigest()))
    return RuntimeRelease("rel-clips", emergency_clips=tuple(refs))


def test_every_emergency_rule_needs_a_clip_per_language():
    locale = default_locale()
    needed = required_clips(locale, LANGS)
    rules = locale["emergency_rules"]
    assert len(needed) == len(rules) * len(LANGS)
    for rule in rules:
        gid = rule.get("guidance_id") or f"guidance/{rule['code']}"
        assert {(gid, lang) for lang in LANGS} <= needed, gid


def test_a_release_refuses_to_load_when_a_clip_is_missing(tmp_path):
    needed = required_clips(default_locale(), LANGS)
    assert needed
    release = _release(tmp_path, needed)
    missing = release.emergency_clips[0]
    (tmp_path / missing.file).unlink()
    with pytest.raises(ReleaseRefused, match=missing.guidance_id):
        EmergencyAudio.for_release(release, tmp_path, needed)
    unpinned = RuntimeRelease("rel-short", emergency_clips=release.emergency_clips[1:])
    (tmp_path / missing.file).write_bytes(b"restored")
    with pytest.raises(ReleaseRefused, match=missing.guidance_id):
        EmergencyAudio.for_release(unpinned, tmp_path, needed)


def test_a_clip_that_does_not_match_its_pinned_sha256_is_refused(tmp_path):
    needed = required_clips(default_locale(), LANGS)
    release = _release(tmp_path, needed)
    assert release.emergency_clips, "the locale needs no clips"
    altered = release.emergency_clips[-1]
    (tmp_path / altered.file).write_bytes(b"swapped on disk")
    with pytest.raises(ReleaseRefused, match="sha256"):
        EmergencyAudio.for_release(release, tmp_path, needed)


def test_a_complete_release_loads_its_pinned_reviewed_template_clips(tmp_path):
    needed = required_clips(default_locale(), LANGS)
    release = _release(tmp_path, needed)
    assert needed and len(release.emergency_clips) == len(needed)
    bank = EmergencyAudio.for_release(release, tmp_path, needed)
    templates = prompts()["templates"]
    for ref in release.emergency_clips:
        assert bank.clip(ref.guidance_id, ref.language) == (tmp_path / ref.file).read_bytes()
        assert ref.version and len(ref.sha256) == 64
        assert ref.template_id in templates[ref.language], "a clip's wording must be an approved template"
        assert ref.review == "needs_tamil_review"


def test_the_civic_release_refuses_the_helpline_agent():
    release = RuntimeRelease("rel-civic")
    with pytest.raises(ReleaseRefused, match="rag_llm"):
        pin_call("c", release, lambda: AgentDefinition("helpline", "v1", architecture="rag_llm"))


def test_the_tts_provider_is_a_definition_choice(monkeypatch):
    from livekit.plugins import cartesia, sarvam

    monkeypatch.setenv("SARVAM_API_KEY", "lab-placeholder")
    monkeypatch.setenv("CARTESIA_API_KEY", "lab-placeholder")
    a = AgentDefinition("civic-ta", "v1", tts={"provider": "sarvam", "speaker": "kavitha"})
    b = AgentDefinition("civic-ta", "v2", tts={"provider": "cartesia"})
    assert isinstance(build_tts(a), sarvam.TTS)
    assert isinstance(build_tts(b), cartesia.TTS)
    with pytest.raises(ReleaseRefused, match="no-such-tts"):
        check_definition(AgentDefinition("civic-ta", "v3", tts={"provider": "no-such-tts"}))


def test_the_turn_detector_is_a_definition_choice_and_never_runs_on_an_unlisted_language():
    assert turn_detection_for(AgentDefinition("civic-ta", "v1", turn_detection="vad")) == "vad"
    assert turn_detection_for(AgentDefinition("civic-ta", "v1", turn_detection="stt")) == "stt"
    check_definition(AgentDefinition("civic-en", "v1", language="en", turn_detection="multilingual"))
    with pytest.raises(ReleaseRefused, match="ta"):
        check_definition(AgentDefinition("civic-ta", "v1", language="ta", turn_detection="multilingual"))
