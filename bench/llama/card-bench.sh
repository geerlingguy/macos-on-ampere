#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Runs on macOS: card-bench.sh "CARD NAME" LABEL STEP... with the settings of BENCHMARKS.md's RX 580 rows, for any card.
# Output in /var/root/m15/LABEL.txt. Steps: text (the card's and the CPU's 24 greedy tokens), small (1B and 3B, stock and
# GCN kernels), long (3B with 4096 tokens), qwen:NCMOE (Qwen4 35B A3B with NCMOE layers' experts in RAM, a table row).
# A run stops after LIMIT seconds, and starts at START C or less (55 for the RX 6700 XT, which idles at 53 to 56). A card
# without a temperature reading rests REST seconds before each run instead. GCN is the GCN kernel's GGML_METAL_MUL_MM_GCN:
# 1, or 2 for tiles of 256 rows, faster on the RX 6700 XT.
card=${1:?card name}; l=${2:?label}; shift 2; [ $# -gt 0 ] || { sed -n 3,9p "$0"; exit 1; }
LIMIT=${LIMIT:-900} REST=${REST:-120} START=${START:-50} GCN=${GCN:-1}
cd /var/root/llama.cpp || exit 1; [ -e "/var/root/m15/$l.txt" ] && { echo "$l.txt exists"; exit 1; }
exec > "/var/root/m15/$l.txt" 2>&1
export GGML_METAL_DEVICE_NAME="$card" GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_NO_RESIDENCY=1
C=/usr/local/malum-gpu/polaris/windfall-amdgpu
M1=llama-3.2-1b-q8_0.gguf; M3=Llama-3.2-3B-Instruct-Q4_K_M.gguf; Q=/var/root/models/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf
temp() { $C clocks 2>&1 | sed -nE 's/.*(temperature:|edge) ([0-9]+) C.*/\2/p' | tail -1; }
cool() { t=$(temp); if [ -z "$t" ]; then sleep "$REST"; else for _ in $(seq 90); do [ "${t:-999}" -le "$START" ] && break; sleep 4; t=$(temp); done; fi
  echo "$(date +%T) start at ${t:-unknown} C"; }
limit() { perl -e 'alarm shift; exec @ARGV or die' "$LIMIT" "$@"; }
bench() { # GCN MODEL ARGS...
  local g=$1 m=$2 r; shift 2; cool; echo "== gcn $g: $m $*"
  GGML_METAL_MUL_MM_GCN=$g limit ./build/bin/llama-bench -m "$m" -ngl 99 "$@" --progress; r=$?
  echo "$(date +%T) rc $r, $(temp) C"; }
echo "card $card, GCN kernel $GCN, llama.cpp $(git rev-parse --short HEAD), $(date)"
for s in "$@"; do case $s in
  text) for m in $M1 $M3; do for g in 0 $GCN cpu; do
      a=(-ngl 99 -c 4096); [ $g = cpu ] && a=(-ngl 0 -dev none)
      echo "== text $m gcn $g"
      GGML_METAL_MUL_MM_GCN=${g/cpu/0} limit ./build/bin/llama-completion -m "$m" -n 24 "${a[@]}" --temp 0 --no-warmup -no-cnv \
        -p "The history of the Raspberry Pi began when a small group of engineers and academics at the University of Cambridge noticed that fewer students were applying to study computer science, and that those who did apply knew less about how computers work than students of the decade before. They decided to" \
        2>"/var/root/m15/$l-$m-$g.err" </dev/null; echo " rc $?"; done; done ;;
  small) for g in 0 $GCN; do for m in $M1 $M3; do bench $g $m -t 8 -p 512 -n 0 -r 3; bench $g $m -t 8 -p 0 -n 128 -r 3; done; done ;;
  long) bench $GCN $M3 -t 8 -p 512,4096 -n 128 -pg 4096,128 -r 3 ;;
  qwen:*) bench $GCN $Q -ncmoe "${s#*:}" -t 24 --repack 0 -lm none -nopo 1 -p 512 -n 128 -r 2 ;;
  *) echo "unknown step $s" ;;
esac; done
echo "$(date +%T) CARD-BENCH-DONE"
