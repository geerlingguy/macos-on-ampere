#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs on macOS: N rounds of test-backend-ops -o OP with WINDFALL_HDP=0 and 1, interleaved, and the totals.
# A failing run prints FAIL three times, so 6 FAIL are 2 cases.
cd /var/root/llama.cpp || exit 1
export GGML_METAL_DEVICE_NAME="RX 580" GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_NO_RESIDENCY=1
for _ in $(seq 1 "${N:-20}"); do for h in 0 1; do
  WINDFALL_HDP=$h ./build/bin/test-backend-ops test -b MTL0 -o "${OP:-CPY}" > /tmp/s.txt 2>&1
  grep SENT /tmp/s.txt | sed "s/^/HDP=$h /" >&2
  echo "$h $(grep -c OK /tmp/s.txt) $(grep -c 'sentinel' /tmp/s.txt) $(grep -c FAIL /tmp/s.txt)"
done; done | awk '{c[$1]+=$2;s[$1]+=$3;f[$1]+=$4} END{for(h in c)print "HDP="h, c[h],"OK",s[h],"sentinel",f[h],"FAIL"}'
