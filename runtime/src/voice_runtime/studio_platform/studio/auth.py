"""Fail-closed auth.

Operators: `STUDIO_OPERATOR_TOKENS="admin:<sha256>,operator:<sha256>,viewer:<sha256>"`. Only hashes live in
the environment; `python scripts/studio/new_token.py <role>` prints a fresh token and its line. With no
tokens configured every operator route answers 503 `auth_not_configured`: nothing is open by default.

Worker -> API: `STUDIO_SERVICE_TOKEN` (32+ chars). Missing or short -> internal routes answer 503.
"""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from typing import Dict, Optional

from fastapi import Depends, Header, HTTPException

ROLES = {"viewer": 1, "operator": 2, "admin": 3}


@dataclass
class Principal:
    role: str
    token_id: str  # first 8 hex chars of the hash: enough for the audit log, useless to an attacker


def _err(status: int, code: str, msg: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": msg})


def load_tokens() -> Dict[str, str]:
    raw = os.environ.get("STUDIO_OPERATOR_TOKENS", "").strip()
    out: Dict[str, str] = {}
    for part in filter(None, (p.strip() for p in raw.split(","))):
        role, _, h = part.partition(":")
        if role in ROLES and len(h) == 64:
            out[h.lower()] = role
    return out


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def principal(authorization: Optional[str] = Header(default=None)) -> Principal:
    tokens = load_tokens()
    if not tokens:
        raise _err(503, "auth_not_configured", "No operator tokens configured (STUDIO_OPERATOR_TOKENS). Operator routes stay closed.")
    if not authorization or not authorization.lower().startswith("bearer "):
        raise _err(401, "unauthenticated", "Bearer token required")
    h = hash_token(authorization[7:].strip())
    for known, role in tokens.items():
        if hmac.compare_digest(known, h):
            return Principal(role=role, token_id=h[:8])
    raise _err(401, "unauthenticated", "Unknown token")


def require(role: str):
    def dep(p: Principal = Depends(principal)) -> Principal:
        if ROLES[p.role] < ROLES[role]:
            raise _err(403, "forbidden", f"Needs role {role}; you are {p.role}")
        return p

    return dep


def service(authorization: Optional[str] = Header(default=None)) -> None:
    expected = os.environ.get("STUDIO_SERVICE_TOKEN", "")
    if len(expected) < 32:
        raise _err(503, "service_auth_not_configured", "STUDIO_SERVICE_TOKEN missing or shorter than 32 chars")
    got = (authorization or "")[7:].strip() if (authorization or "").lower().startswith("bearer ") else ""
    if not hmac.compare_digest(got.encode(), expected.encode()):
        raise _err(401, "unauthenticated", "Bad service token")
