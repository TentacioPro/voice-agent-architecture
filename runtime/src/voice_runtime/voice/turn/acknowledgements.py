"""Acknowledgement templates (D050). Phase B stub: no texts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DATA = Path(__file__).resolve().parent / "data" / "acknowledgements.yaml"


@dataclass(frozen=True)
class Acknowledgements:
    version: str
    texts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)

    @classmethod
    def from_data(cls, path: Path = DATA) -> Acknowledgements:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(str(raw.get("version", "")), {k: tuple(v) for k, v in (raw.get("texts") or {}).items()})
