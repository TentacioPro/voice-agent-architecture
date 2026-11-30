"""What a Studio caller token may do in a LiveKit room.

Callers publish microphone audio and data, nothing else: no camera, no screen share. Data carries the
on-screen buttons' RPC. The worker registers only the methods listed here and binds each call to the
current draft revision (Layer 2).
"""

from __future__ import annotations

ALLOWED_RPC_METHODS: frozenset[str] = frozenset({"nk.control"})
CALLER_SOURCES = ["microphone"]


def caller_grants(room: str):
    from livekit import api

    return api.VideoGrants(room_join=True, room=room, can_publish=True, can_subscribe=True,
                           can_publish_data=True, can_publish_sources=list(CALLER_SOURCES))
