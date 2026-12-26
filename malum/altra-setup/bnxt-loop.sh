#!/bin/sh
# SPDX-License-Identifier: MIT
# Run as root on macOS with a cable between the two SFP28 ports: bnxt-loop.sh up [MTU] | down
# macOS keeps traffic to its own addresses off the wire, so each port gets a made-up address for the other side
# (10.60.0.2 and 10.60.1.2) that pf translates on the way. Then, for example:
#   iperf3 -s -B 10.60.1.1 &  iperf3 -c 10.60.1.2 -B 10.60.0.1
set -eu
anchor=com.apple/malum-bnxt-loop # macOS's own /etc/pf.conf evaluates com.apple/*
token=/var/run/malum-bnxt-loop.token
down() {
  pfctl -q -a "$anchor" -F all 2>/dev/null || true
  [ ! -s "$token" ] || pfctl -q -X "$(cat "$token")" 2>/dev/null || true
  rm -f "$token"
  for pair in 10.60.1.2:bnxt0 10.60.0.2:bnxt1; do
    arp -d "${pair%:*}" >/dev/null 2>&1 || true
    route -q delete -host "${pair%:*}" >/dev/null 2>&1 || true
  done
  ifconfig bnxt0 inet 10.60.0.1 delete 2>/dev/null || true
  ifconfig bnxt1 inet 10.60.1.1 delete 2>/dev/null || true
}
case "${1:-}" in
down) down ;;
up)
  down
  mtu="${2:-9000}"
  mac0="$(ifconfig bnxt0 | awk '$1 == "ether" { print $2 }')"
  mac1="$(ifconfig bnxt1 | awk '$1 == "ether" { print $2 }')"
  ifconfig bnxt0 mtu "$mtu" up
  ifconfig bnxt1 mtu "$mtu" up
  ifconfig bnxt0 inet 10.60.0.1 netmask 255.255.255.0
  ifconfig bnxt1 inet 10.60.1.1 netmask 255.255.255.0
  route -q add -host 10.60.1.2 -interface bnxt0
  route -q add -host 10.60.0.2 -interface bnxt1
  arp -s 10.60.1.2 "$mac1" ifscope bnxt0
  arp -s 10.60.0.2 "$mac0" ifscope bnxt1
  pfctl -q -a "$anchor" -f - <<'PF'
nat on bnxt0 inet from 10.60.0.1 to 10.60.1.2 -> 10.60.0.2
rdr on bnxt1 inet from 10.60.0.2 to 10.60.1.2 -> 10.60.1.1
PF
  pfctl -E 2>&1 | awk '/Token/ { print $NF }' > "$token"
  ping -c 3 -S 10.60.0.1 10.60.1.2
  ;;
*) echo "usage: $0 up [MTU] | down" >&2; exit 2 ;;
esac
