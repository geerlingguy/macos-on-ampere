#!/bin/bash
# SPDX-License-Identifier: MIT
# Runs in macOS as root at boot (local.malum-iconwarm). Once per renderer build: draws every app's icon until a pass
# adds no shaders and no fewer time out, then has icon services draw them again. RenderBox gives up on an icon after 5 s and
# icon services keeps the grid placeholder it drew instead, and with a cold shader cache many icons take longer.
set -u
dir=/usr/local/malum-gpu
stamp=$dir/iconwarm.stamp
log() { echo "$(date '+%F %T') $*"; }

# icon services and the Dock belong to the person logged in at the screen
for _ in $(seq 120); do
  uid=$(stat -f %u /dev/console)
  [ "$uid" -ge 501 ] && pgrep -u "$uid" -x Dock >/dev/null && break
  sleep 5
done
[ "$uid" -ge 501 ] || { log "nobody logged in"; exit 1; }
user=$(id -un "$uid")
as() { launchctl asuser "$uid" sudo -u "$user" "$@"; }
# apps' renderer on the card, where there is one (polaris-boot.sh sets the link; by now it has)
card=$dir/app-card
[ -f "$card" ] || card=
build=$(cat "$dir/malum_gpud" ${card:+"$card"} | shasum -a 256 | cut -d' ' -f1)
[ "$(cat "$stamp" 2>/dev/null)" = "$build" ] && { log "icons already drawn with this renderer"; exit 0; }
sleep 20

apps=()
for a in /System/Applications/*.app /System/Applications/Utilities/*.app /Applications/*.app \
         /System/Library/CoreServices/Finder.app /System/Library/CoreServices/Applications/*.app; do
  [ -d "$a" ] && apps+=("$a")
done
apps+=(/ /Applications "/Users/$user" "/Users/$user/Desktop" "/Users/$user/Documents" "/Users/$user/Downloads")

draw='ObjC.import("AppKit");
function run(argv) {
  argv.forEach(function (p) {
    var img = $.NSWorkspace.sharedWorkspace.iconForFile(p);
    [32, 64, 128, 256].forEach(function (s) {
      var rep = $.NSBitmapImageRep.alloc.initWithBitmapDataPlanesPixelsWidePixelsHighBitsPerSampleSamplesPerPixelHasAlphaIsPlanarColorSpaceNameBytesPerRowBitsPerPixel(null, s, s, 8, 4, true, false, "NSDeviceRGBColorSpace", 0, 0);
      $.NSGraphicsContext.saveGraphicsState;
      $.NSGraphicsContext.setCurrentContext($.NSGraphicsContext.graphicsContextWithBitmapImageRep(rep));
      img.drawInRect($.NSMakeRect(0, 0, s, s));
      $.NSGraphicsContext.restoreGraphicsState;
    });
  });
}'

forget() {
  rm -rf "$(as getconf DARWIN_USER_CACHE_DIR)com.apple.iconservices" /Library/Caches/com.apple.iconservices.store
  killall -9 iconservicesd 2>/dev/null
  killall -9 iconservicesagent 2>/dev/null
  sleep 3
}

files() { find "$dir"/appcache*/mesa_shader_cache -type f 2>/dev/null | wc -l | tr -d ' '; }
was=-1
for pass in 1 2 3 4 5 6 7 8; do
  before=$(files)
  forget
  start=$(date +%s)
  (cd /tmp && as osascript -l JavaScript -e "$draw" "${apps[@]}" >/dev/null 2>&1)
  took=$(( $(date +%s) - start ))
  late=$(log show --last "$(( took + 5 ))s" --style compact \
           --predicate 'subsystem == "com.apple.renderbox" AND eventMessage CONTAINS "timed out"' 2>/dev/null | grep -c "timed out")
  log "pass $pass: ${#apps[@]} icons in $took s, $late timed out, shader cache $before -> $(files) files"
  # done when a pass adds no shaders and doesn't fix more icons than the last: what still times out never fits
  [ "$(files)" = "$before" ] && { [ "$late" = 0 ] || [ "$late" -ge "$was" ]; } && break
  was=$late
done

# One icon at a time for the cache the Dock reads: together, the Apps icon took over RenderBox's 5 s even warm (alone
# 2.2 s), and both icon services and the Dock's own cache kept the grid placeholder it got instead.
forget
for a in "${apps[@]}"; do (cd /tmp && as osascript -l JavaScript -e "$draw" "$a" >/dev/null 2>&1); done
rm -f "$(as getconf DARWIN_USER_CACHE_DIR)com.apple.dock.iconcache"
killall Dock 2>/dev/null
killall Finder 2>/dev/null
echo "$build" > "$stamp"
log "icons drawn again with a warm shader cache"
