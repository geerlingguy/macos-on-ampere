<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# How many cores?

All 128 of the Astra's. macOS starts every core the machine has, unless you ask for fewer.

![Activity Monitor's CPU History on the Astra, Core 1 to Core 126 busy](images/activity-monitor-126-cores.jpg)

*Activity Monitor with 126 shell loops at 126 CPUs (`cores126-desk-20261224-020401`).*

| Cores | What sets the limit |
|---|---|
| 32 | Apple's kernel for this platform is built for at most 32 CPUs. |
| 64 | We patched the compiled kernel to move and enlarge its per-CPU tables. One processor set then holds 64. |
| 126 | A second patch adds another processor set for the other cores. 127 boots too, the most the kernel's own locks allow. |
| 128 | The kernel's ticket locks can't count past 127. A third patch lets them, and `--cpus 128` applies it. The desktop ran on 128 for 76 minutes ([docs/KERNEL.md](KERNEL.md#128-ticket-locks-in-steps-of-1)). |

## Why 64 was a wall

The kernel tracks groups of CPUs (which are running, which may take work, which have something waiting) as a single 64-bit number, one bit per CPU. CPU 0 is bit 0, CPU 63 is bit 63, and there is no bit 64. On arm64, shifting a 1 left by 64 places wraps around to shift 0, so CPU 64 would land on CPU 0's bit and the two would be mistaken for each other. Making those numbers wider means changing every instruction that reads or writes them. That needs the kernel's source code, and Apple hasn't published the source for this release. Intel Macs stop at 64 cores for the same reason.

## How we got past it

Those numbers belong to a processor set, and Apple's kernel is built with one. Our patch gives it a second: CPUs 0 to 63 stay in the first and the rest go in the second, so two CPUs that share a bit are never in the same number.

## What 128 costs

It is faster at some work and slower at other work than 64:

- Heavy computing gains: Cinebench 2026 scores 58% more on 128 cores than on 64, and HPL with OpenBLAS runs 42% faster (1,459 against 1,028 Gflops).
- Geekbench 7's multi-core score is 22% higher (28,849 against 23,652). It was lower until a fix for macOS's malloc, which lost memory on CPUs above 62.
- Starting many small programs was 19% slower or worse, measured before that fix ([docs/BENCHMARKS.md](BENCHMARKS.md#64-against-128-cores)).
- Apple's own math library, Accelerate, is slower with 126 threads than with 64 ([docs/HPL.md](HPL.md)), and so is some work inside the kernel.
- Sleep, most apps and long uptimes are untested.

To start another number, pass it to `astra-pack`, for example `--cpus 64`.

![Activity Monitor's CPU History on the Astra, Core 1 to Core 64 busy under HPL](images/activity-monitor-64-cores.jpg)

*Activity Monitor during HPL at 64 CPUs (`m11-desk64-20261218-101219`).*

The patches in detail: [docs/KERNEL.md](KERNEL.md#beyond-32-m11).
