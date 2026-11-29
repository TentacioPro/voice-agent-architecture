#!/bin/sh
# Media-path faults for the LiveKit lab container. Signaling (7880) is never touched.
#   fault drop <port>[,<port>...]  Drop the caller's media ports both ways, plus new ICE flows and ICE/TCP.
#   fault clear                    Remove every rule this script added.
set -eu
CHAIN_IN=VOICE_FAULT_IN
CHAIN_OUT=VOICE_FAULT_OUT
RANGE="${VOICE_MEDIA_PORT_RANGE:-50000:50039}"
TCP_PORT="${VOICE_MEDIA_TCP_PORT:-17881}"

ensure_chains() {
  for chain in "$CHAIN_IN:INPUT" "$CHAIN_OUT:OUTPUT"; do
    name="${chain%%:*}"; parent="${chain##*:}"
    iptables -N "$name" 2>/dev/null || true
    iptables -C "$parent" -j "$name" 2>/dev/null || iptables -I "$parent" 1 -j "$name"
  done
}

case "${1:-}" in
  drop)
    ports="${2:?ports required}"
    case "$ports" in *[!0-9,]*) echo "ports must be digits and commas" >&2; exit 2;; esac
    ensure_chains
    iptables -F "$CHAIN_IN"; iptables -F "$CHAIN_OUT"
    iptables -A "$CHAIN_IN" -p udp -m multiport --dports "$ports" -j DROP
    iptables -A "$CHAIN_OUT" -p udp -m multiport --sports "$ports" -j DROP
    # An ICE restart opens new flows from either side. Hold them back until the fault clears.
    # Without the egress rule, a server-initiated restart on a fresh port slips through.
    iptables -A "$CHAIN_IN" -p udp --dport "$RANGE" -m conntrack --ctstate NEW -j DROP
    iptables -A "$CHAIN_OUT" -p udp --sport "$RANGE" -m conntrack --ctstate NEW -j DROP
    iptables -A "$CHAIN_IN" -p tcp --dport "$TCP_PORT" -j DROP
    iptables -A "$CHAIN_OUT" -p tcp --sport "$TCP_PORT" -j DROP
    ;;
  clear)
    ensure_chains
    iptables -F "$CHAIN_IN"; iptables -F "$CHAIN_OUT"
    ;;
  ports)
    # UDP ports LiveKit has bound in the media range, one per line.
    lo="${RANGE%%:*}"; hi="${RANGE##*:}"
    ss -Hnlu | awk -v lo="$lo" -v hi="$hi" '{ n = split($4, a, ":"); p = a[n] + 0; if (p >= lo && p <= hi) print p }' | sort -nu
    ;;
  show)
    # Rules with packet counters, to confirm what a fault actually dropped.
    iptables -L "$CHAIN_IN" -v -n -x 2>/dev/null || true
    iptables -L "$CHAIN_OUT" -v -n -x 2>/dev/null || true
    ;;
  *)
    echo "usage: fault drop <ports> | clear | ports | show" >&2; exit 2;;
esac
