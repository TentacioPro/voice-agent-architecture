"""The caller's address for rate limits, trusting `X-Forwarded-For` only from configured proxies.

`STUDIO_TRUSTED_PROXIES` lists proxy addresses or CIDR ranges, comma separated. When the direct peer is one of
them, the client is the right-most forwarded hop that is not itself a trusted proxy; otherwise the peer is the
client and any forwarded header is ignored, so a caller cannot pick their own bucket. Run uvicorn with
`--forwarded-allow-ips ""` so it does not rewrite the peer before this check.
"""

from __future__ import annotations

import ipaddress
import os

from fastapi import Request


def _trusted() -> tuple[list[ipaddress.IPv4Network | ipaddress.IPv6Network], set[str]]:
    nets, names = [], set()
    for item in filter(None, (x.strip() for x in os.environ.get("STUDIO_TRUSTED_PROXIES", "").split(","))):
        try:
            nets.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            names.add(item)
    return nets, names


def _is_trusted(host: str, nets: list, names: set[str]) -> bool:
    if host in names:
        return True
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(addr in n for n in nets)


def client_key(request: Request) -> str:
    peer = request.client.host if request.client else "?"
    nets, names = _trusted()
    if not _is_trusted(peer, nets, names):
        return peer
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(hops):
        if not _is_trusted(hop, nets, names):
            return hop
    return peer
