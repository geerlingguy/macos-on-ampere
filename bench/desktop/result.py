#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""result.py MARKS PICTURES: pictures a second and gaps for motion, input to first new picture for single inputs"""
import sys

marks = [line.split() for line in open(sys.argv[1]) if line.startswith("MARK")]
pictures = sorted(int(line) for line in open(sys.argv[2]) if line.strip().isdigit())
waits, none = [], 0
for (_, a, what), (_, b, _) in zip(marks, marks[1:]):
    a, b = int(a), int(b)
    if what not in ("start", "hit"):
        continue
    new = [p for p in pictures if a < p <= b]
    if what == "hit":
        if new:
            waits.append((new[0] - a) / 1e6)
        else:
            none += 1
        continue
    gaps = sorted((q - p) / 1e6 for p, q in zip(new, new[1:]))
    if not gaps:
        print("no pictures")
        continue
    print(f"{len(new) / (b - a) * 1e9:.1f} pictures/s, first after {(new[0] - a) / 1e6:.0f} ms, gap median {gaps[len(gaps) // 2]:.1f}, "
          f"longest {gaps[-1]:.0f} ms, over 25 ms: {sum(g > 25 for g in gaps)}")
if waits or none:
    waits.sort()
    n = len(waits)
    middle = (waits[n // 2] + waits[(n - 1) // 2]) / 2 if n else 0
    print(f"{n} inputs: median {middle:.1f} ms, worst {waits[-1] if n else 0:.1f} ms; {none} without a new picture")
