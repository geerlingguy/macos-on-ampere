#!/bin/bash
# SPDX-License-Identifier: MIT
# On macOS as /usr/local/bin/windfall (astra-polaris video): the `video` command of Windfall's Pi 5 package.
# Usage: windfall video COMMAND...   runs a program, such as ffmpeg, with the card's video encoder and decoder
[ "${1:-}" = video ] && [ $# -gt 1 ] || { sed -n 's/^# Usage: //p' "$0" >&2; exit 2; }
shift
DYLD_INSERT_LIBRARIES=/usr/local/windfall/WindfallVideo.dylib exec "$@"
