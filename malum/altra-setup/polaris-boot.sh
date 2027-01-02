#!/bin/bash
# SPDX-License-Identifier: MIT
# Runs in macOS as root at boot (local.malum-polaris, from astra-polaris boot). Starts the Polaris card, then
# WindowServer's renderer on it, so that the first renderer WindowServer meets is the card's: a renderer started later
# gets the surfaces the first one drew from WindowServer's stale CPU copies (blank icons, missing glyphs).
# With an Nvidia RTX 30 card in the slot instead it starts that one (astra-nvidia), and stays to look after it.
# With an Intel Arc B-series card (astra-intel) it does too.
# polaris-boot.sh renderer [KEY=VALUE...] | llvmpipe: only (re)starts that renderer (astra-polaris desktop, desktop-off).
set -u
dir=/usr/local/malum-gpu/polaris
job=/Library/LaunchDaemons/local.malum-gpud.plist
log() { echo "$(date '+%F %T') $*"; }
# apps_on PROGRAM: what apps' renderers run from now on (MALUM_APP_CARD in local.malum-appgpud); the CPU's if the card fails
apps_on() { ln -sfn "$1" /usr/local/malum-gpu/app-card; }

# renderer KEY=VALUE...: the llvmpipe job, turned into the card's under another label, with these in its environment
renderer() { card_renderer si $dir/malum_gpud.macsi RWA_RADEONSI=/dev/null "$@"; }

# card_renderer LABEL PROGRAM DRIVER=VALUE KEY=VALUE...
card_renderer() {
  local label=$1 program=$2 driver=$3 env_sed=() kv
  local si=/var/run/local.malum-gpud-$label.plist key=${driver%%=*}
  shift 3
  for kv in "$@"; do
    [[ $kv =~ ^[A-Z_][A-Z0-9_]*=[^\|\'\"\<\>]*$ ]] || { log "not KEY=VALUE: $kv"; return 1; }
    env_sed+=(-e "s|<key>$key</key>|<key>${kv%%=*}</key><string>${kv#*=}</string><key>$key</key>|")
  done
  sed -e "s|<string>/usr/local/malum-gpu/malum_gpud</string>|<string>$program</string>|" \
    -e "s|<key>RWA_SOFTWARE</key><string>1</string>|<key>$key</key><string>${driver#*=}</string>|" \
    -e "s|<string>local.malum-gpud</string>|<string>local.malum-gpud-$label</string>|" \
    -e "s|/usr/local/malum-gpu/cache<|/usr/local/malum-gpu/cache-$label<|" ${env_sed[@]+"${env_sed[@]}"} $job > "$si"
  grep -qF "<string>$program</string>" "$si" || return 1
  launchctl bootout system/local.malum-gpud 2>/dev/null
  launchctl bootout system/local.malum-gpud-sw 2>/dev/null
  launchctl bootout system/local.malum-gpud-si 2>/dev/null
  launchctl bootout system/local.malum-gpud-nv 2>/dev/null
  sleep 1
  launchctl bootstrap system "$si"
}

# The llvmpipe renderer: its own job, or under another label when astra-polaris boot has disabled that one
llvmpipe() {
  launchctl bootout system/local.malum-gpud-si 2>/dev/null
  launchctl bootout system/local.malum-gpud-nv 2>/dev/null
  launchctl bootout system/local.malum-gpud-sw 2>/dev/null
  sleep 1
  launchctl bootstrap system $job 2>/dev/null && return
  sed 's|<string>local.malum-gpud</string>|<string>local.malum-gpud-sw</string>|' $job > /var/run/local.malum-gpud-sw.plist
  launchctl bootstrap system /var/run/local.malum-gpud-sw.plist
}

case "${1:-}" in
  renderer) shift; renderer "$@"; exit ;;
  llvmpipe) llvmpipe; exit ;;
esac

fallback() {
  log "$1: WindowServer's renderer stays on llvmpipe"
  llvmpipe
  exit 1
}

# The PCI IDs of a display controller of this vendor (ioreg prints them little-endian), e.g. de10 0325 for an RTX 3060
card_of() {
  ioreg -rc IOPCIDevice -d1 -w0 | awk -F'[<>]' -v vendor="$1" '
    /\+-o/ { v = d = c = "" } /"vendor-id"/ { v = $2 } /"device-id"/ { d = $2 } /"class-code"/ { c = $2 }
    substr(v, 1, 4) == vendor && c ~ /^00..03/ && d != "" { print substr(v, 1, 4), substr(d, 1, 4); exit }'
}

# Starts the card and WindowServer's renderer on it, then waits: Windfall's tool looks after the card until it is told to
# stop. When the tool ends or the renderer keeps crashing, llvmpipe takes over.
nvidia() {
  local nv=/usr/local/malum-gpu/nvidia out=/var/log/malum_nvidia.log env=() monitor=() kv server i
  local ready="the card is the kernel's"
  [ -x $nv/windfall-nvidia ] && [ -x $nv/malum_gpud ] || fallback "an Nvidia card, but no renderer for it in $nv"
  for _ in $(seq 30); do ioreg -rc WindfallAccelerator -d1 | grep -q WindfallAccelerator && break; sleep 1; done
  apps_on $nv/malum_gpud
  log "starting the Nvidia card ($1)"
  # MONITOR in boot.env there: hdmi, dp, any (a macOS display on every monitor, if the kext and Windfall have several) or none. An RTX PRO 6000 Blackwell has only DisplayPort
  local port=hdmi
  [ "$1" = "de10 b42b" ] && port=dp
  i=$(sed -n 's/^MONITOR=//p' $nv/boot.env 2>/dev/null | tail -1)
  $nv/windfall-nvidia 2>&1 | grep -q -e --monitor && monitor=(--monitor "${i:-$port}") # an older one shows nothing on the card's ports
  if [ "${i:-$port}" = any ] && $nv/windfall-nvidia 2>&1 | grep -q -e --desktop; then
    monitor+=(--desktop card)
    env+=(MALUM_GPU_DESKTOP=/private/tmp/windfall-nvidia.desktop) # which buffers the monitors show; serve makes it
  fi
  grep -qx CLOCKS=max $nv/boot.env 2>/dev/null && monitor+=(--clocks max) # the card's fastest state all the time, for benchmarks
  : > $out
  $nv/windfall-nvidia serve $nv/fw ${monitor[@]+"${monitor[@]}"} >> $out 2>&1 &
  server=$!
  # shellcheck disable=SC2064 # server is this one
  trap "launchctl bootout system/local.malum-gpud-nv 2>/dev/null; kill -TERM $server; wait $server; exit 0" TERM INT
  for ((i = 0; i < 300; i++)); do # it takes 2 seconds
    grep -q "$ready" $out && break
    kill -0 $server 2>/dev/null || break
    sleep 0.1
  done
  grep -q "$ready" $out || { kill -TERM $server 2>/dev/null; wait $server; fallback "the Nvidia card did not start"; }
  # With a monitor on the card's HDMI the renderer copies its frames to where the card shows them from.
  while read -r kv; do env+=("$kv"); done < <(
    sed -n "s/^the renderer's frames go to VRAM +\([0-9]*\) MiB, \([0-9]*\) MiB apart\$/MALUM_GPU_SCANOUT=\1 MALUM_GPU_SCANOUT_STEP=\2/p" $out | tr ' ' '\n')
  while read -r kv; do env+=("$kv"); done < <(grep -E '^[A-Z_][A-Z0-9_]*=' $nv/boot.env 2>/dev/null)
  card_renderer nv $nv/malum_gpud RWA_ZINK=any HOME=/var/root ${env[@]+"${env[@]}"} || {
    kill -TERM $server; wait $server; fallback "the Nvidia card's renderer did not start"; }
  log "WindowServer's renderer runs on the Nvidia card: ${env[*]-}"
  look_after $server "the Nvidia card"
}
# Waits for the card's server and its renderer, and ends with the CPU's renderer
look_after() {
  local i
  while kill -0 "$1" 2>/dev/null; do
    i=$(launchctl print system/local.malum-gpud-nv 2>/dev/null | sed -n 's/^[[:space:]]*runs = //p')
    [ "${i:-0}" -le 3 ] || { log "the renderer has started $i times"; break; } # 1 when nothing ever went wrong
    sleep 5 &
    wait $! # a signal ends this wait, not a sleep in the foreground
  done
  # The renderer first: it uses the card
  launchctl bootout system/local.malum-gpud-nv 2>/dev/null
  kill -TERM "$1" 2>/dev/null
  wait "$1"
  fallback "$2 stopped"
}
# The same for an Intel card. Without a renderer for it (malum_gpud), or with MONITOR=none in boot.env there, only for Metal's
# compute: then the CPU draws the desktop.
intel() {
  local xe=/usr/local/malum-gpu/intel out=/var/log/malum_intel.log env=() kv server i
  [ -x $xe/windfall-intel ] || fallback "an Intel card, but no windfall-intel in $xe"
  for _ in $(seq 30); do ioreg -rc WindfallAccelerator -d1 | grep -q WindfallAccelerator && break; sleep 1; done
  log "starting the Intel card ($1)"
  if [ ! -x $xe/malum_gpud ] || grep -qx MONITOR=none $xe/boot.env 2>/dev/null; then
    llvmpipe
    exec $xe/windfall-intel serve $xe/fw/bmg_guc_70.bin > $out 2>&1
  fi
  apps_on $xe/malum_gpud
  : > $out
  $xe/windfall-intel serve $xe/fw/bmg_guc_70.bin any >> $out 2>&1 &
  server=$!
  # shellcheck disable=SC2064 # server is this one
  trap "launchctl bootout system/local.malum-gpud-nv 2>/dev/null; kill -TERM $server; wait $server; exit 0" TERM INT
  for ((i = 0; i < 300; i++)); do # it takes 4 seconds with monitors
    grep -q '^macOS has the' $out && break
    kill -0 $server 2>/dev/null || break
    sleep 0.1
  done
  grep -q '^macOS has the' $out || { kill -TERM $server 2>/dev/null; wait $server; fallback "the Intel card did not start"; }
  env=(MALUM_GPU_DESKTOP=/private/tmp/windfall-nvidia.desktop) # Windfall's name for it: which buffers the monitors show
  while read -r kv; do env+=("$kv"); done < <(grep -E '^[A-Z_][A-Z0-9_]*=' $xe/boot.env 2>/dev/null)
  # Zink as with an Nvidia card, and its label, so that whatever stops that renderer stops this one
  card_renderer nv $xe/malum_gpud RWA_ZINK=any HOME=/var/root "${env[@]}" || {
    kill -TERM $server; wait $server; fallback "the Intel card's renderer did not start"; }
  log "WindowServer's renderer runs on the Intel card: ${env[*]}"
  look_after $server "the Intel card"
}
card=$(card_of de10)
[ -z "$card" ] || nvidia "$card"
card=$(card_of 8680)
[ -z "$card" ] || intel "$card"

[ -x $dir/windfall-amdgpu ] || fallback "no $dir/windfall-amdgpu"
cd $dir || fallback "no $dir"
apps_on $dir/malum_gpud.macsi
for _ in $(seq 30); do ioreg -rc WindfallAccelerator -d1 | grep -q WindfallMetal && break; sleep 1; done
log "starting the card"
./windfall-amdgpu post > /var/log/malum_polaris_post.log 2>&1 || fallback "post failed"
# DPM picks the memory clock; modeset's urgency watermarks keep HDMI fed at the lowest one
# gpu.card: what radeonsi has to know about a Navi card, in place of a recording from Linux
# GFX_INIT_ARGS (Navi: GFX10_INIT_ARGS) in boot.env: options for this card, e.g. --power-limit 110
gfx_args=() monitor=() navi=0
ioreg -rc WindfallAccelerator -d1 | grep -Eq 'Pro W5500|RX 6700 XT|PRO W7700|RX 9070 XT' && navi=1
key=GFX_INIT_ARGS
[ $navi = 0 ] || key=GFX10_INIT_ARGS # its own, so that no Polaris option reaches a Navi card
read -ra gfx_args < <(sed -n "s/^$key=//p" $dir/boot.env 2>/dev/null)
[ $navi = 0 ] || ./windfall-amdgpu display-status > /var/log/malum_polaris_display.log 2>&1 # UEFI's mode, before our start
./windfall-amdgpu gfx-init --fw fw --card gpu.card ${gfx_args[@]+"${gfx_args[@]}"} > /var/log/malum_polaris_gfxinit.log 2>&1
grep -q "kernel owns its ring" /var/log/malum_polaris_gfxinit.log || fallback "gfx-init failed"
touch /var/run/malum-polaris.started
# MODESET_ARGS in boot.env: options for the monitor, e.g. --connector 3 to keep the desktop on that port
read -ra monitor < <(sed -n 's/^MODESET_ARGS=//p' $dir/boot.env 2>/dev/null)
# MONITOR=any in boot.env: a macOS display on every monitor, if the kext and Windfall have several
if grep -qx MONITOR=any $dir/boot.env 2>/dev/null; then
  out=/var/log/malum_polaris_displays.log
  : > $out
  ./windfall-amdgpu --fw fw --desktop card displays >> $out 2>&1 &
  displays=$!
  for ((i = 0; i < 100; i++)); do
    grep -q "draws macOS's displays" $out && break
    kill -0 $displays 2>/dev/null || break
    sleep 0.1
  done
  if grep -q "draws macOS's displays" $out; then
    env=(MALUM_GPU_DESKTOP=/private/tmp/windfall-nvidia.desktop) # which buffers the monitors show; displays makes it
    while read -r kv; do env+=("$kv"); done < <(grep -E '^[A-Z_][A-Z0-9_]*=' $dir/boot.env | grep -Ev '^(GFX(10)?_INIT_ARGS|MODESET_ARGS|MONITOR|MALUM_GPU_SCANOUT[A-Z_]*)=')
    renderer "${env[@]}" || { kill -TERM $displays; wait $displays; fallback "the card's renderer did not start"; }
    log "WindowServer's renderer runs on the card, for several displays: ${env[*]}"
    wait $displays
    fallback "the card's displays stopped"
  fi
  kill -TERM $displays 2>/dev/null
  wait $displays
  log "one display only: $(tail -1 $out)"
fi
hdmi=1 own=()
# UEFI may stretch a smaller picture to the monitor's 1080p; the desktop needs one at 1080p
[ $navi = 0 ] || grep -q 'DCSURF_PRI_VIEWPORT_DIMENSION *04380780' /var/log/malum_polaris_display.log || own=(--own-mode)
./windfall-amdgpu ${monitor[@]+"${monitor[@]}"} ${own[@]+"${own[@]}"} modeset --hdmi --fw fw > /var/log/malum_polaris_modeset.log 2>&1 || hdmi=0
grep -i 'test pattern' /var/log/malum_polaris_modeset.log || log "no HDMI mode set"
./windfall-amdgpu mirror-off | tee /var/log/malum_polaris_mirror.log
step=$(sed -n 's/.*buffers are \([0-9]*\) MiB apart/\1/p' /var/log/malum_polaris_mirror.log)
# KEY=VALUE lines from astra-polaris boot, e.g. MALUM_GPU_SCANOUT=16
env=()
while read -r kv; do
  [[ $hdmi = 0 && $kv = MALUM_GPU_SCANOUT* ]] || env+=("$kv") # without a mode, WindowServer's own copy is all there is
done < <(grep -E '^[A-Z_][A-Z0-9_]*=' $dir/boot.env 2>/dev/null | grep -Ev '^((GFX(10)?_INIT|MODESET)_ARGS|MONITOR)=')
[ -z "$step" ] || env+=("MALUM_GPU_SCANOUT_STEP=$step")
renderer ${env[@]+"${env[@]}"} || fallback "the card's renderer did not start"
log "WindowServer's renderer runs on the card: ${env[*]-}"
# From here on: macOS offers the monitor's own modes (System Settings > Displays), and the card shows the one it picks
[ $navi = 0 ] || exec ./windfall-amdgpu ${monitor[@]+"${monitor[@]}"} --fw fw display-watch >> /var/log/malum_polaris_modes.log 2>&1
