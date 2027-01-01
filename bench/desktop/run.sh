#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs on macOS, in the desktop user's Terminal (README.md): run.sh build | small | launch | input KIND BUNDLE_ID [N] [MENU_X] | all
#   build   the programs, into ./build (Command Line Tools)
#   small   starting programs, files, pipes, messages
#   launch  time to the first window of ten apps, twice each; they must be closed before
#   input   one kind of input and the pictures it brings (input.m)
#   all     the above, with TextEdit, Safari and Finder windows that you opened before
# PICTURES="COMMAND": another program that prints the times of new pictures, e.g. from a driver's own trace
set -euo pipefail
cd "$(dirname "$0")"
out=results/$(date +%Y%m%d-%H%M%S); apps="com.apple.systempreferences com.apple.Safari com.apple.TextEdit com.apple.calculator
com.apple.Terminal com.apple.ActivityMonitor com.apple.Maps com.apple.Chess com.apple.Photos com.apple.AppStore"

build() {
  mkdir -p build
  xcrun clang -O2 small.c -o build/small
  for p in launch input hellokit; do xcrun clang -O2 -fobjc-arc -framework AppKit $p.m -o build/$p; done
  xcrun clang -O2 -fobjc-arc -framework AppKit -framework ScreenCaptureKit -framework CoreMedia pictures.m -o build/pictures
  xcrun swiftc -O hello.swift -o build/hello
}
small() {
  build/small build/hello build/hellokit | tee "$out/small.txt"
}
# shellcheck disable=SC2086  # one argument per app
launch() { build/launch $apps | tee "$out/launch.txt"; }
page() { # a long page for Safari to scroll
  python3 -c 'print("<title>scroll</title>" + "".join(f"<h3>Section {i}</h3><p>" + "The quick brown fox jumps over the lazy dog. " * 12 for i in range(600)))' > build/page.html
  echo "$PWD/build/page.html"
}
input() {
  local n="$out/$1-${2##*.}" pid
  # shellcheck disable=SC2086  # a command with its arguments
  ${PICTURES:-build/pictures} > "$n.pictures" 2> "$n.log" & pid=$!
  sleep 4
  if ! kill -0 $pid 2> /dev/null; then cat "$n.log" >&2; return 1; fi
  build/input "$@" > "$n.marks" || { kill $pid; return 1; }
  kill $pid; wait $pid 2> /dev/null || true
  echo "$1 ${2##*.}: $(python3 result.py "$n.marks" "$n.pictures")" | tee -a "$out/input.txt"
}

[ $# -gt 0 ] || { sed -n 3,9p "$0"; exit 1; }
mkdir -p "$out"
sw_vers > "$out/machine.txt"; sysctl -n machdep.cpu.brand_string hw.ncpu hw.memsize >> "$out/machine.txt"
system_profiler SPDisplaysDataType >> "$out/machine.txt"
case $1 in
  build|small|launch) "$1" ;;
  input) shift; input "$@" ;;
  all)
    build; small; launch
    open -a TextEdit "$(f=$(mktemp -d)/type.txt; echo > "$f"; echo "$f")"; open -a Safari "$(page)"; open /System/Library; sleep 8
    for k in "steps com.apple.TextEdit" "keys com.apple.TextEdit" "menus com.apple.finder 24" "drag com.apple.TextEdit" \
             "resize com.apple.TextEdit" "resize com.apple.Safari" "scroll com.apple.Safari" "scroll com.apple.finder"; do
      # shellcheck disable=SC2086  # kind, app and number
      input $k
    done ;;
  *) sed -n 3,9p "$0"; exit 1 ;;
esac
echo "results in $PWD/$out"
