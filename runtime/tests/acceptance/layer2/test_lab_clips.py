"""Lab-only placeholder emergency clips (D050): the lab release loads them; a production or staging release
refuses them, so a beep can never stand in for guidance outside the lab. Real clips come later, rendered from the
approved template with a Tamil review.

Bugs caught: a release outside the lab starts on placeholder audio; the lab manifest misses a rule the locale can
trigger; a placeholder is not marked as one.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

import voice_runtime.voice as voice_pkg
from voice_runtime.voice.definition import ReleaseRefused, RuntimeRelease
from voice_runtime.voice.turn.emergency import EmergencyAudio, required_clips
from voice_runtime.workflow.civic.session import default_locale

pytestmark = pytest.mark.layer2

DATA = Path(voice_pkg.__file__).parent / "data"


def _lab() -> RuntimeRelease:
    return RuntimeRelease.from_manifest(DATA / "release.lab.yaml")


def test_the_lab_release_loads_its_placeholder_clips_for_every_rule():
    release = _lab()
    needed = required_clips(default_locale(), release.languages)
    assert release.stage == "lab" and needed
    assert {(c.guidance_id, c.language) for c in release.emergency_clips} >= needed
    assert all(c.status == "lab-only" for c in release.emergency_clips), "a placeholder is not marked lab-only"
    bank = EmergencyAudio.for_release(release, DATA / "emergency_clips_lab", needed)
    assert all(bank.clip(g, lang) for g, lang in needed)


@pytest.mark.parametrize("stage", ["production", "staging"])
def test_a_release_outside_the_lab_refuses_lab_only_clips(stage):
    release = replace(_lab(), id=f"civic-{stage}", stage=stage)
    needed = required_clips(default_locale(), release.languages)
    with pytest.raises(ReleaseRefused, match="lab-only"):
        EmergencyAudio.for_release(release, DATA / "emergency_clips_lab", needed)


def test_a_production_release_accepts_only_reviewed_clips(tmp_path):
    release = _lab()
    needed = required_clips(default_locale(), release.languages)
    reviewed = replace(release, stage="production",
                       emergency_clips=tuple(replace(c, status="reviewed") for c in release.emergency_clips))
    assert EmergencyAudio.for_release(reviewed, DATA / "emergency_clips_lab", needed).clips
