#!/bin/bash
# SPDX-License-Identifier: MIT
# Usage: desktop.sh USER, with the password's hash and its kcpassword form, both base64, on two lines of input
# Runs in macOS as root, from harness/astra-desktop.
set -euo pipefail
user="${1:?usage: $0 USER}"
IFS= read -r hash
IFS= read -r autologin
record=/var/db/dslocal/nodes/Default/users/$user.plist
# macOS can't hash the password itself: that needs the key store, which has no SEP here.
[[ -f "$record" ]] || sysadminctl -addUser "$user" -fullName "$user" -admin 2>&1 | tail -1
[[ -f "$record" ]]
plutil -remove ShadowHashData "$record" >/dev/null 2>&1 || true
plutil -insert ShadowHashData -json '[]' "$record"
plutil -insert ShadowHashData.0 -data "$hash" "$record"
plutil -replace authentication_authority -json '[";ShadowHash;HASHLIST:<SALTED-SHA512-PBKDF2>"]' "$record"
killall opendirectoryd
(umask 077; base64 -d <<< "$autologin" > /etc/kcpassword)
defaults write /Library/Preferences/com.apple.loginwindow autoLoginUser "$user"
# loginwindow locks an automatic login again if the last session ended locked, which only a person at the screen can undo
defaults delete /Library/Preferences/com.apple.loginwindow autoLoginUserScreenLocked 2>/dev/null || true
# No Setup Assistant, for the Mac or for the new user, and no question about keyboards it doesn't know (40 is ANSI).
touch /var/db/.AppleSetupDone
sudo -u "$user" touch "/Users/$user/.skipbuddy"
for keyboard in 9-13188-0 11-13188-0 50504-1133-0 260-7531-0; do # product-vendor-country; the last is the BMC's
  defaults write /Library/Preferences/com.apple.keyboardtype keyboardtype -dict-add "$keyboard" -int 40
done
pmset -a displaysleep 0 sleep 0 >/dev/null 2>&1 || true
launchctl enable system/com.apple.WindowServer
# Agents that retry forever without an Apple Account here, about 6 CPUs between them and 15% of the frame rate.
# The user domain shares the GUI session's list and exists before a login. Undo with launchctl enable.
uid=$(id -u "$user")
for agent in com.apple.imagent com.apple.accessibility.axassetsd com.apple.intelligenceflowd; do
  launchctl disable "user/$uid/$agent"
  launchctl bootout "gui/$uid/$agent" 2>/dev/null || true
done
# Undo the JIT workaround earlier versions installed: Malum's d8c6711 shim runs JavaScriptCore's JIT.
rm -f /Library/LaunchAgents/local.malum-nojit.plist
chflags nouchg "/Users/$user/Library/Group Containers/group.com.apple.loginwindow.persistent-apps/persistantApps" 2>/dev/null || true
launchctl asuser "$uid" launchctl unsetenv __XPC_JSC_useJIT 2>/dev/null || true
# The small About This Mac window drops the cores and the clock from the name of a Mac without a serial number, unless
# they are in this list, which has the serial number's last characters, the language and the region as its key.
name=$(ioreg -p IODeviceTree -n product -r -d 1 | sed -n 's/.*"product-name" = <"\(.*\)">$/\1/p')
where=$(sudo -H -u "$user" osascript -l JavaScript -e 'ObjC.import("Foundation")' -e \
  '$.NSLocale.preferredLanguages.js[0].js + "_" + $.NSLocale.currentLocale.countryCode.js' || true)
if [[ "$name" == *"("* && "$where" == ?*_?* ]]; then
  sudo -H -u "$user" defaults write com.apple.SystemProfiler "CPU Names" -dict-add "\"(null)-$where\"" "\"$name\""
fi
sync
