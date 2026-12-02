"""Generic workflow-session contract (D044): what any Layer 3 workflow offers Layer 2.

The engine half (consent, revisions, confirmation ledger, emergency, redaction, storage, scripted
speech) is domain-neutral. A `DomainPlugin` supplies the domain half: how an utterance is read, the
schema of fields to collect, and where the result is routed. The civic grievance workflow is the first
plug-in; the full engine/definition split lands with Layer 2.
"""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class DomainPlugin(Protocol):
    name: str
    version: str

    def read(self, text: str) -> Any:
        """Intent, place, spoken location, and other domain readings from one utterance."""

    def route_for(self, intent: str | None, place: Any, road_class: str = "local") -> Any:
        """Where a draft with this intent and place goes, with its data sources."""

    def asks(self, intent: str) -> list[dict[str, Any]]:
        """The intent's field schema: slot, required_for, identifier."""


@runtime_checkable
class SessionProtocol(Protocol):
    """A call's revisioned workflow state. Every write names the revision it was made against."""

    call_id: str

    async def apply(self, ev: Any, *, expected_revision: int, emergency: Any = None) -> Any: ...

    def confirm(self, revision: int, source: str) -> Any: ...

    def answer_consent(self, text: str, turn_id: str = "") -> Any: ...

    def is_confirmation(self, text: str) -> bool: ...

    def withdraw_consent(self) -> Any: ...

    def continue_after_emergency(self) -> Any: ...

    def fallback_prompt(self, goal: Any, language: str | None = None) -> str: ...

    def snapshot(self) -> Any: ...
