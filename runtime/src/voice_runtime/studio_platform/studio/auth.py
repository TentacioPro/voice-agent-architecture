"""Fail-closed auth with four roles (D029).

People: `STUDIO_OPERATOR_TOKENS="<subject>:<role>[+<role>...]:<sha256>,..."`, roles from Creator, Publisher,
Reviewer and Operations. Only hashes live in the environment; `scripts/studio/new_token.py <subject> <roles>`
prints a fresh token once with its entry. Entries in any other shape, including the old viewer/operator/admin
ladder, grant nothing. With no valid entries every person route answers 503 `auth_not_configured`.
Organisation SSO with OIDC and MFA replaces the tokens before launch.

Worker -> API: `STUDIO_SERVICE_TOKEN` (32+ chars). Missing or short -> internal routes answer 503.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException

ROLES = ("creator", "publisher", "reviewer", "operations")
_SUBJECT = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


@dataclass(frozen=True)
class Principal:
    subject: str
    roles: tuple[str, ...]
    token_id: str  # first 8 hex chars of the hash: enough for the audit log, useless to an attacker

    @property
    def role(self) -> str:
        return "+".join(self.roles)


def _err(status: int, code: str, msg: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": msg})


def parse_entry(part: str) -> tuple[str, str, tuple[str, ...]] | None:
    """`subject:role+role:sha256` -> (hash, subject, roles); None for anything else."""
    bits = part.strip().split(":")
    if len(bits) != 3:
        return None
    subject, roles, h = bits[0].strip().lower(), tuple(r.strip() for r in bits[1].split("+")), bits[2].strip().lower()
    if not _SUBJECT.match(subject) or not roles or any(r not in ROLES for r in roles) or not re.fullmatch(r"[0-9a-f]{64}", h):
        return None
    return h, subject, tuple(sorted(set(roles)))


def load_tokens() -> dict[str, tuple[str, tuple[str, ...]]]:
    out: dict[str, tuple[str, tuple[str, ...]]] = {}
    for part in filter(None, (p.strip() for p in os.environ.get("STUDIO_OPERATOR_TOKENS", "").split(","))):
        entry = parse_entry(part)
        if entry:
            out[entry[0]] = (entry[1], entry[2])
    return out


def people_with(role: str) -> set[str]:
    return {subject for subject, roles in load_tokens().values() if role in roles}


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def principal(authorization: str | None = Header(default=None)) -> Principal:
    tokens = load_tokens()
    if not tokens:
        raise _err(503, "auth_not_configured", "No operator tokens configured (STUDIO_OPERATOR_TOKENS). Operator routes stay closed.")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _err(401, "unauthenticated", "Bearer token required")
    h = hash_token(authorization[7:].strip())
    for known, (subject, roles) in tokens.items():
        if hmac.compare_digest(known, h):
            return Principal(subject=subject, roles=roles, token_id=h[:8])
    raise _err(401, "unauthenticated", "Unknown token")


def require(*allowed: str):
    """Any one of `allowed` roles; with none named, any signed-in person."""

    def dep(p: Principal = Depends(principal)) -> Principal:
        if allowed and not set(allowed) & set(p.roles):
            raise _err(403, "forbidden", f"Needs role {' or '.join(allowed)}; you are {p.role}")
        return p

    return dep


def service(authorization: str | None = Header(default=None)) -> None:
    expected = os.environ.get("STUDIO_SERVICE_TOKEN", "")
    if len(expected) < 32:
        raise _err(503, "service_auth_not_configured", "STUDIO_SERVICE_TOKEN missing or shorter than 32 chars")
    got = (authorization or "")[7:].strip() if (authorization or "").lower().startswith("bearer ") else ""
    if not hmac.compare_digest(got.encode(), expected.encode()):
        raise _err(401, "unauthenticated", "Bad service token")
