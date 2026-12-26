#!/bin/sh
# SPDX-License-Identifier: MIT
# Run once as root on macOS: ssh root@astra-macos sh -s < malum/altra-setup/bnxt-dhcp.sh
# macOS doesn't count bnxt0 and bnxt1 (malum-kext/eth_bnxt_altra.cpp) as network services, so this installs a job for
# each that asks for its address by DHCP, and again whenever macOS has taken the address away, as it does with feth0.
set -eu
for port in bnxt0 bnxt1; do
  plist=/Library/LaunchDaemons/local.malum.$port-dhcp.plist
  launchctl bootout system "$plist" 2>/dev/null || true
  rm -f "$plist"
  plutil -create xml1 "$plist"
  plutil -insert Label -string "local.malum.$port-dhcp" "$plist"
  plutil -insert ProgramArguments -json '["/bin/sh", "-c", "while :; do if ifconfig '$port' && ! ipconfig getifaddr '$port'; then ifconfig '$port' up; ipconfig set '$port' DHCP; fi; sleep 15; done >/dev/null 2>&1"]' "$plist"
  plutil -insert KeepAlive -bool true "$plist"
  chown 0:0 "$plist"
  chmod 644 "$plist"
  launchctl bootstrap system "$plist"
done
