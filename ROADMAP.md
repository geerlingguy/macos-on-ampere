# Roadmap

Each milestone lands as one or more PRs. A milestone is done when its acceptance criterion is met on the Astra and the serial log is linked from [docs/BRINGUP-LOG.md](docs/BRINGUP-LOG.md).

## Where we are (2026-12-30)

M0 to M20 are done, except M15's last speedup for prompts (M12 became [Upstream](#upstream-to-project-malum-and-pectin-was-m12)). macOS runs on all 128 cores. These cards draw the desktop and apps' windows on their own outputs, and run llama.cpp and Geekbench 7 Metal: RX 580, RX 6700 XT (RDNA2), Radeon PRO W7700 (RDNA3), RX 9070 XT (RDNA4), RTX 3060, RTX A2000, RTX A4000 and RTX PRO 6000 Blackwell.

- **In progress:** what is left for the [Nvidia cards](#m21--nvidia-bring-up-rtx-3060), and [cards in a dock on a stock Mac](#an-amd-or-nvidia-card-in-a-dock-on-a-stock-mac).
- **Next, at low priority:** the desktop extended across [several monitors](#gpu-after-m13).
- **Open:** a checksum of large copies over the [25 Gb/s SFP28 ports](#the-boards-own-network-ports), the [RX 6700 XT's retest](#gpu-after-m13), and [SwiftUI previews and TextEdit's pause](#apps).
- **For later:** [sending changes upstream](#upstream-to-project-malum-and-pectin-was-m12).

## M0 — Harness

- [x] Answer the Phase 0 questions in [docs/HARDWARE.md](docs/HARDWARE.md) (console port, baud, UEFI on SOL).
- [x] `astra-console-log` captures a full UEFI + Linux boot.
- [x] `astra-power cycle` + `astra-wait-linux` recovers to Linux unattended.

**Done when:** three consecutive unattended capture → cycle → recover runs succeed.

## M1 — EFI inventory

- [x] `MalumAmpere.efi` (gnu-efi) boots via `efibootmgr --bootnext` and prints to SOL: MADT (MPIDRs, GICD/GICR/ITS), SPCR (UART), MCFG (ECAM segments), GOP mode + framebuffer, UEFI memory map, `CNTFRQ_EL0`, `ID_AA64MMFR0_EL1`, `MIDR_EL1`, current EL.
- [x] Output saved as `docs/inventory/astra.txt`.

**Done when:** inventory captured and HARDWARE.md open questions answered.

## M2 — EL2 handoff

- [x] Altra target for Malum's EL2 stub and packer, kept in [malum/](malum/README.md): the stub takes its UART/entry/boot_args addresses from the loader instead of Pi constants; Pi output unchanged.
- [x] Loader allocates kernel/TrustCache/DT/boot_args from the memory map, `ExitBootServices()`, enters the stub at EL2.
- [x] Kernel patch for the Altra target: raise XNU's physical address limit from 40 to 48 bits ([docs/KERNEL.md](docs/KERNEL.md)).

**Done when:** EL2 stub banner and register dump on SOL.

## M3 — XNU early boot

- [x] Apple DT with the board's GICv3, UART, timer frequency and one contiguous DRAM range, checked against ACPI by the loader; 1 CPU.
- [x] XNU prints its early log on SOL with `cpus=1`.

**Done when:** XNU waits for a root device. This kernel prints `Waiting on <dict ...>` rather than "waiting for root device". Met with one CPU (`m3-platform1-20261216-203247`, `m3-root-wait2-20261216-204122`).

## M4 — Single-user shell ⭐

One CPU is enough up to M5. More CPUs come in M6, before the milestones that need them.

- [x] Restore ramdisk boots (`-s`, `--with-ramdisk`).

**Done when:** interactive `root#` on SOL; `uname -a` and `sysctl hw.ncpu` captured in the log. Met on one CPU (`m4-ramdisk1-20261216-205332`, `m4-shell2-20261216-205942`).

## M5 — NVMe root

- [x] NVMe driver (vma2 has none), starting from Malum's. It reads the drive's ECAM space directly, without `pcie,vmapple1`.
- [x] Polled, read-only I/O. Interrupts (INTx or ITS) and writes come in M7.
- [x] APFS image on the dedicated NVMe (`harness/astra-install` picks it by serial).

**Done when:** single-user boot from NVMe APFS root. Met with Apple's Base System (`m5-root2-20261216-213320`, `m5-root3-20261216-214310`).

## M6 — Scale CPUs and RAM

- [x] Unique CPU IDs for XNU: it uses `MPIDR_EL1[15:0]`, which repeats on Altra ([docs/KERNEL.md](docs/KERNEL.md)).
- [x] EL2 stub support for more CPUs: a stack and startup path for each, and interrupts between them.
- [x] `cpus` 1 → 4 → 8 → 16 → 32. The kernel's CPU table holds at most 32 ([docs/KERNEL.md](docs/KERNEL.md)); going further needs larger per-CPU arrays.
- [x] More RAM: 500 GiB works (`--ram=500`). Nearly all of it is one 508 GiB range, so one range is enough.

**Done when:** highest stable CPU count documented with logs. Met with 32, the kernel's limit (`m6-smp32-plain-20261216-235630`, `m6-ram500-steps-20261217-010015`).

## M7 — Multi-user

- [x] NVMe writes.
- [x] The full macOS system volume with its Cryptex, Preboot and Data volumes.
- [x] Emulated SIMD instructions (FJCVTZS, SHA-3) must use the thread's saved registers, not the live ones; add FRINT32Z/FRINT64Z. Done in the shim's `--altra` build, checked on macOS with `malum/tests/el0_simd_probe.c` (`m7-simd1`).
- [x] launchd to login; `AppleUSBXHCIPCI` on real xHCI, starting from Malum's `docs/APPLE-USB-STACK.md`; USB Ethernet; sshd.
- [x] Check what assumes Apple's 24 MHz timebase: ours is 25 MHz and firmware sets it. Nothing does: user space gets 40/1, and macOS time keeps pace with an outside clock ([docs/HARDWARE.md](docs/HARDWARE.md)).

**Done when:** `ssh root@astra-macos` works after an unattended boot. Met (`m7-ssh1-20261217-043338`); the open items above remain.

## M8 — Desktop

- [x] Boot framebuffer from GOP (ASPEED VGA) in `boot_args`. `astra-pack --screen` puts the console on it ([screenshot](docs/images/vga-console.png)).
- [x] WindowServer, Finder and Dock on the VGA, drawn on the CPU by Malum's Metal plug-in (`astra-pack --desktop`). It recognizes WindowServer's shaders by name and size and guesses the rest, so windows and menus land in the wrong place and old pixels stay.
- [x] Draw correctly: run WindowServer's own shaders with Malum's Metal-over-Gallium daemon, on Gallium **llvmpipe** (multithreaded software rasterizer) instead of V3D ([malum/altra-gpu](malum/altra-gpu/README.md)).
- [x] USB keyboard and mouse.
- [x] Screenshots of the Astra's VGA: `harness/astra-screenshot`, from the BMC's remote screen. A GL.iNet Comet Pro (PiKVM API, through a VGA-to-HDMI converter) would also do.

**Done when:** Finder and Dock visible on the Astra's VGA, screenshot in the bring-up log. Met (`desktop7-20261217-070244`); windows, toolbars and glass are drawn right since `gpu12-20261217-145516`.

## M9 — Metal for apps

Apps get no Metal device today. macOS 27's CoreImage has no other way to draw, so Finder's folder and document icons are blank.

- [x] Let many processes use the renderer, sandboxed ones included, without one app's fault reaching another or WindowServer.
- [x] Give apps real Metal libraries and functions: precompiled ones, and those CoreImage stitches together at run time. [pectin](https://github.com/Cosmo/pectin) (MIT) has both.
- [x] Render, compute, blit and read-back for apps, with the result where the CPU sees it.
- [x] Report only the features that work, as pectin does, so apps don't pick missing ones.

**Done when:** Finder shows its folder and document icons, and a CoreImage filter run by an app returns the right pixels.

## M10 — Generalize

- [x] Remove what is specific to this machine where possible: the macOS drive's model and serial, PCIe addresses, the memory map, and GIC, UART and SMMU addresses. Read them from ACPI and UEFI at boot, or from one per-machine config file.
- [x] Keep the drive safety checks: the macOS drive is still chosen explicitly, never guessed.
- [x] List what another Ampere system needs, and what stays Altra-specific.

**Done when:** no machine-specific address or serial is compiled in, and the Astra still passes its earlier acceptance checks. Met: values come from `machines/astra.conf` ([docs/HARDWARE.md](docs/HARDWARE.md#another-ampere-system-m10)), and the desktop came up (`m10-gen2-20261218-012407`).

## M11 — More than 32 cores (after the desktop)

The goal is at least 33 active cores, one more than the largest Apple Silicon chip we know of (M3 Ultra, 32). Research is capped at 4 hours; then pick one of two paths, or record why neither works:

1. Expose more than 32 cores to XNU.
2. Keep macOS on 32 and have the other 96 do useful work for it.

- [x] ~~Check whether Apple has published XNU source matching 26B131, and whether it builds for this platform with a higher `MAX_CPUS`.~~ It hasn't (newest is `xnu-12377.121.6`); patching the binary worked instead.
- [x] Find the next limit. CPU sets are 64-bit masks, so one set ends at 64; pmap's copy windows, which ran out at 48, are rearranged to fit 64 ([docs/KERNEL.md](docs/KERNEL.md#beyond-32-m11)).
- [x] ~~Try our own XNU build with Apple's closed kexts and our patches redone.~~ No matching source; not needed.
- [x] Patch Apple's kernel: move the 32-entry CPU table and every other per-CPU array, and review the bounds checks. Done with the 26B131 Kernel Debug Kit's symbols: 64 CPUs pass the M6 memory test (`m11-m6-64`).
- [ ] ~~Path 2: find a creative way for the other 96 cores to serve macOS, such as running the app renderers there, and measure the gain.~~ Dropped: path 1 met the goal.
- [x] Experiment: more than 64, with a second processor set ([#132](https://github.com/geerlingguy/macos-on-ampere/pull/132), [KERNEL.md](docs/KERNEL.md)). 96 and 126 CPUs boot, and the desktop runs on 126 (`cores126-desk-20261224-020401`). The limit is 127, and we stop at 126. HPL with OpenBLAS gets 1,394 Gflops against 1,018 on 64 at N = 80000, and 1,518 at N = 160000 ([HPL.md](docs/HPL.md)). Work inside the kernel gets slower, so 64 stayed the default until all 128 worked.
- [x] A verified HPL run that fills the RAM, N = 232000 on 126 CPUs: 1,658.2 Gflops, PASSED (`cores126-ram500c-desk-20261224-084355`).
- [x] All 128: the kernel's ticket locks changed to count past 127 ([#150](https://github.com/geerlingguy/macos-on-ampere/pull/150)). The desktop runs on 128, and 128 checksum jobs, a 200 GiB memory test and 20 minutes of mixed load pass (`c128-128-20261225-031635`).
- [ ] All cores are the default. Still open above 64: sleep, most apps and more than about 2 hours of uptime are untested, and first touches of new memory are slow (3.1 to 3.3 GB/s with 126 threads, 7 to 10 with 64).

**Done when:** `sysctl hw.activecpu` prints 33 or more and the M6 tests pass, or macOS measurably uses the other 96 cores. Met with 64 (`m11-m6-64-20261218-095935`; 48 in `m11-m6-48-20261218-090339`).

## M13 — GPU acceleration (after the software-rendered desktop works)

The owner is bringing up the RX 460 on a Pi 5 in a pectin fork ([pectin#13](https://github.com/Cosmo/pectin/issues/13)): PCIe, video BIOS and ATOM tables so far. Start from that work instead of repeating it.

- [x] Pick a PCIe GPU with an open Linux driver, and confirm it initializes on the Astra under Linux first. Likely candidate: an older AMD card, because Mesa can compile its shaders from NIR, which Malum's Metal shader path already produces. Available AMD cards (owner): RX 460 4GB, RX 550 2GB, RX 580, RX 6700 XT, RX 7600, RX 7900 XT, Pro W7700, RX 9070 XT, AI Pro R9700, and the much older HD 5450, HD 7470 and R5 230. Start with the RX 460 (owner's choice).
- [x] macOS lists the card: `ioreg` (`display@1`) and System Information's PCI list (Slot-1, Gen3 x8), from a read-only copy of its config space on the emulated PCI bridge (`malum-kext/gpu_pci_altra.cpp`). No driver yet, and nothing reaches the card.
- [x] macOS drives the card: pectin's accelerator (`malum-kext/polaris_accel.cpp`) under the nub, and `pectin-amdgpu` (`malum/altra-gpu/pectin/amdgpu`) posts it with its AtomBIOS tables, loads its firmware through the SMU and starts the GFX ring. Its ring and compute shader tests pass, then the kernel owns the ring. System Information shows "AMD Radeon RX 460 Graphics" with 4 GB. Bus mastering stays off: the GPU reaches only its VRAM.
- [x] A Metal kernel compiled by pectin's AIR→ACO path runs through the accelerator as a normal user (`client-run`, uid 501): pectin's fill kernel passes all its checks.
- [x] Metal compute on the card: pectin's `PectinPolaris` Metal device, built without Apple's SDK. A program that loads the bundle runs blits and compute kernels from Metal source on the RX 460 (`polaris-metal-test`, all checks).
- [x] Metal lists the card: `MTLCopyAllDevices` returns the `PectinPolaris` device (`MetalPluginName` on the accelerator, an arm64e slice, the bundle's CDHashes trusted), never the default device, so WindowServer and VGA stay on Malum's.
- [x] Check licenses before reading or porting code: Mesa and much of `amdgpu` are MIT, but Linux code under GPL-2.0-only is off limits ([LICENSING.md](LICENSING.md)). GPU firmware is downloaded, never committed. pectin is MIT; its AtomBIOS interpreter adapts amdgpu's MIT `atom.c`, and its power management builds amdgpu's MIT powerplay sources, fetched at build time.
- [x] Kernel side: PCIe BARs, memory and command submission (`polaris_accel.cpp`: VRAM and host-memory heaps, the GFX ring owned by the kernel, fences polled). User side: radeonsi for WindowServer (`malum_gpud.macsi`) and pectin's `PectinPolaris` Metal device for apps. Interrupts moved to future work: no PCIe interrupt reaches XNU yet (HARDWARE.md question 8).
- [x] Report only the Metal features that work, as pectin does, so apps don't pick missing ones: `PectinPolaris` is headless and removable, answers only `MTLGPUFamilyCommon1` and NO to every feature set, ray tracing, function pointers, dynamic libraries and 32-bit float filtering.
- [x] Step 1, on Linux: Mesa's radeonsi under the existing daemon, in place of llvmpipe (`malum/altra-gpu/build.sh WORKDIR si`). It replays a recorded desktop session on the RX 460: 1236 frames, 68,943 draws, none refused, median frame 7.5 ms (llvmpipe 10.6 ms), p95 8.6 ms (26.9 ms). The Dock, menu bar, wallpaper and widgets match llvmpipe.
- [x] Safari's toolbar glass (parked, then not reached): the backdrop kernel (`backdrop_capture_compute_tile_lph`, 32×32 threads) is right for six dispatches, then the seventh (present 348 of `m12-safari1-dock`) writes garbage and causes amdgpu VM faults at addresses outside every buffer. Its input matches llvmpipe. ACO gives it 64 VGPRs and spills (1 KB of scratch per wave), and only some data reaches the spilling branch. Ruled out: unzeroed textures, texture releases, LDS size, out-of-bounds image access (now guarded), ACO's IR and register-allocation validators. Closed 2026-12-20: on macOS 27 with radeonsi, Core Animation draws Safari's and Control Center's glass with the `variable_blur_*` kernels, and the backdrop kernel was not compiled once in 1283 kernel compiles of the radeonsi renderer since Dec 19. Boot 89's recording (Safari scrolled under its toolbar) replays the same on radeonsi and llvmpipe (22 texels differ, `m13-tiles-20261220-201114`).
- [x] Step 2, on macOS: the same driver without Linux's amdgpu. A kext that hands the card's BARs and memory to the daemon, and a winsys for radeonsi built on it, using pectin's firmware loading and ring setup.
  - [x] radeonsi runs on macOS over pectin's accelerator (`ac_pectin_drm.c`): `si_probe.mac` clears and copies buffers and textures on the card and checks them from the CPU, all passing, and copies VRAM at 80-90 GB/s (Linux 92). DCC and 2D tiling are off for now: both go wrong on macOS but not on Linux.
  - [x] Fast readback: the loader keeps 256 MiB below 4 GiB free for the GPU, which reaches it through the MC's AGP aperture with bus mastering on; radeonsi's GTT lives there. CPU readback runs at 10-14 GB/s, up from 78 MB/s.
  - [x] The daemon on radeonsi under WindowServer: the desktop draws on the card from boot (`astra-polaris boot`), blurred materials included (Control Center, widgets, Dock, Safari's toolbar; `m13-kextload-20261220-200112`). The earlier hangs and wild writes were the tile tables, PCIe No Snoop and stray accesses outside the apertures, all fixed.
- [x] Step 3a: display output from the card. The frame WindowServer already draws, scanned out through pectin's ATOM mode set: the kext's VGA copy thread also writes it to the card (`pectin-amdgpu mirror`).
- [x] Step 3b, moved to future work: a real display driver for the card's outputs (EDID, mode list, hotplug, the card as WindowServer's own display). Today the kext page-flips WindowServer's frames on the card's HDMI and drives its hardware cursor, after pectin's ATOM mode set.
- [x] Smooth 60 fps (owner's priority after PR #45): GPU direct to HDMI already presents at 57 fps, with about 5% of frames taking two refreshes. Every frame on time at 1080p60, from the card's own vertical blank; Safari scrolling smooth; everything drawn right (Dock folder icons, glass, text), checked over HDMI with JetKVM captures. Done as far as the owner wanted (pinned 2026-12-20 after PR #51): Safari presents every 16.7–16.9 ms (59–60/s), window moves 57–58/s, everything drawn right on HDMI.
- [x] Review [Snapintosh](https://github.com/Snapintosh/Snapintosh), which has its own Metal driver and shader compiler for Adreno. It mixes licenses, GPL-2.0-only included, so check each file's license first. Done: [GPUS.md](docs/GPUS.md#prior-art-snapintosh-reviewed-2026-12-20). The lead for the parked glass bug is to answer NO to the Apple families, so Core Animation draws blurs with fragment pipelines instead of imageblock kernels.

**Done when:** WindowServer draws the desktop on the GPU, faster than the CPU renderer on the same scene. Met: the RX 460 draws the desktop from boot and scans it out on HDMI; the same scripted window move runs at 57–58 frames/s against llvmpipe's 30 (`m13-pace3-20261219-145627`, `m13-accept1-20261219-183050`), and Safari presents at 59–60/s (`m13-direct-20261220-081754`). Last checked on master in `m13-kextload-20261220-200112` and `m13-tiles-20261220-201114`.

## M14 — RX 580 (done 2026-12-21)

The owner's 8 GB RX 580 (Polaris 20, `1002:67df`) moves from the Pi 5 rig into the Astra in place of the RX 460. [docs/GPUS.md](docs/GPUS.md) lists the cards this should cover.

- [x] Before the swap: record the RX 460's numbers to beat in [docs/METRICS.md](docs/METRICS.md): GPU direct present times, `si_probe` VRAM copy, `polaris-metal-test` fill and copy, the move test, and llama.cpp.
- [x] Swap, then under Linux: `astra-machine` (new IDs and BARs), `astra-polaris record`, `build`, `astra-pack`. Answer [HARDWARE.md](docs/HARDWARE.md) question 10: does the firmware give the card an 8 GiB VRAM BAR that matches Linux's?
- [x] macOS: `start` (watch the memory clock: on the Pi the RX 580 dropped off the bus with memory held high), radeonsi checks, the desktop on radeonsi, GPU direct HDMI.
- [x] Expected gains over the RX 460, each measured: 36 CUs against 14 (about 2.5× compute), 256-bit memory against 128 (about 2× bandwidth: 256 GB/s against 112), 8 GB VRAM against 4. If a number doesn't move, find what holds it back (copies, pacing, clocks) before calling it the card's limit. Measured: 2.3-2.8× in llama.cpp and 2.4-2.5× in VRAM copies; the desktop was already at 60 Hz ([BENCHMARKS.md](docs/BENCHMARKS.md#gpu-rx-580-against-rx-460)).
- [x] Add the RX 580 to the tested table in docs/GPUS.md, with its run names.

**Done when:** the RX 580 runs everything the RX 460 does on the Astra, METRICS.md shows its gains side by side, and the Metal driver builds for both hosts from one tree. Met, with everything GPU built from Windfall (`m14-580-24-20261221-181640`, `m14-580-27-20261221-191054`).

## M15 — llama.cpp on the GPU (on the RX 580, after M14)

llama.cpp runs on the RX 580 through Metal (`PectinPolaris`). On Llama 3.2 3B Q4_K_M, without a power limit, it generates at 63 t/s against the Altra's 29 (32 cores, tg64) and reads prompts at 424 against 377 (pp512, `m15-20-20261222-111912`). Before the owner repasted the card it dropped off the PCIe bus on long prompts unless limited to 110 W, where it reaches 53 and 370. On the 1B model the CPU still leads at prompts, 1440 against 1307 without the limit ([BENCHMARKS.md](docs/BENCHMARKS.md#gpu-rx-580-against-rx-460)).

- [x] Llama 3.2 3B Instruct Q4_K_M, the model the owner ran on the Pi in [ai-benchmarks](https://github.com/geerlingguy/ai-benchmarks): `llama-bench` on the RX 580 against the Astra's CPU and the Pi's numbers (`m15-12-20261222-003919`, `m15-17-20261222-024027`).
- [x] Find why the RX 580 fell off the PCIe bus in runs with 4096-token prompts: sustained load above about 120 W. Without a limit 3 of 3 runs dropped it, whatever the fan or memory clock; at 110 W it stayed (`m15-13` to `m15-18`).
- [x] Find what is weak: cooling (the owner's theory), the card or its power supply. After the repaste, `bench/llama/drop-test.sh` finished 2 of 2 times without the limit, and the card heats up more slowly at the same power (`m15-20`). That points to cooling, but two runs don't prove it.
- [x] Remove the 110 W limit from macOS's `boot.env` (the owner's decision, 2026-12-22), then rerun 1B and Qwen4 without it: the card stayed on the bus, and both models run at about the same speed as before (`shared-1-20261222-133018`). If the card drops again, the limit goes back.
- [x] Confirm what caused `test-backend-ops`' rare "sentinel mismatch": stale reads from the card's HDP cache; a second read is right. Windfall invalidates it now (`m15-11`, `m15-16`).
- [x] A variant of Qwen4's mixture-of-experts model with about 3B active parameters (A3B): Qwen4 35B A3B, UD-Q4_K_M, with 33 of 40 layers' experts in RAM: pp512 79.1 t/s and tg128 14.6, against the CPU's 5.0 and 8.3 (`m15-17-20261222-024027`).
- [x] Port the pectin fork's llama.cpp work: polling the fence instead of 1 ms sleeps, readback over several cores, `newBufferWithBytesNoCopy` without hashing every token, memory held at its top clock level. Most was in Windfall already; the polling never switched on for the RX 6700 XT. Waiting on a word in host memory instead gives 7 to 11% more tokens/s, and 30% on Qwen4 35B (`navi-si-24`, `navi-si-25`).
- [ ] Profile per kernel (`WINDFALL_PROFILE=gpu`) and fix the slowest. Done for generation on the RX 6700 XT: the matrix-vector kernels read about 320 of the memory's 384 GB/s. Left: the matrix kernels for prompts, 83% of the time there. Grouped threadgroup memory reads and 256-row tiles made those 10 to 12% faster (`navi-si-28`). They now run into the card's power limit, so more needs fewer reads per multiply-add.

**Done when:** both models run on the RX 580 with the same output as the CPU, and the table in METRICS.md shows the GPU and CPU side by side.

## M16 — Windfall on the RX 460 (done 2026-12-21; before the RX 580)

[Windfall](https://github.com/geerlingguy/windfall) is the owner's one Polaris driver for Pectin (Pi 5) and Malum (the Altra), merged from both sides' GPU work. The plan is its [MALUM-HANDOFF.md](https://github.com/geerlingguy/windfall/blob/master/docs/MALUM-HANDOFF.md). Do the RX 460 on Windfall first, so a later RX 580 failure is the card's, not the merge's. Report anything that breaks to the Windfall repo instead of patching a copy here.

- [x] Windfall as a submodule at `malum/windfall`.
- [x] Kernel: the kext builds `windfall/kernel/windfall_accel.cpp` with `hosts/malum/windfall_host_impl.hpp` in place of `polaris_accel.*`. `gpu_pci_altra.cpp` calls `windfall::publish()`, and the renderer's cursor and flips call `windfall::`. Check the draft glue (log prefix, nothing machine-specific compiled in). The Pi 5 kext stays byte-identical. Done: the glue was right as drafted; `atom_bios.cpp` stays out of the Altra kext (pectin-amdgpu posts the card).
- [x] User space from Windfall: `amdgpu/build.sh malum` (pectin-amdgpu), `aco/build.sh`, `metal/build-zig.sh` and `radeonsi/`, through `astra-polaris build`. Windfall branch `malum-converter-name`: the Metal build takes our `build_altra_metal.py`, and `metal/sdk/` gained the declarations the newer `device.m` needs.
- [x] Acceptance on the Astra, as for M13: `astra-pack --macos --desktop`, `astra-cycle`, `astra-polaris install` and `start` (gfx-init prints the memory clock pin), `si_probe.mac`, the `MALUM_GPU_SCANOUT=16` desktop on HDMI, move.js at 57–58 fps, `client-run fill.paco`, `polaris-metal-test`, and llama.cpp no slower than on M13. Passed on `windfall2`, `windfall4` and `windfall5`: move.js 5529–5715 moves in 20 s (M13 5716), `si_probe.mac` 84–89 GB/s, llama.cpp tg64 43.8 t/s against M13's 7.9 (same text as the CPU).
- [x] Remove the copies Windfall replaces (`polaris_accel.*`, `altra-gpu/pectin/{amdgpu,compiler,polaris}`, the radeonsi files), and update README setup and docs/WINDFALL-HANDOFF.md.

**Done when:** the Astra runs everything M13 did from Windfall's tree, with METRICS.md rows no worse than M13's, and the old copies are gone. Met (`windfall5-20261221-021034`), once the Windfall branch is merged and the submodule moves to Windfall's `master`.

## M17 — RDNA2 bring-up: RX 6700 XT

The first card after Polaris: an RX 6700 XT 12 GB (Navi 22, gfx1031), in the Astra since 2026-12-22. Same generation as the RX 6800 XT, so the work carries over to it and was the base for RDNA3 ([M19](#m19--rdna3-bring-up-radeon-pro-w7700-done-2026-12-24)) and RDNA4 ([M20](#m20--rdna4-bring-up-rx-9070-xt-done-2026-12-24)). Tested cards are in [docs/GPUS.md](docs/GPUS.md).

- [x] Under Linux first: what Linux does at init is recorded (`navi22-1`), but amdgpu can't start the card on the Ampere, so there is no `si_probe.linux` reference ([docs/GPUS.md](docs/GPUS.md)). Our own start passes there: ring, fence and a compute shader (`navi22-10`).
- [x] New in pectin, none of it shared with Polaris:
  - Firmware through the PSP (signed images, its own boot steps and a protected memory region) instead of the SMU loading it directly.
  - Navi 22's golden registers and shader-engine layout.
  - GFX10 ring and queue setup.
  - No GB_TILE_MODE tables: RDNA uses swizzle modes, so the shim's tiling code goes away.
- [x] Compute only at first, as M13 started: post, firmware, ring, a fill kernel, then the kext's accelerator and `client-run` (`m17-1`, the first boot). HDMI through DCN 3.0 is a separate, larger project; keep VGA and llvmpipe for the screen meanwhile.
- [x] Memory: VMID 0 without page tables does not work on GFX10. The kext needs GPU page tables, and shaders need a VMID of their own.
- [x] After M17: host memory for the card, through the page table, with bus mastering on from the handoff to the kernel driver (`navi-si-3`).
- [x] After M17: textures in Metal (`navi-si-15`), and Geekbench 7 Metal to the end (`navi-si-17`).
- [x] After M17: power management, on from boot (`navi-si-14`): 5 times the shader speed of the boot clocks.
- [x] After M17: radeonsi on macOS, from a description of the card that `gfx-init` writes instead of a recording: `si_probe.mac` passes, and the card draws the desktop, copied to VGA (`navi-si-9`).
- [x] After M17: the card's own HDMI port (DCN 3.0), then the desktop straight to it (`navi-si-12`). Since `navi-si-15` it can set 1920x1080 without UEFI, for a monitor connected later, and since `navi-si-18` the VGA shows the desktop too. A monitor plugged in while macOS runs works too (`navi-si-30`). Other modes are under [Future work](#gpu-after-m13).
- [x] After M17: apps' windows drawn by the card, with the CPU renderer as the fallback ([Windfall PR 78](https://github.com/geerlingguy/windfall/pull/78), [#116](https://github.com/geerlingguy/macos-on-ampere/pull/116)). Ten apps run on it at once, and a window moves 181 to 198 times a second (`navi-si-38`).
- [x] Metal: ACO for gfx1031 in `pectin-aco`, 64 lanes wide for now as on Polaris. Later: RDNA runs wave32 natively, matching Metal's 32-lane SIMD-groups, so PectinPolaris's 64-wide emulation of them isn't needed.
- [x] Watch for: a 12 GiB VRAM window on the Ampere (works, UEFI gives it 16 GiB), more arm64 alignment faults (`vram_fixup.c`), and newer firmware the license rules keep out of git.
- [x] Last step, after the card works (`m17-4`): a right CPU-drawn (llvmpipe) desktop, above all at boot, on the VGA output too. The green and magenta patches keep coming back. Two causes are known: WindowServer had no renderer running (`m14-580-9`), and with a cold shader cache some shaders took 5-6 s each to compile, so WindowServer gave up on the renderer and left unrendered pixels on screen (`m14-580-25`; right on the next boot, `m14-580-26`).
  - Fill the shader cache when a renderer is installed, not during the first boot with it: `warm-shaders.sh`.
  - Never show unrendered pixels: keep the last good frame or black while a shader compiles or the renderer is missing. Not done: forcing a redraw of the whole screen afterwards.
  - Start llvmpipe at boot whenever the card's renderer isn't running, and log which one draws.
  - Check: a first boot after a rebuild and a boot with no renderer for the card both show the right colors, in screenshots of VGA (BMC) taken from the login window on.

**Wins if it works:** 40 CUs, about 384 GB/s plus 96 MB of Infinity Cache, and 12 GB of VRAM. That's roughly 1.5× the RX 580's bandwidth, with room for larger llama.cpp models.

**Done** in `m17-4` (4 of 100 boots): both checks below pass. **Done when:** a Metal compute kernel runs on the RX 6700 XT under macOS as a normal user, and its results are right. The CPU-drawn desktop has the right colors from boot on VGA, also on the first boot after a rebuild. The desktop on the card and its HDMI port come after M17.

## M18 — Build BetterSystemSettings on the Astra (done 2026-12-22)

The owner's [BetterSystemSettings](https://github.com/geerlingguy/BetterSystemSettings), a Swift package for macOS 26 or later, builds and runs on the Thelio Astra under macOS.

- [x] On the command line, with `harness/astra-app-build`, clean and then repeated:
  - Command Line Tools 27.3: 93 s and 3 s (`m18-1`). It took [BetterSystemSettings PR 34](https://github.com/geerlingguy/BetterSystemSettings/pull/34) (merged): without it the build fails, because SwiftUI's `@State` is a macro in the macOS 27 SDK and its plugin comes only with Xcode.
  - Xcode 27.3: 44 s and 3 s (`m18-xcode-20261222-205214`), a later commit of the app.
- [x] Install Xcode, from the owner's download: 39 s to copy, 2 min 27 s to unpack. Once it is in `/Applications`, macOS uses its tools by default; `DEVELOPER_DIR=/Library/Developer/CommandLineTools` picks the old ones.
- [x] In Xcode's window, with the desktop on radeonsi: `Package.swift` opens, the code index works, and Build takes 15.1 s (debug). Run starts the app with "Debug executable" off. What doesn't work:
  - Run with the debugger: macOS asks for the password under "Developer Tools Access", which was canceled, so the debugger itself is untested.
  - SwiftUI previews: `XCPreviewAgent` crashes with "Timed out waiting for Previews JIT executor", in a small test library too (2 of 2). Cause unknown. For an executable target such as this app, Xcode also wants `ENABLE_DEBUG_DYLIB=YES`.
  - `SWBBuildService` uses 350 to 610% CPU while Xcode is idle, looping in a cache cleanup timer, until Xcode quits. Cause unknown.
- [x] The app opens and its panes draw right, checked on VGA instead of HDMI (the owner is fine with that), because the RX 6700 XT had no HDMI output under macOS at the time: the icon grid and the Dock, Sound, General, Displays, Network and Desktop panes come out right (`m18-1`). Desktop's thumbnails, slow there, appear in 1.9 s since [BetterSystemSettings PR 35](https://github.com/geerlingguy/BetterSystemSettings/pull/35) (`bss-fixes-20261222-194851`).

**Done when:** the app built on the Astra runs there, from the command line at least, and the Xcode window either builds it too or its blocker is written down. Met: both build it and the app runs.

## M19 — RDNA3 bring-up: Radeon PRO W7700 (done 2026-12-24)

The owner's Radeon PRO W7700 16 GB (Navi 32, `1002:7470`), in the Astra since 2026-12-23 ([docs/GPUS.md](docs/GPUS.md#radeon-pro-w7700-navi-32-bring-up)).

- [x] The card starts under macOS and runs Metal compute with textures: `polaris-metal-test` and `si_probe` pass (`navi32-mac-1`, `navi32-mac-3`), also after a cold start (`navi32-mac-11`).
- [x] The desktop, the cursor, apps' windows, resolution changes and the VGA copy (`navi32-mac-4`, `navi32-mac-5`). The card has only DisplayPort connectors, so this goes through a passive HDMI adapter.
- [x] Power management: 21 to 23 W with an idle desktop, with the memory clock free (`navi32-mac-10`). It can be held high for benchmarks.
- [x] Apps keep drawing on the card when its memory is busy ([Windfall PR 98](https://github.com/geerlingguy/windfall/pull/98), `navi32-mac-12`). Maps' map and Books' covers are right (`navi32-mac-13`, `navi32-mac-18`).
- [x] Benchmarks: Geekbench 7 Metal 117190, Llama 3.2 3B at 1383 (pp512) and 129 t/s (tg128) ([BENCHMARKS.md](docs/BENCHMARKS.md#gpu-radeon-pro-w7700-against-rx-6700-xt)).

**Done when:** the W7700 does what the RX 6700 XT does on the Astra. Met, up to 1080p60 and 720p120; the monitor used here offers nothing larger. Other RDNA3 cards are untested.

## M20 — RDNA4 bring-up: RX 9070 XT (done 2026-12-24)

The owner's PowerColor RX 9070 XT 16 GB (Navi 48, `1002:7550`), in the Astra since 2026-12-24 ([docs/GPUS.md](docs/GPUS.md#rx-9070-xt-navi-48-bring-up)).

- [x] The card starts under macOS and runs Metal compute with textures: `polaris-metal-test` passes 135 of 135 and `si_probe` every check (`navi48-mac-2i`), also after a cold start (`navi48-mac-4`).
- [x] The desktop from boot, the cursor, apps' windows and the VGA copy (`navi48-mac-2`), and resolution changes over HDMI (`navi48-mac-3`).
- [x] Power management: 14 to 15 W with an idle desktop.
- [x] Benchmarks: Geekbench 7 Metal 158304, Llama 3.2 3B at 2534 (pp512) and 183 t/s (tg128) (`bench-9070xt-20261224`). On 2026-12-28, with current Windfall and 128 CPUs: 161493, 2598 and 190 (`rx9070b-2`).
- [x] A DisplayPort monitor on this card: 3840x2160 at 60 Hz, also right from boot (`rx9070b-4`). It sleeps while the desktop is on HDMI ([Windfall PR 303](https://github.com/geerlingguy/windfall/pull/303)).

**Done when:** the RX 9070 XT does what the RX 6700 XT does on the Astra. Met over HDMI, up to 1080p60 and 720p120.

## M21 — Nvidia bring-up: RTX 3060

The owner's Dell RTX 3060 12GB (GA106, `10de:2503`), in the Astra since 2026-12-26. Design and results: Windfall's [nvidia/README.md](https://github.com/geerlingguy/windfall/blob/master/nvidia/README.md) and [docs/nvidia-desktop.md](https://github.com/geerlingguy/windfall/blob/master/docs/nvidia-desktop.md).

- [x] The card starts in Linux and macOS with Nvidia's signed firmware (GSP 570.144) and Windfall's own code, and runs Metal compute with textures.
- [x] The desktop from boot on HDMI and VGA, apps' windows and WebGL on the card, 60 fps dragging at 1080p (`nvidia-apps-3`). Ten minutes with apps and llama.cpp beside them without a fault (`nvidia-llama-4`).
- [x] llama.cpp: Llama 3.2 3B at 1784 (pp512) and 115 t/s (tg128), the RX 6700 XT 1180 and 124 (Windfall [PR 248](https://github.com/geerlingguy/windfall/pull/248) and [301](https://github.com/geerlingguy/windfall/pull/301), [docs/BENCHMARKS.md](docs/BENCHMARKS.md)).
- [x] **DisplayPort** (Windfall [PR 241](https://github.com/geerlingguy/windfall/pull/241)). The desktop runs at 3840x2160 and 60 Hz on an LG monitor (`nvidia-dp-1228-110526`), with the fix in [PR 280](https://github.com/geerlingguy/windfall/pull/280). The picture comes back after the monitor was off and after the cable was pulled. HDMI works with the fix too (`nvidia-hdmi-1228-113604`). `~/nvidia-dp/start.sh dp` or `hdmi` on `claude-pi` changes the port, with one restart.
- [x] ⭐ **An unused DisplayPort monitor stays dark** (2026-12-28). With the desktop on HDMI, the owner's LG Ultra HD flashed "no input" every 15 to 30 seconds. It had done the same for years on a Mac mini and an M2 MacBook Air, and only switching it off by hand helped. Windfall now tells the monitor to sleep and turns its link off: [commit b9b724a](https://github.com/geerlingguy/windfall/commit/b9b724a0a0b4fd2bc511ec0f3595fb27580804f0), [PR 296](https://github.com/geerlingguy/windfall/pull/296). Whether the Macs' flashing has the same cause isn't known.
- [x] **Geekbench 7 Metal.** Every workload passes: 79,398 ([554743](https://browser.geekbench.com/v7/gpu/554743)), the RX 6700 XT 119,074 ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). Path Tracer failed because our plug-in said that every kernel supports indirect command buffers (Windfall [PR 259](https://github.com/geerlingguy/windfall/pull/259)). Next for speed: Path Tracer and RAW's histogram.
- [ ] Qwen4 a second time in one boot: a 6.3 GB block of VRAM isn't free any more once apps are open.
- [ ] Apple's MPS on the default Metal device: Geekbench there fails with "the GPU driver would not allocate" and wrong results.
- [ ] Desktop flaws: Calendar's Dock icon is blank, icons of drives and widgets are lost when the renderer changes over, and the size at login is 1280x720. Apps also saw the card as "Malum llvmpipe"; [Windfall PR 225](https://github.com/geerlingguy/windfall/pull/225) gives it its own name, not checked on the RTX 3060.
- [x] Metal on the desktop path: more than 32 textures in a shader. Up to 128 pairs of a texture and a sampler work ([Windfall PR 309](https://github.com/geerlingguy/windfall/pull/309)).
- [ ] Metal on the desktop path: more than 32 images that a shader writes, writes to RGB9E5 textures, raster order groups and imageblocks; `atan2` in 1 of 128 cases, `sinpi` and `tanpi` by one bit, and BC5 by up to 0.028 differ from what they should be.
- [x] Metal compute: scratch memory for kernels that spill or index large private arrays ([Windfall PR 305](https://github.com/geerlingguy/windfall/pull/305)).
- [ ] Metal compute: GPU timestamps.
- [x] Another monitor or port while macOS runs ([Windfall PR 336](https://github.com/geerlingguy/windfall/pull/336)): on the RTX A2000 and RTX A4000 the desktop moved to an LG monitor at 3840x2160 and 60 Hz, with sound (`rtxa2000-3`, `rtxa4000-2`). Not checked on the RTX 3060.
- [ ] Displays: HDMI above 340 MHz (4K at 60 Hz), and sound on the RTX 3060 in the Astra. Its sound works in the Pi 5 ([Windfall PR 362](https://github.com/geerlingguy/windfall/pull/362)).
- [x] Video decoding and encoding: H.264 and HEVC up to 4K work on the RTX A2000, RTX A4000 and RTX PRO 6000 in the Astra, and on the RTX 3060 in the Pi 5 ([Windfall PR 362](https://github.com/geerlingguy/windfall/pull/362)). Not tried on the RTX 3060 in the Astra.
- [x] The RTX PRO 6000 Blackwell Max-Q (`10de:2bb4`, 96 GB, borrowed). Metal compute and llama.cpp work on it in the Astra since 2026-12-29 ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). The desktop and apps run on it from boot, on DisplayPort at 4K and 60 Hz. Llama 3.2 3B runs at 8082 (pp512) and 346 t/s (tg128). Video encoding and decoding (H.264, HEVC, decoding in 10 bits too), power readings, vkQuake (119 fps, macOS's limit on a 60 Hz display) and OBS work. macOS's sound plays on the DisplayPort monitor.
- [x] The RTX A2000 12GB (`10de:2571`) and the RTX A4000 (`10de:24b0`) in the Astra, both on 2026-12-29: the desktop from boot, apps, Metal compute, llama.cpp, video, sound and vkQuake work. Geekbench 7 Metal 70070 and 109244 (`rtxa2000-3`, `rtxa4000-2`; [results](docs/BENCHMARKS.md#gpu-rtx-a2000-against-rtx-3060)).
- [ ] More speed in games with many draws: Godot's shooter demo runs at 15 to 16 fps on the RTX A2000, RTX A4000 and RTX PRO 6000 alike. On the RTX PRO 6000 the CPU is the limit.
- [x] Nvidia cards in the Pi 5: the RTX 3060 ([Windfall PR 362](https://github.com/geerlingguy/windfall/pull/362)), RTX A2000 ([PR 314](https://github.com/geerlingguy/windfall/pull/314)), RTX A4000 ([PR 338](https://github.com/geerlingguy/windfall/pull/338)) and RTX 3080 Ti ([PR 348](https://github.com/geerlingguy/windfall/pull/348)).
- [ ] The RTX 3080 Ti in the Astra, and the owner's other Nvidia cards.

**Done when:** the RTX 3060 does what the RX 6700 XT does on the Astra.

## Setup guide without AI tools (docs, in parallel with the milestones)

README's [Setup](README.md#setup) tells a person how to build, install and boot everything themselves. Claude Code's setup is in [docs/CLAUDE-CODE.md](docs/CLAUDE-CODE.md).

- [x] Say what is needed: the machine, a BMC or another serial console, a second NVMe drive or not, the USB network adapter, optional GPU, macOS restore image. Today the scripts need Linux on one NVMe and erase another for macOS; say whether one drive could do. It can't, with today's scripts.
- [x] A numbered path from a fresh Linux install to the macOS desktop, with each script's command, what it does, how long it takes, and how to tell it worked. The extraction and install steps still need times.
- [x] No jump host required: list which `harness/` scripts can run on any Linux or macOS computer, and what the serial console needs. Keep astra-jump as one example.
- [x] Move the Claude Code setup (its install, accounts, `tmux` session) out of README's Setup, into a page for contributors who use it.

**Done when:** README's Setup needs no AI tool and no jump host. Met (#71).

## Later — Benchmarks (owner's request, once things are stable)

- [x] NVMe sequential and random throughput, under Linux and macOS on the same drive. Then decide whether a x4 adapter is worth it; today's is x1. Both fill the x1 link now that macOS keeps up to 63 commands in flight, so x4 helps both ([BENCHMARKS.md](docs/BENCHMARKS.md#nvme)).
- [x] Memory bandwidth, the same test built for Linux and macOS, with 1 to 32 cores. Both peak at 32 threads: 172.5 GB/s macOS, 168.6 GB/s Linux ([BENCHMARKS.md](docs/BENCHMARKS.md#memory-bandwidth)).
- [x] Before the Geekbench runs, make uploads work. Project Malum fixed this upstream in `b576465` ("kext: en0 is the primary interface; report shipping silicon in /chosen"); take the same two changes into `malum/` and record them in malum/README.md:
  - The network interface macOS uses (en0 here, the AX88179 through `usb_ethernet`) sets `IOPrimaryInterface`. Apps find the machine's MAC address that way, and Geekbench hashes it into `system_uuid`, which was being uploaded empty.
  - `/chosen` gets `effective-production-status-ap = 1`. The vmapple device tree says the chip is a dev-fused prototype, and Geekbench Browser silently drops results from those (`{"id":0}`). `certificate-production-status` and the SEP values stay as they are. Upstream keeps the old value behind `malum_devfused=1`.
  - On the Astra this also took the boot argument `-engineering_sample_hide_status`: `hw.engineering_sample` read 1 without it, and results were still dropped (docs/BENCHMARKS.md).
  - Upstream's results on a Pi 5 after the fix: 728 / 1777 at stock 2.4 GHz (https://browser.geekbench.com/v7/cpu/1140693), 936 / 2097 at 3.4 GHz (https://browser.geekbench.com/v7/cpu/1140590).
- [x] Geekbench 7's CPU test: 1007 single-core, 23633 multi-core ([1141333](https://browser.geekbench.com/v7/cpu/1141333)). Tables in [BENCHMARKS.md](docs/BENCHMARKS.md).
- [x] Geekbench 7's Metal test: 4682 on the RX 580, all 11 workloads valid ([533753](https://browser.geekbench.com/v7/gpu/533753)). The owner has the claim URL.
- [x] Rerun on the RX 580 with Windfall's faster plug-in: 49889 with the memory clock held high, 37221 on automatic (`rx580-retest-2`; [558371](https://browser.geekbench.com/v7/gpu/558371), [558358](https://browser.geekbench.com/v7/gpu/558358)).
- [x] Cinebench 2026's CPU test: 11298 multi-thread, 206 single-thread ([BENCHMARKS.md](docs/BENCHMARKS.md)). Its blank window is under "Metal heaps and textures" below.

**Done when:** the tables are in `docs/` with the commands used, and the Geekbench and Cinebench results are linked or explained.

## Future work

Not scheduled.

### From M7

- [x] NVMe: several commands in flight (63), polled by the waiting threads; no cache maintenance with No Snoop off. One request at a time macOS beats Linux; 32-thread random reads reach 82% of Linux's.
- [ ] NVMe interrupts instead of polling, for the rest of the 32-thread random reads, once a PCIe interrupt reaches XNU (HARDWARE.md question 8). One reaper with the other waiters asleep was tried and is slower here (`nvme-sleep1-20261221-003414`), so `pack_altra.py` lets all 63 poll.
- [ ] Persistent storage for the xART data Malum keeps in memory. pectin has one.

### GPU, after M13

- [ ] GPU interrupts: fence and vertical-blank interrupts instead of polling, once a PCIe interrupt reaches XNU (HARDWARE.md question 8). Swap completion at the card's own vblank would remove the last two-refresh frames.
- [x] Display modes on the RX 6700 XT, from the monitor's own list and switched while macOS runs ([Windfall issue 54](https://github.com/geerlingguy/windfall/issues/54)). **Done in `navi-si-43`**, up to 3840x2160 at 30 Hz. 4K at 60 Hz is untested: it needs an HDMI 2.0 monitor. The PRO W7700 (`navi32-mac-5`) and the RX 9070 XT (`navi48-mac-3`) switch modes too. Dragging windows was slow above 1080p60 ([Windfall issue 84](https://github.com/geerlingguy/windfall/issues/84)); fixed in `navi-si-46`.
- [x] DisplayPort monitors ([Windfall issue 9](https://github.com/geerlingguy/windfall/issues/9), closed). 3840x2160 at 60 Hz works on the PRO W7700 ([Windfall PR 104](https://github.com/geerlingguy/windfall/pull/104)) and the RX 9070 XT ([PR 185](https://github.com/geerlingguy/windfall/pull/185)), there also from boot (`rx9070b-4`). The RX 580 shows 1920x1080 ([PR 346](https://github.com/geerlingguy/windfall/pull/346)).
- [ ] DisplayPort, untested: modes above 1920x1080 on the RX 580, and active adapters.
- [ ] Extend the desktop across several monitors ([Windfall issue 355](https://github.com/geerlingguy/windfall/issues/355)). Works with two monitors on the Radeon Pro W5500 (`w5500-displays-6`). Untested: an Nvidia card, a pulled cable, 4K.
- [ ] Retest the RX 6700 XT when it is back in the Astra, because shared code changed for the W7700: cold and warm start, the desktop on HDMI and VGA, mode changes, Metal and llama.cpp. Also new to this machine: its lower idle power ([Windfall PR 102](https://github.com/geerlingguy/windfall/pull/102)).
- [ ] Sound over HDMI and DisplayPort on the AMD cards and the RTX 3060 in the Astra. It works there on the RTX PRO 6000 (`rtxpro6000-mac-34`), RTX A2000 and RTX A4000 over DisplayPort.
- [ ] The card as WindowServer's own display, instead of a page-flip target behind the VGA display.
- [x] The desktop on VGA at 60 Hz while the card drives HDMI: 50 to 58 updates a second in window drags, 60 in Safari (`navi-si-45`). When the whole screen changes, the BMC's link allows about 12. HDMI is as smooth with the VGA copy on as off (`navi32-mac-14`, [#117](https://github.com/geerlingguy/macos-on-ampere/issues/117)).

### Apps

- [ ] SwiftUI previews crash in Xcode, cause unknown ([M18](#m18--build-bettersystemsettings-on-the-astra-done-2026-12-22)).
- [ ] TextEdit pauses for about half a second when it opens, while its shaders compile (`navi-si-34`).
- [ ] Books crashed once at launch, in Apple's CoreFP, and then opened three times (`navi32-mac-18`). Watch for it.
- [ ] Apps quit when their Metal renderer can't start or crashes ([Windfall issue 66](https://github.com/geerlingguy/windfall/issues/66), low priority).

### Safari

- [x] Safari's GPU process gets the card: `astra-desktop` puts the plug-in where WebKit's sandbox allows it. The process's CPU use on `scroll.html` fell from 27% to 1% (RX 9070 XT, `safari-webgl-1`).
- [x] WebGL in Safari: works on the RX 9070 XT with [Windfall PR 134](https://github.com/geerlingguy/windfall/pull/134) (`safari-webgl-1`), 60 fps with 100 draws at 720p. Not tested on the other cards. A page's shader that never ends would stop the desktop; `/Library/GPUBundles/malum-no-webgl` turns WebGL off.
- [ ] On the Geekbench Browser result page, Safari's page tiles (1903×512) come out with a vertical seam at tile x≈794: right of it, the table is shifted. It is already in the IOSurfaces WebKit paints on the CPU (WebKit's GPU process loads no Metal plug-in), and both renderers composite it the same (`m13-tiles-20261220-201114`). Plain and inset-shadow tables draw right. Unknown: what on that page splits the tile.

### Safari and JavaScriptCore's JIT

- [x] Rosetta 2. x86_64 command line programs run, with correct clocks and timers (`shared-2`), and so does an x86_64 app with a window, KeePassXC (`rosetta-si18`): `astra-pack` fits Rosetta's 24 MHz assumption to the Altra's 25 MHz counter in memory ([docs/ROSETTA.md](docs/ROSETTA.md)). The longest run is 10 minutes, and x86_64 apps get no Metal device. Rosetta stays off by default: it needs a payload packed with `MALUM_EL2_ROSETTA_AIDR=1`, then `rosetta.sh on` in macOS. The test image has the cryptex in `Preboot/Cryptexes/Rosetta`.
- [x] `usb_ethernet` can stop sending (`sync2-4`, `m14-580-11`, `m15-8`). It restarts when a send never completes, and asks feth0's gateway for its address every 10 s: after a minute without a reply it resets the adapter. The older check pinged through the default route, which is the I210 now. With frames dropped on purpose after 60 s (`navi-si-28`), it reset the adapter and the network came back by itself. No real stall since `m15-8`; why the adapter stalls is unknown, and the next one logs its registers.
- [x] Find why JavaScriptCore's JIT dies with `SIGILL` here: WebKit's content processes crash about once a second with it on. The EL1 shim reports no unhandled instruction (`m7-simd1`), and macOS writes no crash report for them. Until then `local.malum-nojit` sets `__XPC_JSC_useJIT=false`, so pages run JavaScript interpreted, slower. **Done in `sync2-1`:** Malum's shim fixes (in `d8c6711`) cover it; `desktop.sh` now removes the agent and unlocks the list.
- [x] Then let macOS reopen apps at login again. `desktop.sh` keeps loginwindow's reopen list (`~/Library/Group Containers/group.com.apple.loginwindow.persistent-apps/persistantApps`) empty and locked with `uchg`. Reopened apps start in the same 0.1 s as `local.malum-nojit` and keep the JIT (`m12-dock1`), and `LoginwindowLaunchesRelaunchApps` off doesn't stop them (`m7-simd1`). Undo with `chflags nouchg` on that file once the JIT works, or once the variable can be set before login. **Done in `sync2-1`:** Malum's shim fixes (in `d8c6711`) cover it; `desktop.sh` now removes the agent and unlocks the list.

### The board's own network ports

- [x] The built-in Intel I210 port ([docs/I210.md](docs/I210.md)). **Done in `i210-apple-2`** with Apple's `AppleEthernetE1000` driver, the owner's choice: 30 GB received at 117 MB/s, and macOS lists the port as a normal network service. It recovers from a pulled cable (`i210-apple-3`). Our own driver (`i210-1`) is dropped.
- [x] A second clean boot, and pulling the cable and putting it back while macOS runs (`i210-apple-3`).
- [ ] The two SFP28 ports, 25 Gb/s each (Broadcom BCM57414), as normal network ports in macOS. Our driver works: 9.2 Gb/s over a 10 Gb/s switch, 17.9 Gb/s between the two ports (`sfp28-2`; [docs/SFP28.md](docs/SFP28.md)).
  - [x] Record the PCI addresses, BARs and PCIe link in [HARDWARE.md](docs/HARDWARE.md) (`m0-run1`). The link carries about 31.5 Gb/s, so not both ports at full speed at once.
  - [x] Under Linux: measure the speed to compare, at 10 Gb/s ([docs/SFP28.md](docs/SFP28.md#both-directions-at-once)).
  - [x] Check whether macOS 27 has a driver for this chip, as it had for the I210. It has none, so we wrote one: Linux's is GPL and off limits, but [FreeBSD's `bnxt`](https://github.com/freebsd/freebsd-src/tree/main/sys/dev/bnxt/bnxt_en) is Broadcom's own under a BSD license and lists this chip.
  - [x] Find a way without PCIe interrupts, which don't reach XNU (HARDWARE.md question 8): the driver polls.
  - [x] First boot without a cable (`sfp28-1`).
  - [x] Get the chip's PCIe link back from 5 to 8 GT/s: a wall power cut did it ([docs/SFP28.md](docs/SFP28.md#limits)).
  - [x] Speed with a cable, at 10 and 25 Gb/s ([docs/SFP28.md](docs/SFP28.md#results)).
  - [ ] SHA-256 of large copies each way.
  - [x] Sending and receiving at once: 9.1 and 9.2 Gb/s (`sfp28-9`), as fast as in Linux ([issue 174](https://github.com/geerlingguy/macos-on-ampere/issues/174)). Four streams each way are slower than in Linux.
  - [x] List the ports as network services in System Settings (`sfp28-3`).
  - **Done when:** macOS lists both ports, and the speed of each is measured against Linux's with checksums equal.

### Metal heaps and textures in WindfallMetal (for MPSGraph)

`WindfallMetal` is compute-only. Geekbench 7's Metal test, which uses MPSGraph, gives a valid score on the RX 580 since [Windfall PR 30](https://github.com/geerlingguy/windfall/pull/30) (`shared-1`; [BENCHMARKS.md](docs/BENCHMARKS.md#notes)).

- [x] Heaps: Windfall's `metal/device.m` has `newHeapWithDescriptor:` and `heapBufferSizeAndAlignWithLength:options:`, and Geekbench gets past them (`tex580-2`).
- [x] Linked visible functions (`MTLLinkedFunctions`), which MPS's convolutions call. Done in [Windfall PR 29](https://github.com/geerlingguy/windfall/pull/29) (`tex580-3`).
- [x] MPSGraph's convolutions: overlapping buffers in a shared heap, and the alignment of threadgroup memory. A 3x3 convolution matches the CPU. Done in [Windfall PR 30](https://github.com/geerlingguy/windfall/pull/30) (`shared-1`).
- [x] Textures: 2D and 2D-array textures in VRAM, plus samplers, texture reads and writes in compute kernels, and blits between buffers and textures. Done in [Windfall PR 24](https://github.com/geerlingguy/windfall/pull/24); its tests pass on the RX 580 (`tex580-2`). Geekbench didn't need them to get past its crashes.
- [ ] Buffers backed by an IOSurface, if an app needs them. Geekbench finishes without them.
- [x] Geekbench 7's Metal test passes on the RX 580: 4682 (`shared-1`).
- [ ] Cinebench's window draws on HDMI, for video: it takes the RX 460's Metal device for its UI, and the window stays blank because `newTextureWithDescriptor:iosurface:plane:` is missing (`bench-cb-cpux64-*`). Not retried since the card draws apps' windows ([#116](https://github.com/geerlingguy/macos-on-ampere/pull/116)), so try that first. Otherwise, either implement IOSurface-backed textures and enough of the render path for its UI, or give Cinebench Malum's device as WindowServer's apps get it. The render itself is CPU-only and unaffected.

### The 96-core Altra Max

macOS on the owner's 96-core machine, an ADLINK Ampere Altra Developer Platform. The packer can build for it, but only the 128-core Astra has booted. When the machine is next on:

- [ ] Under Linux there, run these and send the output. They only read:

  ```bash
  sudo journalctl -k -b --no-pager | grep -E "found redistributor|SPCR|DMI:"
  lspci -nn; lsblk -d -o NAME,MODEL,SIZE,TRAN; free -g
  ```

- [ ] Settle the unknowns in [HARDWARE.md](docs/HARDWARE.md#other-altra-chips): above all, whether its Renesas USB controller works with Apple's driver; also the network port, the console and power control.
- [ ] A second NVMe that macOS may erase, 500 GB or more. Whether the machine has one, and which graphics card, is not known.
- [ ] Run `astra-machine` for it, then boot with `--cpus 64`, then with all 96.
- **Done when:** the desktop comes up there with 96 CPUs.

### An AMD or Nvidia card in a dock on a stock Mac

The owner's M4 Mac mini with a card in an ADT-UT3G dock, on stock macOS with SIP off. Eight cards have run there: the RX 9070 XT, PRO W7700, RX 6700 XT, RX 580, RX 460, RTX 3060, RTX PRO 6000 Blackwell Max-Q and RTX A2000. What works on each is in [Windfall's README](https://github.com/geerlingguy/windfall#apple-silicon-macs), how to set it up in [hosts/mac/README.md](https://github.com/geerlingguy/windfall/blob/master/hosts/mac/README.md). The first milestones are closed ([issue 208](https://github.com/geerlingguy/windfall/issues/208)); most of what is left has its own Windfall issue, linked below.

- [x] [Windfall PR 244](https://github.com/geerlingguy/windfall/pull/244) (big Metal apps on the card), also run on the RTX 3060.
- [x] The Windfall PRs of 2026-12-28 are merged, up to [276](https://github.com/geerlingguy/windfall/pull/276) and [279](https://github.com/geerlingguy/windfall/pull/279). Together they pass on the RX 9070 XT.
- [x] **The card hung again after 37 minutes of Godot.** The renderer's table of an app's objects grew with every new object, and when host memory ran out Mesa skipped writing it without an error. Fixed in [PR 275](https://github.com/geerlingguy/windfall/pull/275): the demo then ran for two hours at a steady 77 fps, where it used to slow down from about 55 to 32.
- [x] **PRO W7700 in the mini:** the Metal checks, app tests, llama.cpp, Geekbench 7 Metal (157198), its own monitor and desktop ([PR 278](https://github.com/geerlingguy/windfall/pull/278)), Godot and vkQuake all work, and Godot ran for 30 minutes without a hang ([results](docs/BENCHMARKS.md#the-pro-w7700-in-the-same-m4-mac-mini)).
- [x] **RX 6700 XT in the mini:** the Metal checks, llama.cpp, Geekbench 7 Metal (137433) and Godot in a window work in a short test ([results](docs/BENCHMARKS.md#the-rx-6700-xt-in-the-same-m4-mac-mini)).
- [x] **RX 580 in the mini:** the Metal checks, llama.cpp and Geekbench 7 Metal (45841) work in a short test, through [Windfall PR 288](https://github.com/geerlingguy/windfall/pull/288) ([results](docs/BENCHMARKS.md#the-rx-580-in-the-same-m4-mac-mini)).
- [x] **RX 460 in the mini:** the Metal checks, llama.cpp and Geekbench 7 Metal (23329) work in a short test, through [Windfall PR 300](https://github.com/geerlingguy/windfall/pull/300) ([results](docs/BENCHMARKS.md#the-rx-460-in-the-same-m4-mac-mini)).
- [x] **RTX 3060 in the mini:** the Metal checks, llama.cpp and Geekbench 7 Metal (88869) work in a short test, through [Windfall PR 306](https://github.com/geerlingguy/windfall/pull/306) ([results](docs/BENCHMARKS.md#the-rtx-3060-in-the-same-m4-mac-mini)).
- [x] **RTX 3060 in the mini, 3D and its own monitor:** a second display on its HDMI port ([Windfall PR 308](https://github.com/geerlingguy/windfall/pull/308)), and vkQuake and Godot ([PR 309](https://github.com/geerlingguy/windfall/pull/309)). vkQuake reaches 170 fps in a window and 304 straight to the card's monitor ([PR 332](https://github.com/geerlingguy/windfall/pull/332), [PR 334](https://github.com/geerlingguy/windfall/pull/334)); the M4 reaches 211.
- [x] RTX 3060 in the mini: connecting the dock while macOS runs, after `windfall-mac stop` ([Windfall PR 341](https://github.com/geerlingguy/windfall/pull/341)).
- [x] **RTX PRO 6000 in the mini:** the Metal checks, llama.cpp, Geekbench 7 Metal (314685), vkQuake and Godot ([Windfall PR 349](https://github.com/geerlingguy/windfall/pull/349), [PR 351](https://github.com/geerlingguy/windfall/pull/351)).
- [x] **RTX A2000 in the mini:** the same, with Geekbench 7 Metal at 77418 ([Windfall PR 358](https://github.com/geerlingguy/windfall/pull/358)), and Chess ([PR 363](https://github.com/geerlingguy/windfall/pull/363)). The driver accepts the RTX A4000 too, which is untested there.
- [x] **DisplayPort on a Mac, and more than 60 Hz:** a second display on the RTX PRO 6000 at 1920x1080 and 60 Hz ([Windfall PR 354](https://github.com/geerlingguy/windfall/pull/354)), then 144 Hz: 133 new pictures a second with the Mac's own monitor off, and 142.7 in vkQuake straight to the monitor ([PR 356](https://github.com/geerlingguy/windfall/pull/356)). The RTX A2000's Mini DisplayPort works too.
- [ ] The RTX 3060's DisplayPort outputs on a Mac, and DisplayPort and 1920x1080 at 60 Hz on the AMD cards ([Windfall issue 318](https://github.com/geerlingguy/windfall/issues/318)).
- [ ] Sleep, restarts, unplugging a running card, and long runs ([Windfall issue 322](https://github.com/geerlingguy/windfall/issues/322)).
- [x] Godot on the RTX 3060 in the mini went from 30 to 105 fps, against 100 on the M4 ([Windfall PR 316](https://github.com/geerlingguy/windfall/pull/316), [PR 326](https://github.com/geerlingguy/windfall/pull/326), [PR 284](https://github.com/geerlingguy/windfall/pull/284)). The card and the Mac no longer wait for each other in every frame.
- [ ] The rest of the waiting in games, and the same changes checked on an AMD card ([Windfall issue 317](https://github.com/geerlingguy/windfall/issues/317)).
- [ ] RX 580 and RX 460 in the mini: 3D, which needs a recording of the card from Linux, and their own monitors ([Windfall issue 318](https://github.com/geerlingguy/windfall/issues/318)).
- [ ] RX 6700 XT in the mini: its own monitor, which Windfall can't use on a Mac yet ([Windfall issue 318](https://github.com/geerlingguy/windfall/issues/318)), and why it logs "VRAM is full" in Godot.
- [x] RX 9070 XT in the Raspberry Pi 5: works since 2026-12-28 ([Windfall PR 247](https://github.com/geerlingguy/windfall/pull/247), [PR 285](https://github.com/geerlingguy/windfall/pull/285)).
- [x] **The card hung once in Godot.** A shader that declares an image it never uses left another image's descriptor out, and read old memory in its place. Fixed in PR 260; ten fresh starts and all checks since then without a hang.
- [x] **Speed up big games.** Godot's [third-person shooter demo](https://godotengine.org/asset-library/asset/2710) went from 27.5 to 58 fps at 1280x720 in a window (21 s run; the M4 reaches 100). The renderer's main thread is still the limit, not the card: it was busy 74% of the time, and comparing memory took 10%. Windfall PRs [264](https://github.com/geerlingguy/windfall/pull/264) and [270](https://github.com/geerlingguy/windfall/pull/270) bring it to 76 fps in runs that macOS doesn't hold to 60 Hz; full screen on the card's monitor gains nothing from the second.
- [x] Godot's demo full screen on the card's own monitor: 48 to 72 fps by view, right picture. Start it on the mini with `~/windfall-test/godot-demo.command`. Its art and music are CC-BY 3.0, so a video needs credit.
- [x] vkQuake's pauses in the first level load: 0.11 and 0.08 s, from 0.40 and 0.21 s (M4: 0.11 and 0.07 s). The 1.4 s seen on 2026-12-27 didn't come back.
- [x] Three 3D apps on the card at once: the third one's renderer crashed when host memory ran out. Fixed in PR 258.
- [ ] Every display stops for 50 to 67 ms about every 5 s, and games miss frames. This is macOS, not the card: it looks up color profiles again and again, and the M4's own GPU has the same pauses. The likely cause is that macOS remembers every virtual display Windfall ever made; [Windfall PR 368](https://github.com/geerlingguy/windfall/pull/368) (a draft, not tested on the mini yet) stops making new ones.
- [ ] Compare tinygrad's own Mac driver (TinyGPU) with Windfall: Llama 3.2 3B and Qwen4 35B A3B. The port is written but hasn't run on the card. It needs the owner at the mini to swap the driver extensions.
- [ ] Try the mini with no monitor on its own ports, only the one on the card.
- [ ] The whole desktop drawn by the card ([Windfall issue 319](https://github.com/geerlingguy/windfall/issues/319)). It works as a trial on the RTX 3060, RTX PRO 6000 and RTX A2000, until the next logout. Not tried on the AMD cards.
- [ ] The card in every app's list of GPUs ([Windfall issue 320](https://github.com/geerlingguy/windfall/issues/320)), and Windfall with SIP on ([issue 321](https://github.com/geerlingguy/windfall/issues/321)).
- [x] llama.cpp on the mini, card against M4: [docs/BENCHMARKS.md](docs/BENCHMARKS.md) and the charts. Earlier numbers are in [ai-benchmarks issue 67](https://github.com/geerlingguy/ai-benchmarks/issues/67).
- [ ] Maybe a llama.cpp patch upstream, so that it doesn't assume Apple's GPUs on macOS (notes in the same issue).
- [ ] When testing is over: `./windfall-mac uninstall` on the mini, then turn SIP (`csrutil enable` in Recovery) and FileVault back on.

### Two GPUs at once

- [ ] Stretch goal: the RX 460 and the RX 580 side by side, if the Astra has the slots and lanes. Two nubs and two accelerators in the kext, one machine config entry per card, two Metal devices, and llama.cpp split across both.

### Upstream to Project Malum and pectin (was M12)

The owner may make this repository public and let the Malum and pectin maintainers take what they want instead.

- [x] Sort the changes in `malum/` into general fixes, Altra support and local-only: [docs/UPSTREAM.md](docs/UPSTREAM.md).
Each step below is ready to pick up; the files, reasons and checks are in docs/UPSTREAM.md. The owner OKs each one before anything is sent.

- [ ] NVMe: stop the controller before freeing its queues when setup fails. A small PR for [pectin](https://github.com/Cosmo/pectin); Malum has its own fix since `b29dace`. First a boot on a Pi 5 with an NVMe drive.
- [ ] `VTTBR_EL2` set to 0 on every CPU, for both, as a precaution. Boot on a Pi 5 first.
- [ ] Mesa: the two llvmpipe changes, rebased on its `main`.
- [ ] DarwinTV: imageblock size and 16-bit images, split out of Windfall's `air.patch`.
- [x] Tidy the owner's pectin PRs: all of them are on pectin's `main` or replaced there ([list](docs/UPSTREAM.md#our-pectin-pull-requests)).
- [x] Take in a newer Malum: `0befe54` ([#99](https://github.com/geerlingguy/macos-on-ampere/pull/99)), running since `navi-si-29`. Then `9e7ee66`, running since `malum-sync5-1`, and the emulation, trap census and thread request parts of `6f631a6`, since `malum-sync6-1`.
- [ ] Drop the copies Malum now carries.
- [x] The Astra as a board in Malum, which asked for it ([issue 224](https://github.com/geerlingguy/macos-on-ampere/issues/224)): [merged](https://github.com/Cam396/ProjectMalum/pull/151) on 2026-12-31. It gets to a root shell (`thelio-astra-3`).
- [x] Second part for Malum: writing to the NVMe drive, which an installed macOS needs (`thelio-astra-4`), merged as [155](https://github.com/Cam396/ProjectMalum/pull/155) and [157](https://github.com/Cam396/ProjectMalum/pull/157).
- [ ] The next parts for Malum, one pull request each: up to 64 cores, then up to 126 (both work with the Base System, `thelio-astra-5` to `-9`; not sent yet); a clock; USB; network.

**Done when:** each useful general change is merged in Project Malum, pectin, DarwinTV or Mesa, or the reason it isn't is recorded.

### Video engines

- [x] H.264 and HEVC on the RX 9070 XT, behind VideoToolbox, in ffmpeg, OBS and HandBrakeCLI: `harness/astra-polaris video`.
- [ ] The older cards' hardware video decoders and encoders ([Windfall issue 53](https://github.com/geerlingguy/windfall/issues/53)). Polaris has H.264 and HEVC both ways (UVD 6.3, VCE 3.4); the RX 6700 XT (VCN 3.0) also decodes VP9 and AV1. Linux drives them with downloaded firmware and Mesa's VA-API. A third-party decoder can plug into VideoToolbox, as Windfall's does for the newer cards.
