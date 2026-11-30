#!/bin/sh
# Media-path faults for the LiveKit lab container. Signaling (7880) is never touched.
#   fault drop <port>[,<port>...]  Drop the caller's media ports both ways, plus new ICE flows and ICE/TCP.
#   fault shape <ports> <profile>  Shape the caller's media both ways: bandwidth, jitter, burst-loss.
#   fault clear                    Remove every rule and qdisc this script added.
set -eu
CHAIN_IN=VOICE_FAULT_IN
CHAIN_OUT=VOICE_FAULT_OUT
RANGE="${VOICE_MEDIA_PORT_RANGE:-50000:50039}"
TCP_PORT="${VOICE_MEDIA_TCP_PORT:-17881}"

# Pinned profiles, applied identically in both directions so runs stay comparable.
netem_args() {
  case "$1" in
    bandwidth)  echo "rate 64kbit limit 50" ;;                    # weak 2G/EDGE-class link
    jitter)     echo "delay 60ms 40ms distribution normal" ;;     # congested mobile link; reorders
    burst-loss) echo "loss gemodel 1.7% 33%" ;;                   # ~4.9% loss, mean burst 3 packets
    *) echo "unknown profile: $1" >&2; return 2 ;;
  esac
}

clear_shaping() {
  tc qdisc del dev eth0 root 2>/dev/null || true
  tc qdisc del dev eth0 ingress 2>/dev/null || true
  ip link del ifb0 2>/dev/null || true
}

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
  shape)
    ports="${2:?ports required}"; profile="${3:?profile required}"
    case "$ports" in *[!0-9,]*) echo "ports must be digits and commas" >&2; exit 2;; esac
    args="$(netem_args "$profile")"
    clear_shaping
    # Server to caller: unmatched traffic takes band 1:2; the caller's source ports take the netem band.
    tc qdisc add dev eth0 root handle 1: prio bands 3 priomap 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1 1
    # shellcheck disable=SC2086
    tc qdisc add dev eth0 parent 1:3 handle 30: netem $args
    # Caller to server: redirect the caller's destination ports through ifb0 and shape them there.
    ip link add ifb0 type ifb
    ip link set ifb0 up
    # shellcheck disable=SC2086
    tc qdisc add dev ifb0 root netem $args
    tc qdisc add dev eth0 handle ffff: ingress
    for port in $(echo "$ports" | tr ',' ' '); do
      tc filter add dev eth0 parent 1: protocol ip prio 1 u32         match ip protocol 17 0xff match ip sport "$port" 0xffff flowid 1:3
      tc filter add dev eth0 parent ffff: protocol ip prio 1 u32         match ip protocol 17 0xff match ip dport "$port" 0xffff action mirred egress redirect dev ifb0
    done
    ;;
  clear)
    ensure_chains
    iptables -F "$CHAIN_IN"; iptables -F "$CHAIN_OUT"
    clear_shaping
    ;;
  ports)
    # UDP ports LiveKit has bound in the media range, one per line.
    lo="${RANGE%%:*}"; hi="${RANGE##*:}"
    ss -Hnlu | awk -v lo="$lo" -v hi="$hi" '{ n = split($4, a, ":"); p = a[n] + 0; if (p >= lo && p <= hi) print p }' | sort -nu
    ;;
  show)
    # Rules and qdiscs with counters, to confirm what a fault actually dropped or shaped.
    iptables -L "$CHAIN_IN" -v -n -x 2>/dev/null || true
    iptables -L "$CHAIN_OUT" -v -n -x 2>/dev/null || true
    tc -s qdisc show dev eth0 2>/dev/null || true
    tc -s qdisc show dev ifb0 2>/dev/null || true
    ;;
  *)
    echo "usage: fault drop <ports> | shape <ports> <profile> | clear | ports | show" >&2; exit 2;;
esac
