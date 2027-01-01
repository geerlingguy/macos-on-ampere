<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Benchmarks

macOS 27.2.1 (26B131) on the Astra (Ampere Altra Max, 128 Neoverse N1 cores, of which macOS can use 64; Geekbench reads 3.0 GHz; 256 GiB given to macOS) as `VirtualMac2,1`, with the RX 460 drawing the desktop. Pi 5 numbers are from the owner's "macOS on Pi 5" project (pectin, Cortex-A76), run with the same builds.

| Test | Pi 5 (4 cores) | Astra, 32 CPUs | Astra, 64 CPUs | Run |
|---|---|---|---|---|
| Geekbench 7.1.2 CPU, single-core | 740 | 1003 | **1007** | `bench-gb7-cpu-20261220-0859`, `bench-gb7-cpu64-hide-20261220-1314` ([1141333](https://browser.geekbench.com/v7/cpu/1141333)) |
| Geekbench 7.1.2 CPU, multi-core | 1883 | 17112 | **23633** | `bench-gb7-cpu-20261220-0859`, `bench-gb7-cpu64-hide-20261220-1314` ([1141333](https://browser.geekbench.com/v7/cpu/1141333)) |
| Cinebench 2026, multi-thread | 589 | not run | **11298** | `bench-cb-cpux64-noam-20261220-1124` |
| Cinebench 2026, single-thread | 165 | not run | **206** | `bench-cb-cpu1-64-20261220-1140` |
| Geekbench 7.1.2 Metal | 219 (V3D), 25463 (RX 580, [536374](https://browser.geekbench.com/v7/gpu/536374)), 94220 (RX 6700 XT, [554843](https://browser.geekbench.com/v7/gpu/554843)), 134044 (RX 9070 XT, [554714](https://browser.geekbench.com/v7/gpu/554714)), 93373 (PRO W7700, [540574](https://browser.geekbench.com/v7/gpu/540574)) | crashed (RX 460) | **49889** (RX 580, no power limit, 128 CPUs, [558371](https://browser.geekbench.com/v7/gpu/558371); 4682 before Windfall's buffer fixes), **119074** (RX 6700 XT), **117190** (PRO W7700), **171612** (RX 9070 XT, 128 CPUs, [565702](https://browser.geekbench.com/v7/gpu/565702); 161493 on 2026-12-28, 158304 with 64), **262208** (RTX PRO 6000 Max-Q, 128 CPUs, [555798](https://browser.geekbench.com/v7/gpu/555798)) | `bench-gb7-gpu-rx460-20261220-0906`, `shared-1-20261222-133018` ([533753](https://browser.geekbench.com/v7/gpu/533753)), `navi-si-29` ([536071](https://browser.geekbench.com/v7/gpu/536071)), `bench-w7700-20261223-1938` ([537853](https://browser.geekbench.com/v7/gpu/537853)), `bench-9070xt-20261224` ([540763](https://browser.geekbench.com/v7/gpu/540763)), `rx9070b-2` ([554977](https://browser.geekbench.com/v7/gpu/554977)), `rx9070c-2` ([565702](https://browser.geekbench.com/v7/gpu/565702)) |

With 126 CPUs and 500 GiB (an experiment, see [KERNEL.md](KERNEL.md)), Geekbench 7.1.2 CPU scores 1005 single-core and **20173** multi-core, 15% less than with 64 CPUs and 256 GiB ([1167880](https://browser.geekbench.com/v7/cpu/1167880), one run, `bench-gb7-cpu126-20261224` on boot `cores126-ram500c-desk-20261224-084355`). Why was not measured. HPL gains from the same CPUs ([HPL.md](HPL.md)).

### 64 against 128 cores

The same tests on 128 CPUs (`c128-128-20261225-031635`) and on 64 (`c128-back64-20261225-044413`), both with 256 GiB and the desktop, one run each unless two numbers are given (2026-12-25).

| Test | 64 | 128 | Change |
|---|---|---|---|
| Geekbench 7.1.2 CPU, single-core | 1012 | 1009 | same |
| Geekbench 7.1.2 CPU, multi-core | 23652 ([1172670](https://browser.geekbench.com/v7/cpu/1172670)) | 20673 ([1172365](https://browser.geekbench.com/v7/cpu/1172365)) | 13% lower |
| Cinebench 2026, multi-thread | 11318 | 17938 | 58% higher |
| HPL, OpenBLAS, N = 80000, one thread per CPU | 1,028.3 Gflops | 1,459.1 Gflops | 42% higher |
| 96 checksum jobs of 1 GiB through pipes | 122.0 s | 183.6 s | takes 51% longer |
| `/usr/bin/true` started by 64 shell loops | 1506 and 1435 a second | 1190 a second | 19% lower |
| `/usr/bin/true` started by 128 shell loops | not run | 311 a second | |

Work that computes gains; work that spends its time in the kernel loses. Where in the kernel was not measured.

**Since then:** programs' memory grew without end on CPUs above 62, which also cost time ([KERNEL.md](KERNEL.md#past-64-a-second-processor-set)). With that fixed, Geekbench gains from 128 CPUs. One run each on the same day, both on 128 CPUs:

| Test | Before (payload de64ee74) | After (`malloc-cpu-1-20261225-164943`) |
|---|---|---|
| Geekbench 7 CPU, single-core | 986 | 996 |
| Geekbench 7 CPU, multi-core | 17230 ([1176536](https://browser.geekbench.com/v7/cpu/1176536)) | 28849 ([1176696](https://browser.geekbench.com/v7/cpu/1176696)) |

That is 22% above the 64-CPU run in the first table. The other tests there, and 64 CPUs with the fix, were not run again.

### Same machine under Linux

Geekbench 7.1.2 Linux ARM Preview on the Astra's Ubuntu 26.04.1 (kernel 7.0.0), and on the harness's Raspberry Pi 5 (Pi OS, 2.4 GHz):

| Test | Pi 5, Linux | Astra Linux, 64 cores (`taskset -c 0-63`) | Astra Linux, 128 cores | Run |
|---|---|---|---|---|
| Geekbench 7.1.2 CPU, single-core | 810 | 1045 | 1044 | `bench-gb7-cpu-pi5linux-20261220-2134` ([1142710](https://browser.geekbench.com/v7/cpu/1142710)), `bench-gb7-cpu-linux64-20261220-2134` ([1142689](https://browser.geekbench.com/v7/cpu/1142689)), `bench-gb7-cpu-linux128-20261220-2126` ([1142653](https://browser.geekbench.com/v7/cpu/1142653)) |
| Geekbench 7.1.2 CPU, multi-core | 2064 | 20505 | 24619 | same |

On 64 cores, macOS scores 15% more than Linux in multi-core (23633 against 20505) and the same in single-core. Why is an open question: `taskset` pins Geekbench to cores 0–63 while Linux keeps its own work and memory placement across all 128, and macOS spreads its 64 over the mesh as the packer chose. Not investigated further.

### Memory bandwidth

`bench/io/mem.c`, STREAM's four kernels on three 1 GiB arrays (512 MiB on the Pi 5), best of 10, built from the same source for both systems (`bench/io/build.sh`). GB/s, triad:

| Threads | Astra macOS | Astra Linux | Pi 5 Linux |
|---|---|---|---|
| 1 | 24.0 | 23.7 | 7.7 |
| 2 | 46.0 | 45.1 | 7.7 |
| 4 | 81.9 | 79.9 | 6.7 |
| 8 | 117.4 | 121.7 | |
| 16 | 160.5 | 162.7 | |
| 32 | **172.5** | **168.6** | |
| 48 | 171.7 | 167.3 | |
| 64 | 168.2 | 166.1 | |
| 128 | | 150.6 | |

Runs: `bench-mem-macos64-20261220-2154-v2`, `bench-mem-linux128-20261220-2125-v2`, `bench-mem-pi5linux-20261220-2129`. Copy, scale and add are within a few percent of triad. The Astra's eight channels of DDR4-3200 give 204.8 GB/s at most; both systems reach 84% of it at 32 threads, so macOS's memory setup (normal cacheable memory, 16 KiB pages) costs nothing here. More threads than 32 only add contention. An earlier macOS sweep with the three arrays allocated separately (`bench-mem-macos64-20261220-2115`) was within 4% of this one.

### NVMe

`bench/io/disk.c` through `bench/io/disk-suite.sh` on the same 64 GiB partition of the Toshiba KXG60ZNV1T02 (partition 7, "bench"): Linux `/dev/nvme0n1p7` with `O_DIRECT`, macOS `/dev/rdisk0s7` with `F_NOCACHE`. Each thread keeps one request in flight; the suite first writes the whole 32 GiB span it tests. The drive is PCIe Gen3 x4, but its adapter links at x1 (`LnkSta: Speed 8GT/s, Width x1 (downgraded)`), about 985 MB/s at most.

| Test (30 s each) | Linux | macOS, one command at a time | macOS, 63 in flight |
|---|---|---|---|
| Sequential read, 1 MiB, 4 threads | 905.5 MB/s | 701.9 MB/s | **893.6 MB/s** |
| Sequential write, 1 MiB, 4 threads | 876.2 MB/s | 761.7 MB/s | **877.1 MB/s** |
| Random read, 4 KiB, 1 thread | 7638 IOPS (131 µs) | 8496 IOPS (118 µs) | **10618 IOPS (94 µs)** |
| Random read, 4 KiB, 32 threads | 203483 IOPS | 8300 IOPS | **167796 IOPS** |
| Random write, 4 KiB, 1 thread | 34878 IOPS (29 µs) | 28476 IOPS (35 µs) | **55312 IOPS (18 µs)** |
| Random write, 4 KiB, 32 threads | 204258 IOPS | 24227 IOPS | **203360 IOPS** |

Runs: `bench-disk-linux-20261220-2120`; `bench-disk-macos64-20261220-2150` (boot `bench-disk-20261220-214419`); `bench-disk-macos64-20261220-2245-snoop` (boot `nvme-snoop1-20261220-223549`).

- **The driver used to handle one request at a time.** Malum's driver held one lock across each command and its polled wait, so 32 threads got what one got. Now (Altra build only) each command takes one of 63 slots, with its own command ID and PRP list; the lock covers only slot state, submission and reaping, and every waiting thread reaps completions for all, so no interrupt is needed. A request keeps up to 16 of its commands in flight. That alone gave 893 MB/s and 99237 random-read IOPS at 32 threads (`bench-disk-macos64-20261220-2225-q`).
- **No cache maintenance.** The Altra's PCIe snoops the CPU caches for requests without the No Snoop attribute (boot 23), and the drive's DevCtl Enable No Snoop is off (0x2020; the driver clears it anyway, and keeps cache maintenance if it won't clear). Dropping the per-request kernel mapping and cache clean took 32-thread random reads from 99237 to 167796 IOPS and one-thread writes from 40826 to 55312.
- **One request at a time, macOS is now faster than Linux:** polling answers sooner than an interrupt.
- **Checked:** `disk DEVICE verify` writes a block, dirties the buffer in the CPU cache, reads it back and compares, on each thread's own blocks: 0 wrong of about 1.2 million blocks per run at 4 KiB × 32 threads, 1 MiB × 8 and 132 KiB × 16, with and without cache maintenance (`bench-verify-macos-20261220-2230-q1`, `-2244-snoop`). A 4 GiB random file written, reread and copied through APFS kept its SHA-256 (`bench-apfs-verify-20261220-2247-snoop`).
- **Still behind Linux:** random reads at 32 threads (82%). Every waiting thread spins and takes one lock to reap. A single reaper with the others asleep was slower (`nvme-sleep1-20261221-003414`); interrupts might cut that contention.
- **An x4 adapter:** both systems now fill the x1 link sequentially (about 985 MB/s at most), so x4 would raise sequential throughput toward the drive's own limit (about 3 GB/s for the XG6 series, by Toshiba's data sheet; not measured here), and random I/O with it. Worth it for both.

### GPU: RX 580 against RX 460

Both cards in the Astra under macOS, memory held at its top clock on both except where noted. The RX 580 has 36 compute units and a 256-bit bus, the RX 460 14 and 128-bit.

| Test | RX 460 | RX 580 | Gain | Runs |
|---|---|---|---|---|
| llama.cpp, Llama 3.2 1B Q8_0, generation (tg64) | 43.8 t/s | **121.6 t/s** | 2.8× | `bench-windfall5-20261221`, `m14-580-27-20261221-191054` |
| Same, prompt (pp128) | 169.3 t/s | **390.6 t/s** | 2.3× | same |
| VRAM copy, radeonsi (`si_probe.mac`, read + written) | 84.2 GB/s | **202.4 GB/s** | 2.4× | `windfall2-20261221-014130`, `m14-580-16-20261221-152743` |
| VRAM copy, Metal (`polaris-metal-test`) | 43.7 GB/s | **108.6 GB/s** | 2.5× | same |
| Desktop: window moves in 20 s (`move.js`) | 5716 | 5805 | none | `m13-direct-20261220-081754`, `m14-580-16-20261221-152743` |

The desktop doesn't gain, because both cards already present at the display's 60 Hz.

llama.cpp on the RX 580 and the Astra's CPU (tokens per second, `llama-bench`, llama.cpp 3e09b63). Each GPU run started with the card at 50 °C or less, on Windfall b7d5fc9 (`m15-12-20261222-003919`):

| Model | Test | Stock kernel, clock left to DPM | GCN kernel, clock left to DPM | GCN kernel, memory pinned | CPU, 32 threads |
|---|---|---|---|---|---|
| Llama 3.2 1B Q8_0 | pp512 | 778.5 | 1219.6 | 1307.1 | **1439.6** |
| | tg128 | **122.1** | 121.8 | 121.0 | 42.6 (tg64) |
| Llama 3.2 3B Instruct Q4_K_M | pp512 | 304.1 | **415.2** | 406.1 | 377.1 |
| | tg128 | **62.2** | 60.7 | 59.0 | 29.1 (tg64) |

CPU runs: `m14-580-27-20261221-191054`, and `m15-2-20261221-201620` for the 1B prompt. "GCN kernel" is Windfall's own matrix multiply for prompts (`GGML_METAL_MUL_MM_GCN=1`).

- **Against the CPU:** the card is 2.1 times as fast at 3B generation and 10% faster at 3B prompts. At 1B prompts the CPU still leads. After the repaste, without a power limit, the 1B model runs at the same speed as before: pp512 1232.97 ± 6.85, tg128 121.48 ± 0.29 (GCN kernel, clock left to DPM, Windfall 19ae058, `shared-1-20261222-133018`). The CPU's generation runs are 64 tokens long, the card's 128.
- **Heat (before the repaste):** after a couple of minutes under load the card reaches about 80 °C, its core drops from 1200 MHz to 650–950, and 3B generation falls to 44–52 t/s (`m15-9`, `m15-10`, `m15-11`). Let it cool before each run.
- **Earlier prompt numbers were wrong.** Until M15, flash attention gave wrong results on the card for prompts of about 20 tokens or more, so M14's prompt speeds (3B pp512 136.5) don't compare, nor does the pp128 row in the table above. Both models now write sensible text at their full 131072-token context (`m15-9-20261221-221313`).
- **Power limit:** the table above was measured without one. The card then draws 120–157 W. Before it was repasted it fell off the PCIe bus within a minute in 3 of 3 runs with 4096-token prompts (`m15-13` to `m15-15`), and needed a 110 W limit to finish. After, it finished 2 of 2 without one, at up to 72 °C (`m15-20`).

The RX 580 with the 110 W limit against no limit:

| Llama 3.2 3B Instruct Q4_K_M | 110 W, before the repaste (`m15-17-20261222-024027`) | No limit, before the repaste (`m15-12-20261222-003919`) | No limit, after it: run 1 / run 2 (`m15-20-20261222-111912`) |
|---|---|---|---|
| pp512 | 370.4 | 415.2 | **423.86 ± 0.46** / **424.82 ± 1.95** |
| pp4096 | 190.9 | card dropped | **203.80 ± 0.64** / **203.94 ± 0.85** |
| tg128 | 53.3 | 60.7 | **62.65 ± 0.05** / **62.64 ± 0.05** |
| pp4096 + tg128 | 172.2 | card dropped | **187.69 ± 0.82** / **186.95 ± 0.12** |

Last column: GCN kernel, `llama-bench`'s default flash attention, memory clock left to DPM, 3 repetitions, started at 43 °C and 50 °C, llama.cpp 3e09b63, Windfall 9a44558. At the wall the runs took roughly 297–370 W, against about 153 W with macOS idle before them. Those are read off a graph of an outlet that may feed more than the Astra.

Windfall 19ae058 (PR 30) runs at the same speed: pp512 424.70 ± 0.84, pp4096 204.15 ± 0.89, tg128 62.40 ± 0.07, pp4096 + tg128 187.86 ± 0.15, at up to 72 °C and 157 W, with the other settings unchanged (`shared-1-20261222-133018`).

The RX 460 on the owner's Pi 5 (8 GB, macOS 27.2.1 on pectin, PCIe x1), 2026-12-22, from the "macOS on Pi 5" project: Windfall ed6dccc, llama.cpp 0e66caddc, tokens per second. A later run, used in the charts, is in the next table:

| Model | Test | Stock kernel, flash attention off | GCN kernel, flash attention off | GCN kernel, flash attention on |
|---|---|---|---|---|
| Llama 3.2 1B Q8_0 | pp512 | 308.95 | 499.80 | **506.54** |
| | tg128 | 53.50 | 53.53 | **57.47** |
| Llama 3.2 3B Instruct Q4_K_M | pp512 | 122.75 | 191.31 | **192.80** |
| | tg128 | 27.92 | 27.89 | **29.99** |

In a 24-token test the 3B model's text was sensible with either kernel but not identical; the cause isn't confirmed. The 1B text was identical.

The cards on the Pi 5, from the same project (card in an eGPU dock at PCIe Gen 3 x1, llama.cpp 0e66caddc, the desktop drawn by the Pi's own GPU during the compute tests). The PRO W7700 (16 GB) ran on 2026-12-24 with its own power limit, on Windfall 37db9f0 ([PR 106](https://github.com/geerlingguy/windfall/pull/106)) and most likely Pectin 55d831e, with the memory clock on automatic unless noted; it is faster [since 2026-12-27](#pro-w7700-on-the-pi-5-with-matrix-instructions). The RX 6700 XT (AMD's own, 12 GB) ran on 2026-12-24 without an added limit, on Windfall d675560; its own limits are 186 W and 2854 MHz, and Windfall holds its memory at 1000 MHz. The RX 580 ran on 2026-12-23 without an added limit, on Windfall 6746943, and on 2026-12-22 capped at 110 W and 1100 MHz, on 0f03db4. Its own limit is 145 W and 1200 MHz. The RX 460 ran on 2026-12-22 without an added limit:

| Test | PRO W7700 | RX 6700 XT | RX 580 | RX 580, 110 W | RX 460 |
|---|---|---|---|---|---|
| Llama 3.2 3B Instruct Q4_K_M, pp512 | **1360.6 t/s** | 1141.7 t/s | 417.72 t/s | 369.44 t/s | 191.13 t/s |
| Same, pp4096 | **916.3 t/s** | 791.9 t/s | 200.98 t/s | 190.21 t/s | 88.06 t/s |
| Same, tg128 | **109.8 t/s** | 107.4 t/s | 58.96 t/s | 54.27 t/s | 29.95 t/s |
| Same, pp4096 + tg128 | **703.2 t/s** | 643.9 t/s | 184.62 t/s | 174.42 t/s | 79.84 t/s |
| Llama 3.2 1B Q8_0, pp512 | **3791.1 t/s** | 2894.5 t/s | 1183.26 t/s | 1114.94 t/s | 504.34 t/s |
| Same, tg128 | **160.1 t/s** | 155.2 t/s | 107.26 t/s | 98.10 t/s | 56.73 t/s |
| Qwen4 35B A3B UD-IQ1_M, all expert layers on the card, pp512 | **49.62 t/s** | 42.39 t/s | does not fit | does not fit | not run |
| Same, tg128 | 8.42 t/s | **9.92 t/s** | does not fit | does not fit | not run |
| Qwen4 35B A3B UD-IQ1_M, 14 layers of experts on the CPU, pp512 | not run | **15.33 t/s** | 12.05 t/s | 12.08 t/s | not run |
| Same, tg128 | not run | **8.45 t/s** | 5.32 t/s | 5.25 t/s | not run |
| Qwen4 35B A3B UD-IQ2_XXS, all expert layers on the card, pp512 | **56.01 t/s** | 49.64 t/s | not run | not run | not run |
| Same, tg128 | 8.22 t/s | **9.05 t/s** | not run | not run | not run |
| Qwen4 35B A3B UD-IQ3_XXS, 5 layers of experts on the CPU, pp512 | **27.11 t/s** | not run | not run | not run | not run |
| Same, tg128 | **13.96 t/s** | not run | not run | not run | not run |
| Geekbench 7.1.2 Metal, memory clock held high on the RX 6700 XT and PRO W7700 | **93373** ([540574](https://browser.geekbench.com/v7/gpu/540574)) | 90340 ([538681](https://browser.geekbench.com/v7/gpu/538681)); 87348 ([537987](https://browser.geekbench.com/v7/gpu/537987)) on Windfall 8fdbae0 | 25463 ([536374](https://browser.geekbench.com/v7/gpu/536374), Windfall cda0339); 23811 ([534961](https://browser.geekbench.com/v7/gpu/534961)) on 6746943 | 1951 ([534265](https://browser.geekbench.com/v7/gpu/534265)) | no score |
| Same, memory clock on automatic | **62663** ([540596](https://browser.geekbench.com/v7/gpu/540596)) | 48219 ([538563](https://browser.geekbench.com/v7/gpu/538563)) | – | – | – |
| VRAM read (`polaris-metal-test` read4, 144 groups) | **478–489 GB/s** | 381–384 GB/s | 243.7 GB/s | 244.4 GB/s | 98.7 GB/s |
| VRAM copy, read + written (copy4) | **413 GB/s** | 272–276 GB/s | 210.6 GB/s | 212.0 GB/s | 93.6 GB/s |
| Window drag, the card drawing the desktop at 1920x1080 (median of 5; PRO W7700: range of 5; RX 6700 XT: range of 9) | 230.4–234.7 moves/s | 231.3–239.9 moves/s | 228.5 moves/s | 230.7 moves/s | 230.8 moves/s |

- **Settings:** `-ngl 99 -lm none -fa on` with `GGML_METAL_MUL_MM_GCN=1`; `-r 2` for 3B, `-r 3` for 1B, `-fa 0 -r 1` for Qwen4. The RX 6700 XT had `GGML_METAL_MUL_MM_GCN=2`, about 10% faster than 1 for its prompts and the same for generation, and `-r 3` for 3B too. On the RX 460, Windfall bf3a2c6, and ed6dccc for the window drag.
- **RX 580, 3B, other settings:** without `-fa`, as in ai-benchmarks issue 58, pp512 and pp4096 are 409.89 and 201.02 t/s. At 110 W the table's four tests gave 377.20 / 191.60 / 54.45 / 174.28 t/s without `-fa`, and pp512 was 271.84 without the GCN kernel.
- **PRO W7700, settings:** as above, with `-r 3` for both Llama models and `-fa 0 -r 1 -lm mmap` for Qwen4. The fastest prompt kernel differs by model, as in the Astra: pp512 with the stock one, `GCN=1` and `GCN=2` is 1225.2, 1360.3 and 1245.2 at 3B, 3850.8, 3579.4 and 3130.1 at 1B. The table has `GCN=1` for 3B and the stock kernel for 1B. pp4096 + tg128 varied more than the rest (± 29.5).
- **PRO W7700, memory clock:** holding it high helps Geekbench, but not Llama (3B: 1324.9 at pp512, 109.7 at tg128), Qwen4 (IQ1_M: 8.03 at tg128) or the VRAM tests.
- **PRO W7700 against the same card in the Astra**, where the memory clock was held high: 3B pp512 is 2% slower on the Pi, tg128 15% and Geekbench Metal 20%; 1B pp512 is 5% slower and tg128 22%.
- **PRO W7700, Qwen4:** IQ1_M and IQ2_XXS generate more slowly than on the RX 6700 XT, and than the larger IQ3_XXS on the same card. Repeats gave nearly the same. IQ2_XXS is about six times as fast on newer Windfall (below). IQ3_XXS runs out of memory with 3 or 4 layers' experts on the CPU.
- **PRO W7700, output:** at temperature 0 the text matches the CPU's, over 64 tokens at 3B and a few words at 1B. Qwen4's was not compared.
- **PRO W7700, window drag:** 233.2–234.9 moves/s at 2560x1440 (range of 5). The longest gap was 41 ms at 1080p and 77 ms at 1440p, where gaps over 50 ms came only in the first 0.1 s of a run.
- **RX 6700 XT, the same day on Windfall 77df03e:** 3B 1143.8 / 790.4 / 109.3 / 643.2 t/s in the table's order, 1B 2889.1 and 163.6.
- **RX 6700 XT against the same card in the Astra:** 3B pp512 is 3% slower on the Pi, tg128 13% and Geekbench Metal 24%.
- **RX 6700 XT, a larger Qwen4:** UD-IQ3_XXS needs 13 layers' experts on the CPU, and then gives 3.51 (pp64) and 4.08 t/s (tg16).
- **RX 6700 XT, VRAM read:** with 576 and 2304 groups it varied between about 267 and 375 GB/s from run to run; the cause is unknown.
- **RX 6700 XT, window drag:** p99 gap 5.0–8.7 ms, longest 14.5 ms, at 32–33 W. Only 3 of the 9 runs started at a load below 3 (236.5–239.9 moves/s).
- **Window drag doesn't rank the cards:** all are at the display's 60 Hz. The Pi's own GPU does 237.9 moves/s, also at about 60 fps.
- **Geekbench Metal:** the RX 580's gain comes from Windfall PRs [48](https://github.com/geerlingguy/windfall/pull/48), [56](https://github.com/geerlingguy/windfall/pull/56) and [68](https://github.com/geerlingguy/windfall/pull/68), not from the power limit: without them it scored 1936 with no limit. In the RX 6700 XT's 87348 run its engine ran at about 2660 MHz under load, but sat at 500 MHz in more than half of the readings, waiting between tests. No validation errors on the RX 580. The RX 460 crashed on a Windfall bug that is now fixed, and hasn't been rerun.
- **Peaks, by the card's own sensor:** PRO W7700 150 W (140 W on average) and 96 °C at the hotspot in 3B, 54–58 W on average in Geekbench, 19–22 W with an idle desktop; RX 6700 XT 231 W in single readings and 96 °C at the hotspot in llama.cpp (2.5–2.65 GHz, at its power limit for most of it), 190 W in Qwen4 without reaching a limit, 159 W and 77 °C at the hotspot in Geekbench (mostly 106–115 W); RX 580 157 W and 69 °C in 3B (138 W on average), 104 W and 53 °C in Qwen4; at 110 W, 111 W and 70 °C (llama.cpp), 84 W and 59 °C (Geekbench); RX 460 51 W and 62 °C (llama.cpp).
- **Qwen4:** IQ1_M is much smaller than the Astra's Q4_K_M below, so the two don't compare directly.

#### PRO W7700 on the Pi 5 with matrix instructions

The same card on 2026-12-27 with [Windfall PR 237](https://github.com/geerlingguy/windfall/pull/237) (a839898), which uses RDNA3's matrix instructions for prompts and lets independent work overlap on the card. llama.cpp 0e66caddc with that PR's patch (82d133a) and `GGML_METAL_MUL_MM_WMMA=1` instead of `GGML_METAL_MUL_MM_GCN=1`. The 2026-12-24 column is from the table above. Tokens per second; the charts use the new column:

| Test | 2026-12-24 | 2026-12-27 |
|---|---|---|
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 1360.6 | **2153.90 ± 11.29** |
| Same, pp4096 | 916.3 | **1989.46 ± 15.51** |
| Same, tg128 | 109.8 | **115.58 ± 0.14** |
| Llama 3.2 1B Q8_0, pp512 | 3791.1 | **6429.85 ± 86.11** |
| Same, tg128 | 160.1 | **165.39 ± 0.09** |
| Qwen4 35B A3B UD-IQ2_XXS, all expert layers on the card, pp512 | 56.01 | **534.01 ± 48.18** |
| Same, tg128 on 2026-12-24, tg32 on 2026-12-27 | 8.22 | **50.83 ± 0.30** |

- **Settings:** `-ngl 99 -lm none -fa on -r 2` for both Llama models; `-ngl 99 -lm mmap -fa 0 -ot per_layer_token_embd=CPU -nopo 1 -r 3` for Qwen4; `GGML_METAL_BF16=1` for all. The memory clock was on automatic. The card also drew the desktop, unlike on 2026-12-24.
- **Prompts:** the matrix instructions do most of it. With the GCN kernel in the same round, 3B pp4096 is 926.64.
- **Qwen4:** the second of two runs; the first gave 526.30 and 47.73. One run before them was discarded (204.09 / 37.09), because the model is larger than the Pi's memory and the first run reads it from the drive. The gain has several sources: faster lookup tables and bfloat support ([PR 226](https://github.com/geerlingguy/windfall/pull/226)) had already brought 177.41 and 34.70, and without the matrix instructions the newest Windfall reads prompts at about 487.
- **The PRO W7700 in the Astra** hasn't run these kernels yet, so its results below are from before them.

Power at the wall with the PRO W7700 on the Pi 5, on 2026-12-24: the eGPU dock's outlet plus 9 W for the Pi, read off the outlet's graph to about ±1 W. The memory clock was on automatic unless noted:

| Test | Power |
|---|---|
| Idle, the Pi's own GPU drawing the desktop | about 38 W |
| Same, memory clock held high | 61–65 W |
| Llama 3.2 3B Instruct Q4_K_M | about 185 W |
| Qwen4 35B A3B UD-IQ1_M, pp512 / tg128 | about 112 / 89 W |
| Qwen4 35B A3B UD-IQ2_XXS, tg128 | about 99 W |
| Geekbench 7.1.2 Metal, highest reading | about 110 W; about 107 W with the memory clock held high |

The meter missed Llama 1B, the 3B repeat with the memory clock held high, IQ2_XXS's prompt test and all of IQ3_XXS.

Qwen4 35B A3B, UD-Q4_K_M (33 GiB, mixture of experts), on the card at 110 W before its repaste (`m15-17-20261222-024027`, Windfall b7d5fc9) and without a limit after it (`shared-1-20261222-133018`, Windfall 19ae058). The CPU runs are from `m15-17`. The card can't hold the model, so most experts stay in RAM:

| Where | pp512, 110 W | pp512, no limit | tg128, 110 W | tg128, no limit |
|---|---|---|---|---|
| CPU, 32 threads (`--repack 0`) | 5.0 | – | 8.3 | – |
| Card, all experts in RAM (`-ncmoe 99`) | 50.8 | 52.18 ± 0.68 | 12.7 | 12.99 ± 0.01 |
| Card, 7 layers of experts in VRAM (`-ncmoe 33`) | 55.6 | 56.74 ± 0.40 | 14.1 | 14.43 ± 0.03 |
| Same, prompt experts computed on the CPU (`-nopo 1 -t 24`): first run | **79.1** | 71.54 ± 0.59 | **14.6** | 13.95 ± 0.01 |
| The same settings again, after the other card runs | – | **81.17 ± 0.17** | – | 14.37 ± 0.00 |

Removing the limit gains little here. The two runs with `-nopo 1` differ by 13% at pp512, and the logs don't explain it: both started at 47–48 °C and peaked at 56 °C. The first was the first to load the model after the boot. The charts use the second.

Each layer's experts take about 550 MB; `-ncmoe 32` no longer fits. On the same 2048 tokens the card's perplexity is 3.254 and the CPU's 3.257 (`-ncmoe 99`, `--no-op-offload`). The CPU's prompt speed is held back by steps this llama.cpp runs on one thread.

### GPU: the RX 580 again, 2026-12-29

The same RX 580 back in the Astra with 128 CPUs, run `rx580-retest-2`, Windfall 2a0942b, no power limit, the desktop on the card and shown on the VGA. Tokens per second from `bench/llama/card-bench.sh`, memory clock on automatic, 3 repetitions:

| Test | 2026-12-22 | 2026-12-29 |
|---|---|---|
| Geekbench 7.1.2 Metal, memory clock held high | – | **49889** ([558371](https://browser.geekbench.com/v7/gpu/558371)) |
| Same, memory clock on automatic | 4682 ([533753](https://browser.geekbench.com/v7/gpu/533753), the clock setting wasn't noted) | **37221** ([558358](https://browser.geekbench.com/v7/gpu/558358)) |
| Llama 3.2 1B Q8_0, pp512, GCN / stock kernel | 1232.97 / 778.5 | **1236.53** / 788.28 |
| Same, tg128 | 121.48 / 122.1 | **126.41** / 126.57 |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 423.86 / 304.1 | **424.86** / 305.45 |
| Same, tg128 | 62.65 / 62.2 | **63.89** / 64.10 |

- **Geekbench:** one run each. The gain comes from Windfall's changes to shared buffers ([PR 48](https://github.com/geerlingguy/windfall/pull/48), [PR 56](https://github.com/geerlingguy/windfall/pull/56)) and those since; they weren't measured one by one here.
- **Output is right:** 24 greedy tokens match the CPU's with the GCN kernel for both models. 3B with the stock kernel differs partway and still reads well. The text step needs `-c 4096`, because the default context doesn't fit in 8 GB.
- **Heat:** at most 60 °C and 156 W, and the card never dropped off the bus.

### GPU: RX 6700 XT against RX 580

The RX 6700 XT (12 GB, RDNA2) in the Astra under macOS on 2026-12-23, run `bench-6700xt-20261223-0714` in `navi-si-28`'s boot, with the faster waits, shader compiler and 256-row prompt kernel of [Windfall PR 67](https://github.com/geerlingguy/windfall/pull/67). The engine clock is left to power management, with the profile for short bursts of compute that `gfx-init` sets ([Windfall PR 58](https://github.com/geerlingguy/windfall/pull/58)). The RX 580 column is the repasted card without a power limit (`m15-20`, `shared-1`), on an older plug-in without those changes. Tokens per second with the GCN prompt kernel (`GGML_METAL_MUL_MM_GCN=1` on the RX 580, `=2` on the RX 6700 XT), unless noted:

| Test | RX 580 8 GB | RX 6700 XT 12 GB | Gain |
|---|---|---|---|
| Llama 3.2 1B Q8_0, pp512 | 1232.97 ± 6.85 | **3056.45 ± 1.73** | 2.5× |
| Same, tg128 | 121.48 ± 0.29 | **195.07 ± 0.17** | 1.6× |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 423.86 ± 0.46 | **1179.51 ± 1.20** | 2.8× |
| Same, pp4096 | 203.80 ± 0.64 | **807.87 ± 1.21** | 4.0× |
| Same, tg128 | 62.65 ± 0.05 | **123.82 ± 0.08** | 2.0× |
| Same, pp4096 + tg128 | 187.69 ± 0.82 | **671.17 ± 0.22** | 3.6× |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33 -nopo 1 -t 24`, pp512 | 81.17 ± 0.17 | **123.49 ± 0.38** | 1.5× |
| Same, tg128 | 14.37 ± 0.00 | **18.60 ± 0.03** | 1.3× |
| VRAM copy, radeonsi (`si_probe.mac`, read + written), run `-0055` | 202.4 GB/s | **370.3 GB/s** | 1.8× |
| VRAM copy, Metal (`polaris-metal-test --system`), run `-0055` | 108.6 GB/s | **154.6 GB/s** | 1.4× |
| Geekbench 7.1.2 Metal, RX 580 on 2026-12-29 (see the note) | 49889 | **119074** | 2.4× |
| Desktop: window moves in 20 s (`move.js`), HDMI only | 5805 | 5532 | none, both at 60 Hz |

- **Settings:** the RX 580's flags and repetitions, llama.cpp 3e09b63, [bench/llama/card-bench.sh](../bench/llama/card-bench.sh). The RX 580's `si_probe.mac`, `polaris-metal-test` and `move.js` rows had its memory pinned. Runs started at 55 °C or less, not at 50 °C, because this card idles at 53–56 °C. Finder was in front, because TextEdit's blinking cursor makes the desktop redraw all the time.
- **Stock prompt kernel:** 3015.70 ± 3.54 at 1B pp512, 1% slower than the 256-row GCN one on this card, and 1046.25 ± 0.61 at 3B, 11% slower. Generation is the same with both.
- **Output is right:** 24 greedy tokens from 1B (both kernels) and 3B (GCN) match the CPU's. 3B with the stock kernel differs late in the sentence and still reads well. Qwen4's 48 tokens matched the CPU's at `-ncmoe 33` in the run of 2026-12-22.
- **Qwen4** has the second of two runs in the table, like the RX 580; the first gave 103.59 ± 0.22 and 18.16 ± 0.03. The CPU does most of the work there.
- **More of Qwen4 on the card:** 12 GB hold 15 of 40 layers' experts (`-ncmoe 25`; 24 fails to allocate). That gives 136.44 ± 0.44 at pp512 and 21.02 ± 0.02 at tg128.
- **Before the 256-row kernel** (`bench-6700xt-20261223-0348`, an earlier build with the faster waits, `GGML_METAL_MUL_MM_GCN=1`): pp512 2802.25 ± 5.32 at 1B and 1048.68 ± 1.89 at 3B, tg128 190.40 ± 1.15 and 121.04 ± 0.31, Qwen4 120.78 ± 0.20 and 18.11 ± 0.02. TextEdit was in front then.
- **Before the faster waits** (`bench-6700xt-20261223-0055`), prompts ran within 3% of `-0348`'s speed, and generation was slower: 177.11 ± 0.08 at 1B, 116.78 ± 0.15 at 3B, 14.14 ± 0.02 with Qwen4.
- **Before the burst profile** (`bench-6700xt-20261222-2233`, power management's defaults), the engine sat at its idle 500 MHz while Qwen4 generated: 104.70 ± 0.16 and 9.76 ± 0.14 at `-ncmoe 33`. The other llama.cpp numbers were within 1% of `-0055`'s.
- **Geekbench Metal:** the RX 580's 49889 is the [rerun of 2026-12-29](#gpu-the-rx-580-again-2026-12-29). Its first score, 4682, was from before [Windfall PR 48](https://github.com/geerlingguy/windfall/pull/48), when the plug-in hashed and copied every buffer an app shared with the card. This card then scored 6520 ([534963](https://browser.geekbench.com/v7/gpu/534963), `navi-si-17`) and 6438. With [PR 56](https://github.com/geerlingguy/windfall/pull/56) as well, which leaves results in the card's memory until the app reads them, it scores 119074 ([536071](https://browser.geekbench.com/v7/gpu/536071), one run, `navi-si-29`). In the same boot with PR 56's change switched off it scored 77619 ([536081](https://browser.geekbench.com/v7/gpu/536081)), close to the 78244 ([536036](https://browser.geekbench.com/v7/gpu/536036)) of `-0714`, which had PR 48 and PR 67 only. Another run in `-0714`'s boot gave 78426 ([535739](https://browser.geekbench.com/v7/gpu/535739)); the earlier build gave 76968 ([535426](https://browser.geekbench.com/v7/gpu/535426), `-0348`), and 69429 ([535451](https://browser.geekbench.com/v7/gpu/535451)) with the faster wait and command list paths switched off. With only PR 48's change switched off it falls to 9840 ([535481](https://browser.geekbench.com/v7/gpu/535481)): one run then read back 287 GiB and hashed 808 GiB. The RX 580 was held back the same way.
- **Against Geekbench's own numbers:** its [Metal chart](https://browser.geekbench.com/metal-benchmarks) lists 136,715 for the RX 6700 XT and 44,087 for the RX 580 (2026-12-22), and its [Mac chart](https://browser.geekbench.com/mac-benchmarks) 115,508 for a Mac mini M4 Pro with 20 GPU cores, 102,343 with 16 (2026-12-23), and for the Mac Studio 346,277 with an 80-core M5 Ultra, 333,774 with 64 cores, 247,422 with an 80-core M3 Ultra and 224,504 with 60 (2026-12-24). The same chart lists 238,939 for a Mac Studio with a 40-core M5 Max, 204,869 with a 40-core M4 Max, and 137,499 for a Mac mini with a 20-core M5 Pro, 89,215 with a 12-core M6 (2026-12-24). These are averages of uploaded results; the pages don't say which computers held the cards. No result here shows a validation error.
- **Window moves:** 5532 is from `bench-6700xt-20261222-2233`, with the picture on HDMI only. Copied to the VGA as well, as is the default now, it was 3280 in `-0055`.
- **Fixed since:** late in `-0055` the desktop slowed to about one frame per 0.8 s (33 moves in 20 s), after the renderer logged `ac_pectin: GTT is full`. The buffer that copies each frame back for the VGA had landed in VRAM and was reused for every frame after it. Windfall 014f549 fixes that (`navi-si-20`), and it didn't happen in `-0348` or `-0714`.
- **Peaks in the 3B run, by the card's own sensors:** 206 W, 76 °C, 100 °C at the hotspot. `windfall-amdgpu clocks` reports `held back by its limit: power (13)` there, at 98–100% in all samples but the first.

### GPU: Radeon PRO W7700 against RX 6700 XT

The PRO W7700 (16 GB, RDNA3) in the Astra under macOS on 2026-12-23, run `bench-w7700-20261223-1938` in the boot of `navi32-mac-5`, with Windfall 30a485f and power management's own limits. The RX 6700 XT column is from the table above, with its best prompt kernel (`GGML_METAL_MUL_MM_GCN=2`). Tokens per second, unless noted:

| Test | RX 6700 XT 12 GB | PRO W7700 16 GB |
|---|---|---|
| Llama 3.2 1B Q8_0, pp512 | 3056.45 ± 1.73 | **3999.64 ± 21.74** (stock kernel) |
| Same, tg128 | 195.07 ± 0.17 | **206.33 ± 1.08** |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 1179.51 ± 1.20 | **1382.88 ± 3.03** (`GCN=1`) |
| Same, tg128 | 123.82 ± 0.08 | **128.86 ± 0.05** |
| Same, pp4096 | 807.87 ± 1.21 | **927.30 ± 3.61** |
| Same, pp4096 + tg128 | 671.17 ± 0.22 | **752.07 ± 0.23** |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33 -nopo 1 -t 24`, pp512 | **123.49 ± 0.38** | 122.63 |
| Same, tg128 | **18.60 ± 0.03** | 15.92 |
| Same, as many experts on the card as fit, pp512 / tg128 | 136.44 / **21.02** (`-ncmoe 25`) | **142.81** / 19.28 (`-ncmoe 21`) |
| VRAM copy, radeonsi (read + written) | 370.3 GB/s | **407.6 GB/s** |
| VRAM copy, Metal, 256 MiB | 156.9 GB/s | **209.7 GB/s** |
| Multiply-add shader | 11,948–12,186 GFLOPS | **13,460–13,811 GFLOPS** |
| Geekbench 7.1.2 Metal | **119074** | 117190 |
| Desktop: window moves in 20 s (`move.js`), with the VGA copy | 4155 and 5677 | 3753 |

- **Prompt kernels:** which one is fastest differs by model on this card. pp512 with the stock one, `GCN=1` and `GCN=2`: 3999.64, 3709.13 and 3223.17 at 1B, 1213.47, 1350.81 and 1231.65 at 3B.
- **Output is right:** 1B matches the CPU's text with the stock kernel and `GCN=2`, 3B with `GCN=1` and `GCN=2`. 3B with the stock kernel differs late in the sentence and still reads well, as on the RX 6700 XT.
- **Qwen4** has the second of two runs; the first gave 100.79 and 15.58. `-ncmoe 20` and lower fail to allocate.
- **The 3B rows** are from a second boot, `navi32-mac-6-20261223-200851`, with the same Windfall.
- **Clocks:** the memory clock was held high in all these runs. Since Windfall PR 96 the card idles in a low-power mode instead: run `sudo ./windfall-amdgpu clocks --mclk-level max` before a benchmark to get the same settings.

### GPU: RX 9070 XT against Radeon PRO W7700

The PowerColor RX 9070 XT (16 GB, RDNA4) in the Astra under macOS on 2026-12-24, run `bench-9070xt-20261224` in the boot of `navi48-mac-4`, with Windfall 2c9fe30 and the card's own power limit. The PRO W7700 column is from the table above. Both cards had the memory clock held high. The last column is the same RX 9070 XT on 2026-12-28 (runs in the boot of `rx9070b-2`, Windfall 75aa7a6), when macOS had 128 CPUs instead of 64, both times with 256 GiB. Tokens per second, unless noted:

| Test | PRO W7700 16 GB | RX 9070 XT 16 GB | RX 9070 XT, 2026-12-28, 128 CPUs |
|---|---|---|---|
| Llama 3.2 1B Q8_0, pp512 (stock kernel) | 3999.64 ± 21.74 | **7426.87 ± 160.04** | 7539.11 ± 155.67 |
| Same, tg128 | 206.33 ± 1.08 | **273.86 ± 1.55** | 282.30 ± 1.31 |
| Llama 3.2 3B Instruct Q4_K_M, pp512 (`GCN=1`) | 1382.88 ± 3.03 | **2534.24 ± 2.15** | 2598.04 ± 2.41 |
| Same, tg128 | 128.86 ± 0.05 | **182.80 ± 1.31** | 190.36 ± 1.50 |
| Same, pp4096 | 927.30 ± 3.61 | **1874.93 ± 2.24** | 1907.33 ± 3.09 |
| Same, pp4096 + tg128 | 752.07 ± 0.23 | **1409.72 ± 2.96** | not run |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33 -nopo 1 -t 24`, pp512 | 122.63 | **126.59 ± 0.44** | 124.63 ± 0.36 |
| Same, tg128 | 15.92 | **18.47 ± 0.01** | 18.41 ± 0.02 |
| Same, as many experts on the card as fit, pp512 / tg128 | 142.81 / 19.28 (`-ncmoe 21`) | **153.72** / **23.12** (`-ncmoe 19`) | not run |
| VRAM copy, radeonsi (read + written) | 407.6 GB/s | **708.3 and 746.7 GB/s** | not run |
| VRAM copy, Metal, 256 MiB | 209.7 GB/s | **301.5 GB/s** | not run |
| Multiply-add shader | 13,460–13,811 GFLOPS | **24,900–25,274 GFLOPS** | not run |
| Geekbench 7.1.2 Metal | 117190 | **158304** (a second run gave 157811) | 161493 ([554977](https://browser.geekbench.com/v7/gpu/554977)); 160534 ([554995](https://browser.geekbench.com/v7/gpu/554995)) in a second run |
| Desktop: window moves in 20 s (`move.js`), with the VGA copy | 3753, later 5440 to 5741 | 5654 and 5908 | not run |

- **Prompt kernels:** pp512 with the stock one, `GCN=1` and `GCN=2`: 7426.87, 7162.57 and 6821.44 at 1B, 2226.70, 2537.45 and 2241.87 at 3B.
- **Output is right:** 24 tokens match the CPU's text for 1B with every kernel, and for 3B with `GCN=1` and `GCN=2`. 3B with the stock kernel differs late in the sentence and still reads well, as on the other cards. Qwen4's text was not compared.
- **Qwen4** has the second of two runs. `-ncmoe 18` stops with `GGML_ASSERT(buf_src) failed`, and 17 and 0 don't fit.
- **Clocks:** with the memory clock on automatic, 3B gives 2552.97 / 182.38 (pp512 / tg128) against 2538.44 / 182.07 with it held, and the Metal copy 254.6 instead of 301.5 GB/s. The desktop idles at 14 W on automatic and 42 W held. Geekbench ran only with it held.
- **Power:** up to 304 W, the card's own limit, and 88 °C at the hotspot in Llama; up to 150 W and 63 °C in Geekbench.
- **2026-12-28, settings:** llama.cpp 3e09b63 with the patch of Windfall 75aa7a6, 3 repetitions, one run for each number in the table. `-t 8` for both Llama models, as on 2026-12-24; Qwen4 Q4_K_M with that day's flags (`GCN=1`, `--repack 0 -lm none`).
- **CPU threads:** `llama-bench` starts 128 threads by default on 128 CPUs, which slows generation. 1B gives 7017.20 ± 163.33 (pp512), 5068.76 ± 27.73 (pp4096) and 196.21 ± 2.52 (tg128) then, against 7539.11, 5174.81 ± 6.10 and 282.30 with `-t 8`; 3B 2417.96 ± 1.35, 1881.05 ± 2.63 and 137.23 ± 3.64.
- **1B with `GCN=1`, 2026-12-28:** 7498.34 ± 145.81, 5187.60 ± 4.87 and 283.30 ± 1.82 with `-t 8`, so no clear difference to the stock kernel.
- **Qwen4 Q4_K_M with the stock kernel, 2026-12-28**, without `--repack 0 -lm none`: 111.96 ± 0.26, 112.56 ± 1.18 and 18.04 ± 0.01 (pp512, pp4096, tg128), then 133.11 ± 0.18, 128.66 ± 0.06 and 18.32 ± 0.00 in a second run.
- **Qwen4 35B A3B UD-IQ2_XXS, 2026-12-28:** all layers on the card, `GGML_METAL_BF16=1 -lm none -t 8`: 1431.69 ± 7.62 (pp512) and 88.89 ± 0.16 (tg128). With 128 threads 1394.93 ± 8.20 and 1384.20 ± 19.97 (pp512, two runs), 76.77 ± 1.20 (tg128). pp4096 runs out of VRAM.
- **Output, 2026-12-28:** as on 2026-12-24: 24 tokens match the CPU's for 1B with both kernels and for 3B with `GCN=1`; 3B with the stock kernel differs and reads well. Qwen4's text was not compared.
- **Power, 2026-12-28:** 303 W and up to 87 °C at the hotspot during 3B, up to 154 W and 62 °C in Geekbench.

### GPU: RX 9070 XT on 2026-12-31

The same card back in the Astra, runs in the boots of `rx9070c-2` and, for Qwen4 UD-IQ2_XXS and Godot, `rx9070c-3`: Windfall fa684fa5, llama.cpp 3e09b63 with its patch, 128 CPUs, 256 GiB, the memory clock held high. Tokens per second, unless noted. The older column is from the table above.

| Test | 2026-12-28 | 2026-12-31 |
|---|---:|---:|
| Geekbench 7.1.2 Metal | 161493 | **171612** ([565702](https://browser.geekbench.com/v7/gpu/565702)); 169355 ([565711](https://browser.geekbench.com/v7/gpu/565711)) |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 2598.04 | **2744.83 ± 32.82** |
| Same, pp4096 | 1907.33 | **2357.45 ± 2.31** |
| Same, tg128 | 190.36 | **211.77 ± 0.95** |
| Llama 3.2 1B Q8_0, pp512 | 7539.11 | 7391.02 ± 165.25 |
| Same, pp4096 | 5174.81 | **5313.97 ± 3.60** |
| Same, tg128 | 282.30 | **311.91 ± 1.94** |
| Qwen4 35B A3B UD-IQ2_XXS, pp512 / tg128 | 1431.69 / 88.89 | 1277.68 ± 7.75 / 91.66 ± 0.61 |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33`, pp512 / tg128 | 124.63 / 18.41 | 125.00 ± 0.29 / 18.74 ± 0.01 |
| Blender 4.2.0, Windfall's chart scene | not run | 1.83 s, 4195 samples per minute |
| 4K encoding, H.264 / HEVC | not run | 93.3 / 67.3 fps |
| 4K decoding, H.264 / HEVC | not run | 112.7 / 62.8 fps |
| vkQuake, LibreQuake's `demo1`, 1920x1080 full screen | not run | 278.3 fps (276.7) |
| Godot's third-person shooter demo, Windfall's `benchdraws.tscn`, 1280x720 window, FSR 2 | not run | 39.7 fps (39.5) |

- **Llama** ran with `-t 8`, `GGML_METAL_ADD_NORM=1` and `GGML_METAL_CHUNK=44`. Without the last two: 3B 2748.97, 2347.14 and 203.88, 1B 7392.10, 5278.51 and 294.65 (pp512, pp4096, tg128). 24 tokens of both match the CPU's text.
- **Qwen4:** the text of both was read this time and is sane. The older numbers may come from wrong weights ([Windfall issue 382](https://github.com/geerlingguy/windfall/issues/382)). UD-IQ2_XXS (`GGML_METAL_BF16=1 -lm none -t 8`) read prompts at only 436.80 in the first run after the restart, then at 1277.68 and 1275.60. UD-Q4_K_M's first run gave 104.74 and 18.29.
- **Blender** traces rays in the card's hardware. Its picture differs from the CPU's by 0.0227 of 255 on average.
- **vkQuake and Godot** can't be compared with the other cards' results on this page: those used the shareware game's 969-frame `demo1`, not LibreQuake's 2917 frames, and Godot's own level with MetalFX, with about 5,700 draws per frame instead of 1,300. vkQuake is our own build of 1.38 from this machine.
- **Godot with MetalFX**, the demo's default, later that day: 30.5 to 30.9 fps with the same renderer, and 39.5 to 40.5 fps with Windfall a745f3a (PRs 506 and 507), installed since `pr507-1`. One of our renderer's threads is the limit, not the card. A second desktop makes no difference. With FSR 2, the new renderer gets 45.5 fps (44.7), and the old one, run between them, 39.5.
- **Power and hotspot:** 303 W and 89 °C in Llama, 252 W and 72 °C in Blender, 155 W and 63 °C in Geekbench, 73 W and 59 °C in vkQuake, 61 W and 55 °C in the video tests, 57 W and 56 °C in Godot.

### GPU: GeForce RTX 3060 against RX 6700 XT

The first Nvidia card: a Dell RTX 3060 (12 GB) in the Astra under macOS on 2026-12-27, runs `nvidia-speed-10` and, for 4096 tokens and Qwen4, `nvidia-speed-11`, with the plug-in and the llama.cpp kernels of Windfall [PR 248](https://github.com/geerlingguy/windfall/pull/248) (`GGML_METAL_NVIDIA=1`), llama.cpp 3e09b63 and the clocks held high (`CLOCKS=max`). "Before" is `nvidia-llama-3` and, for Qwen4, `nvidia-llama-4`, with [PR 246](https://github.com/geerlingguy/windfall/pull/246), `GGML_METAL_MUL_MM_GCN=1` and the clocks left to the card's firmware. The RX 6700 XT column is from the tables above, with its best prompt kernel (`GCN=2`). The desktop was on the card too. Tokens per second, unless noted:

| Test | RX 6700 XT 12 GB | RTX 3060 12 GB | RTX 3060, before |
|---|---|---|---|
| Llama 3.2 1B Q8_0, pp512 | 3056.45 | **4460.29 ± 5.97** | 1648.71 |
| Same, tg128 | **195.07** | 170.74 ± 0.10 | 127.57 |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 1179.51 | **1706.31 ± 3.17** | 656.18 |
| Same, tg128 | **123.82** | 113.27 ± 0.28 | 59.25 |
| Same, pp4096 | 807.87 | **1471.36 ± 7.25** | 476.63 |
| Same, pp4096 + tg128 | not in this table | 994.69 ± 2.28 | 368.19 |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33 -nopo 1 -t 24`, pp512 | **123.49** | 100.66 ± 0.21 (one run) | 82.42 |
| Same, tg128 | **18.60** | 16.75 ± 0.03 (one run) | 16.04 |
| VRAM read, Metal | not in this table | 346–353 GB/s | the same |
| Geekbench 7.1.2 Metal | **119074** | 79398 (2026-12-28, below) | 56174 |

- **What helped:** loads that don't wait for each other, the card's matrix instruction for prompts and attention, kernels that read quantized rows in few large pieces, and dispatches that overlap.
- **Writing tokens is limited by the memory.** One 3B token reads 2.0 GB of weights, which takes 5.9 ms at the 340 GB/s that the largest matrix reaches. A token takes 8.8 ms. Small matrices are furthest from full speed.
- **Q8_0 needs its own group count:** llama.cpp counts its rows per threadgroup, those of Q4_K and Q6_K per SIMD-group. Until that was right, half the work went past the end of each matrix and the 1B wrote 105 tokens/s.
- **Output:** 48 tokens, chosen greedily, are the same as with stock llama.cpp for 1B and 3B. Qwen4's text was not compared.
- **Qwen4** needs a 6.3 GB block of the card's memory. It got one right after a boot, and not later with apps open.
- **Geekbench on 2026-12-28:** the first complete run gave 56,174 ([552692](https://browser.geekbench.com/v7/gpu/552692)), once Path Tracer no longer wrote past a buffer (Windfall [PR 259](https://github.com/geerlingguy/windfall/pull/259)). Cheaper addresses and loops and whole vectors gave 68,425 ([552897](https://browser.geekbench.com/v7/gpu/552897)); constant buffers in the card's cache and handlers that don't wait, 71,636 ([553213](https://browser.geekbench.com/v7/gpu/553213)) and 70,992 ([553225](https://browser.geekbench.com/v7/gpu/553225), runs `nvidia-part4-5` and `-6`); shorter loops, 74,222 ([553600](https://browser.geekbench.com/v7/gpu/553600), run `nvidia-part4-10`); more threads on each core at once, better instruction order and guarded loads in one piece, 79,398 ([554743](https://browser.geekbench.com/v7/gpu/554743), run `nvidia-speed-6-1`, Windfall [PR 301](https://github.com/geerlingguy/windfall/pull/301)).
- **llama.cpp with those plug-ins** (`nvidia-part4-5` and `-6`): 3B 1701 at pp512, 1464 at pp4096 and 113.8 at tg128; 1B 4239 and 174.6. In `nvidia-speed-6-1`, with the apps closed: 3B 1784, 1529 and 114.8; 1B 4543 and 174.0. The plug-in before it gave 3B 1725, 1465 and 113.4 the same way.

### GPU: RTX A2000 against RTX 3060

An RTX A2000 (12 GB, 70 W) in the Astra under macOS on 2026-12-29, run `rtxa2000-3`, with Windfall 2d62a9b, llama.cpp 3e09b63, the RTX 3060's patch and options (`GGML_METAL_NVIDIA=1`, `-t 8`) and the clocks held high. PCIe gen 4 x16, desktop on the card, apps closed. Both cards have the same chip (GA106). The RTX 3060's column has its best results, from the section above. Tokens per second, unless noted:

| Test | RTX A2000 12 GB | RTX 3060 12 GB |
|---|---|---|
| Llama 3.2 1B Q8_0, pp512 | 3183.37 ± 79.48 | **4543** |
| Same, tg128 | 151.20 ± 0.30 | **174.0** |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 1201.71 ± 5.54 | **1784** |
| Same, tg128 | 95.73 ± 0.28 | **114.8** |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33 -nopo 1 -t 24`, pp512 | 96.82 ± 0.35 (one run) | **100.66 ± 0.21** (one run) |
| Same, tg128 | 17.03 ± 0.59 (one run) | 16.75 ± 0.03 (one run) |
| Geekbench 7.1.2 Metal | 70070 ([558718](https://browser.geekbench.com/v7/gpu/558718)) | **79398** |
| vkQuake, `timedemo demo1`, 1920x1080 full screen | 117.2 fps (limit 120) | not run |
| Godot's third-person shooter demo, 1280x720 window | 15 fps (one run) | not run |
| 4K video, encode H.264 / HEVC | 79.9 / 71.9 fps | not run |
| 4K video, decode H.264 / HEVC | 89.8 / 132.9 fps | not run |

- **Runs:** Geekbench and Llama ran twice, the better run is in the table and the other was within 1%. Geekbench's other run: 69632 ([558707](https://browser.geekbench.com/v7/gpu/558707)).
- **Power:** the card's 70 W limit held it back in about half of the one-second readings during Llama and one in eight during Geekbench. Geekbench drew 33 W on average, and the highest temperature was 61 °C.
- **Qwen4 UD-IQ2_XXS** doesn't fit in the card's 12 GB.
- **Video:** the first 100 decoded pictures of each clip are the same as the CPU's. Encoding quality (PSNR) is 47.6 dB for H.264 and 48.3 dB for HEVC.

### GPU: RTX A4000 against RTX A2000

An RTX A4000 (16 GB, 140 W, GA104) in the Astra under macOS on 2026-12-29, run `rtxa4000-2`, the same day and with the same Windfall, llama.cpp, options and clocks as the RTX A2000 above. PCIe gen 4 x16, desktop on the card, apps closed. Tokens per second, unless noted:

| Test | RTX A4000 16 GB | RTX A2000 12 GB |
|---|---|---|
| Llama 3.2 1B Q8_0, pp512 | **6398.33 ± 17.58** | 3183.37 |
| Same, tg128 | **213.80 ± 0.17** | 151.20 |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | **2480.47 ± 10.92** | 1201.71 |
| Same, tg128 | **138.15 ± 0.20** | 95.73 |
| Qwen4 35B A3B UD-Q4_K_M, `-ncmoe 33 -nopo 1 -t 24`, pp512 | **121.38 ± 0.96** (2026-12-30; other run 104.65) | 96.82 |
| Same, tg128 | **18.69 ± 0.04** (other run 18.31) | 17.03 |
| Qwen4 35B A3B UD-IQ2_XXS, per-layer embeddings on the CPU, pp512 | **585.98 ± 5.34** (2026-12-30; other run 322.54) | doesn't fit |
| Same, tg128 | **45.51 ± 0.10** (other run 42.67) | doesn't fit |
| Geekbench 7.1.2 Metal | **109244** ([558872](https://browser.geekbench.com/v7/gpu/558872)) | 70070 |
| vkQuake, `timedemo demo1`, 1920x1080 full screen | 118.9 fps (limit 120) | 117.2 fps |
| Godot's third-person shooter demo, 1280x720 window | 16 fps | 15 fps |
| 4K video, encode H.264 / HEVC | 79.3 / 71.3 fps | 79.9 / 71.9 fps |
| 4K video, decode H.264 / HEVC | **98.2 / 144.7 fps** | 89.8 / 132.9 fps |

The RTX A4000's first Qwen4 results (102.32 / 18.14 and 669.89 / 49.77) came from a model that wrote only commas: the driver misread more than 4 GiB in one block of card memory. These are with [Windfall PR 379](https://github.com/geerlingguy/windfall/pull/379) and correct text (`qwen379-2`).

- **Runs:** Geekbench (the other: 108794, [558864](https://browser.geekbench.com/v7/gpu/558864)), Llama (the other within 1%) and vkQuake (118.7) ran twice, the better run is in the table.
- **Qwen4 UD-IQ2_XXS varies:** its prompts ran at only 337 to 443 tokens/s in the first run and through most of a later one. The cause isn't known.
- **Power:** the 140 W limit holds the card back in Llama and for about 5% of Geekbench, which drew 49 W on average. The highest temperature was 73 °C, in short runs. Three one-second samples in Geekbench named a hardware heat slowdown at 63 to 64 °C; it didn't come back.
- **vkQuake** used about a third of the card, so it says nothing about the card's limit.
- **Video:** the first 100 decoded pictures of each clip are the same as the CPU's.

### GPU: RTX PRO 6000 Blackwell Max-Q against RX 9070 XT

An Nvidia RTX PRO 6000 Blackwell Max-Q (96 GB) in the Astra under macOS on 2026-12-29, run `rtxpro6000-mac-1`, with the plug-in of Windfall 1099b6b ([PR 284](https://github.com/geerlingguy/windfall/pull/284)) and llama.cpp 3e09b63 (`-ngl 99 -t 8 -r 3`, `GGML_METAL_NVIDIA=1`, `GGML_METAL_MUL_MM_GCN=1`, `GGML_METAL_SIMDGROUP_REDUCTION=1`, `GGML_METAL_SIMDGROUP_MM=1`, `GGML_METAL_NO_RESIDENCY=1`). PCIe gen 4 x16, desktop drawn by the CPU. The RX 9070 XT's column is from its own runs of 2026-12-28, with its own kernels and settings. Tokens per second, unless noted:

| Test | RX 9070 XT 16 GB | RTX PRO 6000 Max-Q 96 GB | Same, `--clocks max` |
|---|---|---|---|
| Llama 3.2 1B Q8_0, pp512 | 7539.11 | **19045.32 ± 133.70** | 19195.97 ± 83.40 |
| Same, tg128 | 282.30 | **319.12 ± 1.76** | 320.42 ± 0.93 |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 2598.04 | **7985.57 ± 23.36** | 7999.64 ± 5.99 |
| Same, tg128 | 190.36 | **257.96 ± 0.74** | 257.14 ± 0.59 |
| Same, pp4096 | not in this table | 5328.56 ± 5.89 | 5290.06 ± 0.61 |
| VRAM read, Metal | not in this table | 1667–1689 GB/s | 1667–1684 GB/s |
| VRAM copy, Metal (read + write) | not in this table | 1552 GB/s | 1548 GB/s |
| 32-bit multiply-adds, Metal | not in this table | 55.1–55.3 trillion/s | 55.1 trillion/s |

**Later the same day**, with Windfall 02a0061's llama.cpp patch, the plug-in of b9d9ead, `GGML_METAL_CHUNK=44`, `GGML_METAL_ADD_NORM=1` and the desktop drawn by the card (`-r 5`, clocks on automatic):

| Test | First run | Now |
|---|---|---|
| Llama 3.2 1B Q8_0, pp512 (`GGML_METAL_NVIDIA_AHEAD=4`) | 19045.32 ± 133.70 | **19733.93 ± 61.56** |
| Same, tg128 | 319.12 ± 1.76 | **451.03 ± 0.28** |
| Llama 3.2 3B Instruct Q4_K_M, pp512 | 7985.57 ± 23.36 | **8081.63 ± 17.07** |
| Same, tg128 | 257.96 ± 0.74 | **345.81 ± 0.42** |
| Same, pp4096 (`-r 2`) | 5328.56 ± 5.89 | 5338.65 ± 12.75 |
| Same, tg1024 (`-r 2`) | not measured | 327.33 ± 0.38 |
| Geekbench 7.1.2 Metal | not run | 258655 ([555765](https://browser.geekbench.com/v7/gpu/555765)), **262208** with `--clocks max` ([555798](https://browser.geekbench.com/v7/gpu/555798)); RX 9070 XT 161493 |

**Larger models**, same day, run `rtxpro6000-mac-24`, clocks on automatic, desktop drawn by the card. Settings as in the second table plus `GGML_METAL_BF16=1` (`-ngl 99 -t 8 -r 3`; for Qwen4 also `-lm mmap -fa 0 -ot per_layer_token_embd=CPU -nopo 1`). All layers and experts are on the card; Qwen4's per-layer embedding table (11 GiB) stays in RAM. Tokens per second:

| Model | pp512 | tg128 | Model and buffers on the card |
|---|---:|---:|---:|
| Llama 3.1 70B Instruct Q4_K_M (4096 tokens of context) | **439.85 ± 2.58** | **29.54 ± 0.20** | 40.9 GiB |
| Qwen4 35B A3B UD-Q4_K_M | **2014.29 ± 5.79** | **84.30 ± 0.25** | 22.3 GiB |
| Qwen4 35B A3B UD-IQ2_XXS | **2030.70 ± 9.21** | **84.24 ± 0.14** | 12.0 GiB |

- **`GGML_METAL_BF16=1` matters for Qwen4.** Without it llama.cpp keeps the model's bfloat16 matrices on the CPU and changes sides 46 times per token: 242.23 and 45.58 t/s for Q4_K_M.
- **The 70B is limited by power:** 300 W on average, at the card's limit, while it writes and while it reads. The clock falls from about 2300 to 1650 MHz, and the temperature reached 78 °C. Qwen4 draws about 165 W, and both sizes write equally fast, so there the CPU is the likely limit.
- **Output:** 48 greedy tokens start like the CPU's and then differ, the 70B's after 2 words ("Arm-based" instead of "Arm") and Qwen4's after 12. All read well. With stock kernels and only `-ngl 99`, Qwen4 stops after 60 s at `failed to wait for event`, with and without `GGML_METAL_BF16=1` and with `--no-op-offload`: Windfall's Metal compute device didn't signal shared events (`rtxpro6000-mac-25`). With Windfall dd8e55e it runs, at 31.29 ± 0.03 t/s for prompts and 5.95 for writing (`rtxpro6000-mac-27`).

Without `GGML_METAL_ADD_NORM` the 3B model writes 329.4–329.6 (`-r 3`): joining each layer's sum with the norm after it saves 56 dispatches per token. Both models' answers are the same with and without it. The notes below are about the first run.

- **Holding the clocks high changes little here**, unlike on the RTX 3060.
- **After idling, the first reads are slow.** From performance state P8, `windfall-metal-test --perf` reads 43 GB/s in its first test and 1713–1734 GB/s in the next one (2 of 2 runs). Awake, both tests give the same speed. The memory clock was not read, so it is the likely cause, not a measured one.
- **Writing tokens is not limited by the memory yet:** a 3B token reads 2.0 GB, about 1.2 ms at the measured speed, and takes 3.9 ms.
- **Output:** 48 tokens, chosen greedily, are the same in 3 of 3 runs on the card, with stock kernels too, and differ from the CPU's near the end.
- **Power** (the card's own reading, 2026-12-29, limit 300 W, without the desktop): 20 W idle, 241–248 W while the 3B model writes, 285 W on average and 293 W at the highest while it reads prompts. The temperature rose from 41 to 64 °C, and nothing held the clocks down.
- **vkQuake** (`timedemo demo1`, no vsync, `-device 1`, `--clocks max`, Windfall acf5b32): 58.4 and 59.1 fps at 1920x1080 full screen, 51.1 in a window (59.3 with Windfall 55ddba2). 640x360 isn't faster: without vsync the game asks for two drawables, and macOS gives back one of them per refresh of the 60 Hz monitor. With three it runs at 117.6 to 119.1 fps (run `rtxpro6000-mac-25`, Windfall eca9d5f, clocks on automatic, with a test shim), where the same limit is 120. Windfall dd8e55e does this itself: 118.0, 119.0 and 119.1 fps with the unchanged game, and 117.4 in a window (`rtxpro6000-mac-27`). With frames that go through the CPU instead of staying on the card: 32.6 fps.
- **Godot's third-person shooter demo**, 1280x720 window, no vsync, Windfall c463b25: 16.1 fps, and 16.4 with ef6c1e2, with the card about 20% busy at 98 W. It draws about 5,700 times a frame, and Godot's own main thread and the renderer's are both busy nearly all the time. Windfall eca9d5f, `WINDFALL_APP_LATER=1` and fewer Godot workers don't change it.
- **OBS**, recording 1080p60 H.264 on the card with the desktop drawn by it: 2.8 to 6.7% of frames were late (up to 15.5% in the first recording after a restart), against 43% with the CPU drawing the desktop.
- **4K video** with ffmpeg 8.0.4 through VideoToolbox, frames per second, with Windfall's [`video-bench.sh`](https://github.com/geerlingguy/windfall/blob/master/docs/charts/video-bench.sh), Windfall 0afa55f and `--clocks max` (run `rtxpro6000-mac-17`). The Altra's CPU ran in Linux, because its macOS ffmpeg has no x264 or x265 (preset `medium`). The first 100 decoded pictures are the same as the CPU's. Encoding quality (PSNR) is 47.69 dB for H.264 and 48.17 dB for HEVC, at 14.0 and 14.6 Mbit/s. A 10-bit HEVC clip decodes at 94, or 115 without the copy back to the CPU, with all 300 pictures the same.

| 3840x2160 | RTX PRO 6000 Max-Q | Altra CPU, 128 cores |
|---|---:|---:|
| Encode H.264 | 86.4 | 69.1 |
| Encode HEVC | 93.2 | 19.5 |
| Decode H.264 | 125.3 | 390.1 |
| Decode HEVC | 170.4 | 178.9 |

### GPU: the same RX 9070 XT on an M4 Mac mini

Geekbench 7.1.2 Metal on a stock M4 Mac mini (32 GB, macOS 27.2.1) with the card in a USB4 dock, through Windfall, on 2026-12-27. The second of two runs each; the first gave [225212](https://browser.geekbench.com/v7/gpu/548256) and [54667](https://browser.geekbench.com/v7/gpu/548248). The card's memory clock was held high in the mini and in the Altra.

| Workload | Mini, RX 9070 XT | Altra, RX 9070 XT | Mini, M4's own GPU |
|---|---:|---:|---:|
| **Score** | **225756** ([548261](https://browser.geekbench.com/v7/gpu/548261)) | 158304 ([540763](https://browser.geekbench.com/v7/gpu/540763)) | 55821 ([548253](https://browser.geekbench.com/v7/gpu/548253)) |
| Background Blur | 133964 | 67329 | 95145 |
| Face Tracking | 219997 | 114063 | 133987 |
| Super Resolution | 338366 | 144176 | 235756 |
| Horizon Detection | 202602 | 200999 | 45205 |
| Photo Filter | 280200 | 219418 | 47367 |
| Video Filter | 234604 | 152731 | 45441 |
| RAW | 285609 | 232801 | 43873 |
| Feature Matching | 235001 | 207302 | 45744 |
| Path Tracer | 152186 | 96097 | 33933 |
| Particle Physics | 244363 | 232186 | 43319 |
| Fluid Simulation | 234176 | 194829 | 19006 |

- **The card did the work.** Background Blur, Face Tracking and Super Resolution, the machine learning tests, are about twice as fast as in the Altra, and macOS can give such work to the M4's Neural Engine. A third run (224786, [548355](https://browser.geekbench.com/v7/gpu/548355)) recorded that: the Neural Engine did nothing, the M4's GPU used 0.05 W at most, Geekbench used about half a CPU core, and the card was busy in every test. Why those three gain most isn't known; the M4's faster CPU is a guess.
- **The driver doesn't report work as done early.** A test with known answers, over output filled with junk first, found every value right as soon as the driver said it was done, and the times it reports match a clock.

### llama.cpp on the M4 Mac mini, on the RX 9070 XT and on its own GPU

`llama-bench` on the same mini, 2026-12-28, llama.cpp 3e09b63 with Windfall's patch. The card ran through Windfall 63c0f52 (its compute path is master's at 798fde2). Tokens per second. Two runs of 3 repetitions each; the table has the one with the faster pp512:

| Test | RX 9070 XT in the dock | M4's own GPU (10 cores) | Times |
|---|---:|---:|---:|
| Llama 3.2 1B Q8_0, pp512 | 7535.85 | 1670.58 | 4.5 |
| Same, pp4096 | 5188.74 | 1431.73 | 3.6 |
| Same, tg128 | 300.51 | 71.94 | 4.2 |
| Llama 3.2 3B Q4_K_M, pp512 | 2584.13 | 555.12 | 4.7 |
| Same, pp4096 | 1903.28 | 487.12 | 3.9 |
| Same, tg128 | 199.39 | 45.92 | 4.3 |
| Qwen4 35B A3B UD-IQ2_XXS, pp512 | 1352.87 | 369.05 | 3.7 |
| Same, pp4096 | 1256.87 | 318.02 | 4.0 |
| Same, tg128 | 97.20 | 31.92 | 3.0 |

- **Settings:** `-ngl 99 -p 512,4096 -n 128 -r 3`. On the card also `WINDFALL_DEFAULT_DEVICE=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_NO_RESIDENCY=1 GGML_METAL_MUL_MM_GCN=1`, the memory clock held high, and for Qwen4 `GGML_METAL_BF16=1` and `-lm none`. None of these on the M4.
- **Runs agree:** the other run is within 1.4%, except for Qwen4 on the card, where the first run was slower and uneven (1239.05 ± 149.54 at pp512). On the M4, the 3B lost about 7% when it ran straight after Qwen4, so its two runs here each followed 10 minutes of rest.
- **Heat:** the card's hot spot was at 89 °C at the end of a 3B run, and its board drew up to 303 W.
- **Qwen4** ran with `-ngl 99` and no layers' experts on the CPU. This version (23.4 GB) is much smaller and less accurate than the Astra's UD-Q4_K_M.

### The PRO W7700 in the same M4 Mac mini

Measured on 2026-12-28 in the same dock, through a local build of Windfall (`53e87c4`: master `fe2e5fa` with PRs 278 and 279).

| Test | PRO W7700 in the dock | RX 9070 XT in the dock | M4's own GPU (10 cores) |
|---|---:|---:|---:|
| Geekbench 7.1.2 Metal | 157198 ([554371](https://browser.geekbench.com/v7/gpu/554371)) | 225756 | 55821 |
| Llama 3.2 1B Q8_0, pp512 | 7724.05 | 7535.85 | 1670.58 |
| Same, tg128 | 238.72 | 300.51 | 71.94 |
| Llama 3.2 3B Q4_K_M, pp512 | 2268.07 | 2584.13 | 555.12 |
| Same, tg128 | 147.64 | 199.39 | 45.92 |
| Godot's third-person shooter demo, 1280x720 window (fps) | 66 | 79 | 100 |

- **Geekbench:** the memory clock was held high. A second run gave 156849 ([554375](https://browser.geekbench.com/v7/gpu/554375)). Both logs name the PRO W7700, and it was up to 76% busy.
- **llama.cpp:** 3e09b63 with Windfall's patch, `-ngl 99 -p 512 -n 128 -r 5`, and on the card `WINDFALL_DEFAULT_DEVICE=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_NO_RESIDENCY=1 GGML_METAL_MUL_MM_WMMA=1`. The table has the average of two runs, which agree within 1%, with the memory clock on automatic. A third run, after the 3D tests, was about 2% slower (3B 2232.18 and 145.50, 1B 7569.94 and 235.47); holding the memory clock high gained nothing after that.
- **30 minutes of Godot**, full screen on the card's own monitor at 1280x720: 67.3 fps on average, with no slowdown over time. At most 107 W and 90 °C at the hot spot; the card's limits are 150 W and 105 °C.
- **vkQuake**, full screen there with vsync: 59.5 fps.
- **Not run:** pp4096 and Qwen4.

### The RX 6700 XT in the same M4 Mac mini

Measured on 2026-12-28 in the same dock, through Windfall `a98ef73`. A short test, without a long run.

| Test | RX 6700 XT in the dock | PRO W7700 in the dock | RX 9070 XT in the dock | M4's own GPU (10 cores) |
|---|---:|---:|---:|---:|
| Geekbench 7.1.2 Metal | 137433 ([554414](https://browser.geekbench.com/v7/gpu/554414)) | 157198 | 225756 | 55821 |
| Llama 3.2 1B Q8_0, pp512 | 3060.16 | 7724.05 | 7535.85 | 1670.58 |
| Same, tg128 | 202.12 | 238.72 | 300.51 | 71.94 |
| Llama 3.2 3B Q4_K_M, pp512 | 1180.13 | 2268.07 | 2584.13 | 555.12 |
| Same, tg128 | 127.66 | 147.64 | 199.39 | 45.92 |
| Godot's third-person shooter demo, 1280x720 window (fps) | 69 | 66 | 79 | 100 |

- **Geekbench:** the memory clock was held high. A second run gave 137397 ([554419](https://browser.geekbench.com/v7/gpu/554419)). Both results name the RX 6700 XT, and it was up to 99% busy.
- **llama.cpp:** 3e09b63 with Windfall's patch, `-ngl 99 -p 512 -n 128 -r 5`, and on the card `WINDFALL_DEFAULT_DEVICE=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_NO_RESIDENCY=1 GGML_METAL_MUL_MM_GCN=2`. The table has the average of two runs, which agree within 2%, with the memory clock on automatic. `GCN=1` was slower at pp512 (3B 1072.99, 1B 2908.55), and so was llama.cpp's own kernel (1053.49 and 3009.81). Text generation is the same with all three.
- **Godot:** by turns with the M4, which reached 97 fps that day. Windfall logged "VRAM is full" in each run on the card and put some buffers in the Mac's memory; the cause isn't known yet.
- **Power and heat:** 15 to 16 W idle, at most 240 W and 87 °C at the hot spot.
- **Not run:** pp4096, Qwen4 and vkQuake. The card's own monitor isn't supported on a Mac yet.

| Geekbench 7.1.2 Metal, score per workload | Run 1 | Run 2 |
|---|---:|---:|
| Background Blur | 103157 | 103084 |
| Face Tracking | 188608 | 188579 |
| Super Resolution | 170318 | 170538 |
| Horizon Detection | 137214 | 137248 |
| Photo Filter | 148733 | 148746 |
| Video Filter | 115415 | 115236 |
| RAW | 176109 | 176139 |
| Feature Matching | 154035 | 153992 |
| Path Tracer | 74696 | 74603 |
| Particle Physics | 142110 | 142113 |
| Fluid Simulation | 146992 | 146874 |

### The RX 580 in the same M4 Mac mini

Measured on 2026-12-28 in the same dock, through Windfall [PR 288](https://github.com/geerlingguy/windfall/pull/288), which lets a Polaris card start on a stock Mac. A short test, without a long run.

| Test | RX 580 in the dock | RX 6700 XT in the dock | M4's own GPU (10 cores) |
|---|---:|---:|---:|
| Geekbench 7.1.2 Metal | 45841 ([554503](https://browser.geekbench.com/v7/gpu/554503)) | 137433 | 55821 |
| Llama 3.2 1B Q8_0, pp512 | 1268.82 | 3060.16 | 1670.58 |
| Same, tg128 | 126.00 | 202.12 | 71.94 |
| Llama 3.2 3B Q4_K_M, pp512 | 424.05 | 1180.13 | 555.12 |
| Same, tg128 | 64.07 | 127.66 | 45.92 |

- **Card:** Sapphire, 8 GB, 1002:67df revision e7, PCIe 3.0 x4. Its VBIOS allows at most 1200 MHz for the engine.
- **Geekbench:** the memory clock was on automatic, because an RX 580 dropped off the bus in the Pi 5's dock with it held high. The other cards' was held high. A first run gave 45734 ([554500](https://browser.geekbench.com/v7/gpu/554500)).
- **llama.cpp:** the same build and settings as for the RX 6700 XT, with `GGML_METAL_MUL_MM_GCN=1`. The table has the average of two runs, which agree within 1%. llama.cpp's own kernel was slower at pp512 (3B 305.97, 1B 795.13). Text generation is the same with both.
- **Textures:** 35 of 159 Metal checks failed at first, all with textures, because nothing had set the card's tiling tables. With amdgpu's values, written by hand, all pass. Geekbench ran after that, llama.cpp before; it uses no textures. `gfx-init` now writes them itself: after a fresh start the same day, all checks passed.
- **Power and heat:** 35 to 36 W idle, at most 156 W and 64 °C.
- **Not run:** 3D, which needs a recording of the card from Linux, the card's own monitor, pp4096 and Qwen4.

| Geekbench 7.1.2 Metal, score per workload | Run 1 | Run 2 |
|---|---:|---:|
| Background Blur | 35361 | 35364 |
| Face Tracking | 83698 | 83820 |
| Super Resolution | 108020 | 108317 |
| Horizon Detection | 56252 | 56329 |
| Photo Filter | 33268 | 33281 |
| Video Filter | 43945 | 43802 |
| RAW | 71190 | 71225 |
| Feature Matching | 47706 | 46708 |
| Path Tracer | 16916 | 17649 |
| Particle Physics | 35231 | 35246 |
| Fluid Simulation | 34403 | 34432 |

### The RX 460 in the same M4 Mac mini

Measured on 2026-12-28 in the same dock, through Windfall [PR 300](https://github.com/geerlingguy/windfall/pull/300), which lets a Polaris 11 card start on a stock Mac. A short test, without a long run.

| Test | RX 460 in the dock | RX 580 in the dock | M4's own GPU (10 cores) |
|---|---:|---:|---:|
| Geekbench 7.1.2 Metal | 23329 ([554783](https://browser.geekbench.com/v7/gpu/554783)) | 45841 | 55821 |
| Llama 3.2 1B Q8_0, pp512 | 545.01 | 1268.82 | 1670.58 |
| Same, tg128 | 62.12 | 126.00 | 71.94 |
| Llama 3.2 3B Q4_K_M, pp512 | 202.38 | 424.05 | 555.12 |
| Same, tg128 | 30.94 | 64.07 | 45.92 |

- **Card:** 4 GB, 14 compute units, 1002:67ef revision cf, subsystem 1682:9460, PCIe 3.0 x4. Its VBIOS allows at most 1220 MHz for the engine and 50 W.
- **Geekbench:** the table's run had the memory clock held high (1750 MHz); the RX 580's was on automatic. On automatic the RX 460 gave 16000 ([554774](https://browser.geekbench.com/v7/gpu/554774)), with the memory at 300 MHz in 21 of 35 readings.
- **llama.cpp:** the same settings as for the RX 580, with `GGML_METAL_MUL_MM_GCN=1`, but the memory clock held high. The table has the average of two runs, which agree within 1%. On automatic, prompts are slower (3B 161.53, 1B 423.88), because the memory stays at 300 MHz for most of the 3B prompt; text generation is the same. llama.cpp's own kernel, tried only on automatic, was slower still at pp512 (3B 126.59, 1B 321.64). 200 tokens from the 3B model match the M4's.
- **Metal checks:** 158 passed, none failed, 3 skipped.
- **Power and heat:** 6.5 to 9 W idle, at most 50 W and 61 °C. In llama.cpp the power limit keeps the engine at 1117 to 1179 MHz.
- **Not run:** 3D, which needs a recording of the card from Linux, the card's own monitor, pp4096 and Qwen4.

| Geekbench 7.1.2 Metal, score per workload | Memory clock held high | On automatic |
|---|---:|---:|
| Background Blur | 23385 | 18181 |
| Face Tracking | 41110 | 29403 |
| Super Resolution | 57173 | 54588 |
| Horizon Detection | 29087 | 14966 |
| Photo Filter | 31347 | 11455 |
| Video Filter | 20838 | 9958 |
| RAW | 29035 | 13598 |
| Feature Matching | 20076 | 19868 |
| Path Tracer | 8048 | 5613 |
| Particle Physics | 14937 | 15281 |
| Fluid Simulation | 15222 | 15239 |

### The RTX 3060 in the same M4 Mac mini

Measured on 2026-12-28 in the same dock with the 12 GB card that was in the Astra, through Windfall [PR 306](https://github.com/geerlingguy/windfall/pull/306), which starts an Nvidia card on a stock Mac. A short test, without a long run.

| Test | RTX 3060 in the dock | RTX 3060 in the Altra | M4's own GPU (10 cores) |
|---|---:|---:|---:|
| Geekbench 7.1.2 Metal | 88869 ([554923](https://browser.geekbench.com/v7/gpu/554923)) | 79398 | 55821 |
| Llama 3.2 1B Q8_0, pp512 | 4562 | 4543 | 1670.58 |
| Same, tg128 | 174.2 | 174.0 | 71.94 |
| Llama 3.2 3B Q4_K_M, pp512 | 1800 | 1784 | 555.12 |
| Same, tg128 | 117.2 | 114.8 | 45.92 |

- **Card:** Dell, `10de:2503`, PCIe 4.0 x4. The CPU reaches 204 MiB of its memory over the dock. Clocks held high (`windfall-mac start --clocks max`).
- **Geekbench:** a second run gave 88845 ([554931](https://browser.geekbench.com/v7/gpu/554931)). The Altra's score is from before Windfall had scratch memory for Nvidia cards ([PR 305](https://github.com/geerlingguy/windfall/pull/305)), so the difference isn't only the computer's.
- **llama.cpp:** 3e09b63 with Windfall's patch and `GGML_METAL_NVIDIA=1`, the faster of two rounds, which agree within 1%, before PR 305 was merged in. With it, one round of 3B gave 1785 and 117.0. 100 tokens from both models match the M4's.
- **Metal checks:** 164 passed, none failed, 1 skipped (AMD's matrix instruction).
- **3D**, on 2026-12-29 with [Windfall PR 309](https://github.com/geerlingguy/windfall/pull/309) (7b65d70), clocks at maximum, no vsync, in a window: vkQuake's `demo1` at 85.9 fps at 1920x1080 and 53.1 fps at 2560x1440, and Godot's third-person shooter demo at 1280x720 at 27.1, 27.2 and 30.2 fps. The first two Godot runs still compiled shaders. The RX 6700 XT had 69 fps in Godot.
- **Not run:** sleep, a long run, pp4096 and Qwen4. No power or temperature readings.

### Charts

[charts/index.html](charts/index.html) draws one bar chart per benchmark from these tables and published results for other machines (M4 Max, MacBook Neo, HPL from [top500-benchmark](https://github.com/geerlingguy/top500-benchmark), `llama-bench` from [ai-benchmarks](https://github.com/geerlingguy/ai-benchmarks)), each with its source. Its "Download PNG" buttons save 3840×2160 images in the style of sbc-reviews' charts. "Download all PNGs" saves every chart in one zip file.

Logs are in `logs/` on the harness machine (not committed). JetKVM screenshots of each run (before, during, after) are not committed.

## Notes

- **Cinebench multi-thread scales with cores.** At 64 CPUs one pass of the scene takes 106 s; at 32 it took 199 s, 1.87 times as long. A 32-CPU score wasn't kept: we stopped that run to spend the time on 64.
- **Cinebench single-thread is one pass of the same scene on one core:** 1844 s (30.7 min) here, for 205.85. That's 1.25 times the Pi 5's 165, close to the ratio of their clocks (3.0 GHz against the Pi's stock 2.4).
- **A window drawing during a run costs a little.** With Activity Monitor's CPU History open (64 graphs updating), Cinebench scored 11163 (`bench-cb-cpux64-20261220-1106`), with passes of 107–108 s. With it closed: 11298, passes of 106 s. The table uses the run with nothing open.
- **Geekbench uploads.** Geekbench Browser drops results from pre-release hardware and answers with ID 0 ("Pre-Release Hardware Blocked"). Three things say "pre-release" here, and all three are changed: `hw.engineering_sample` (1 unless the kernel boots with `-engineering_sample_hide_status`, which `pack_altra.py` now always passes), `effective-production-status-ap` in `/chosen` (0 in the Apple VM device tree; `sysinfo_altra.cpp` sets 1) and the primary network interface (Geekbench hashes its MAC address into the result's ID; `sysinfo_altra.cpp` marks en0). With only the last two, results still came back as ID 0 (boot 86). With all three, both runs on boot 87 were kept: https://browser.geekbench.com/v7/cpu/1141284 from the GUI (1005 / 23452) and https://browser.geekbench.com/v7/cpu/1141333 from the command line (1007 / 23633, the table's). Boot 86's run, not kept, scored 1007 / 23492 (`bench-gb7-cpu64-20261220-1246`). The 32-CPU result was not kept; its scores come from the log.
- **Geekbench Metal needed four things from Windfall** before it gave a valid score: heaps, linked visible functions (`MTLLinkedFunctions`, [PR 29](https://github.com/geerlingguy/windfall/pull/29)), overlapping buffers in a shared heap, and MPS's convolution kernel compiled right ([PR 30](https://github.com/geerlingguy/windfall/pull/30)). The first run to finish scored 406 at 110 W with three invalid workloads (`tex580-5`), so that score doesn't count. The valid run peaked at 57 °C and 154 W (`shared-1`). Textures ([PR 24](https://github.com/geerlingguy/windfall/pull/24)) didn't stop it: it failed the same way with and without them (`tex580-2`). Whether a workload uses them wasn't checked. Several Metal devices are present and their order changes between boots, so pick the card by name. The RX 460 hasn't been rerun on the Altra.
- **Cinebench draws a blank window.** It picks the RX 460's Metal device for its UI, which can't make textures from an IOSurface. The render is CPU-only, so the score is not affected. ROADMAP has drawing its window as a goal.

## How to run

Downloads: Geekbench from `https://geekbench-cdn.b-cdn.net/Geekbench-7.1.2-Mac.zip` (unpack with `ditto -x -k`), Cinebench from `https://mx-app-blob-prod.maxon.net/mx-package-production/website/macos/maxon/cinebench/Cinebench2026_macOS.dmg`.

Wait until the load average is near 1, and run one test at a time. Both must run in the logged-in user's GUI session: started from a plain ssh shell, Cinebench never starts rendering.

```bash
# As root on macOS; 501 is the desktop user.
launchctl asuser 501 sudo -H -u astra "$HOME/bench/gb7/Geekbench 7.app/Contents/Resources/geekbench7" --cpu
launchctl asuser 501 sudo -u astra hdiutil attach -nobrowse -readonly ~astra/bench/Cinebench2026_macOS.dmg
launchctl asuser 501 sudo -H -u astra /Volumes/Cinebench/Cinebench.app/Contents/MacOS/benchmark g_CinebenchCpuXTest=true  # or g_CinebenchCpu1Test=true
grep -a "CB " LOG
```

llama.cpp, with Windfall's `metal/llama.cpp/ggml-metal-device.patch` applied and `mul_mm_gcn.metal` copied in ([README](../README.md)), as root on macOS. For the CPU rows: `-ngl 0 -dev none -t 32`. [bench/llama/cool-bench.sh](../bench/llama/cool-bench.sh) runs the whole table and waits for the card to cool.

```bash
/usr/local/malum-gpu/polaris/windfall-amdgpu clocks --mclk-level max   # optional: hold memory at its top clock until the next boot
GGML_METAL_DEVICE_NAME="RX 580" GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_NO_RESIDENCY=1 \
GGML_METAL_MUL_MM_GCN=1 \
  ./build/bin/llama-bench -m MODEL.gguf -ngl 99 -p 512 -n 128 -t 8 -r 3
```

Memory and disk tools: `bench/io/build.sh OUT` builds `OUT/linux/{disk,mem}` and `OUT/macos/{disk,mem}` (cross-built here like `bench/hpl`; sign them with `codesign -s - -f` on the Mac). Check the device first: `disk-suite.sh` writes over it.

```bash
for t in 1 2 4 8 16 32 48 64; do ./mem $t 1024 10; done
diskutil info disk0 | grep "Media Name"   # KXG60ZNV1T02 TOSHIBA; disk0s7 is "bench"
./disk-suite.sh ./disk /dev/rdisk0s7      # Linux: /dev/nvme0n1p7, the Toshiba by serial
```

Run Cinebench from its read-only disk image, and detach and attach the image again before each run. The EL1 shim turns pointer-authentication instructions into NOPs in the page cache ([KERNEL.md](KERNEL.md)), so after one run the cached `crashhandler.module.xlib` no longer matches its signature. Cinebench checks this at start-up and stops with "The following libraries seem to be broken. Please make sure the Digicert root certificate is installed". A copy of the app on the data volume fails the same way.
