<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Handoff: the Altra's Polaris GPU stack, for the Windfall merge

> **Done (M16, 2026-12-21).** The Astra now builds its GPU stack from Windfall (`malum/windfall`), and the copies this page names (`pectin/amdgpu/`, `pectin/polaris/`, `polaris_accel.*`, the radeonsi files) are gone from this repo. The page stays as the record of what the Altra brought to the merge; the paths below are as they were at `master` after PR #59.

The owner is merging the GPU driver work done here, for macOS on the Ampere Altra (this repo, built on Project Malum), with pectin's work for macOS on the Raspberry Pi 5. This page lists what the Altra's stack has and why, so the merged driver keeps it, and how to check it on the Astra. It describes this repo at `master` after PR #59. Every claim cites a file, a run in [BRINGUP-LOG.md](../BRINGUP-LOG.md), or both.

## In short

- **Where our pectin code came from.** We copied pectin's Polaris code from the owner's fork, branch `claude/project-thread-463tfg`, at `58abd00`, and the stitchable-function reflection from `0e524ef`. The Pi branches have moved on since (`claude/project-thread-ow6mxk` was at `d3a6bc8` on 2026-12-21). Diff our copies against `58abd00` to see exactly what the Altra changed. Our README lists each change: [malum/README.md](../../malum/README.md).
- **WindowServer draws with different engines on the two machines.** On the Altra, WindowServer's renderer is Mesa's radeonsi (`malum_gpud.macsi`), through our `ac_windfall_drm.c`. Apps get pectin's `WindfallMetal` compute device. The Pi branch has its own WindowServer path (`graphics/polaris/mfws_polaris.c`, `graphics/metal/polaris_rx.inc`); I have not read it. Deciding which renderer the merged driver uses is the first decision of the merge.
- **What breaks most easily in a merge:**
  - The kernel's class registration order, with its lock (question 11's panic).
  - Machine addresses: they must come from the machine config, never be compiled in.
  - No Snoop must be off.
  - Buffers that need 32-bit addresses must live in host RAM ("LOW32").
  - The VRAM aperture is mapped as Device memory.
  - The tile-mode table must be rewritten at start.
  - The memory clock must be pinned at its top level on the Altra. On the Pi, the RX 580 dropped off the bus with it pinned. This is a per-board choice that the merged driver has to keep.
- **The Pi 5 must stay byte-identical** in everything this repo builds for it ([CLAUDE.md](../../CLAUDE.md)). The Altra-only code is behind `TARGET_ALTRA`.

## How the Altra's stack fits together

```text
boot:  loader keeps 256 MiB below 4 GiB free → kext lists the card (gpu_pci_altra) and publishes WindfallAccelerator
       → local.malum-polaris: windfall-amdgpu post, SMU firmware, GFX ring, HDMI mode
desk:  WindowServer → Malum Metal plug-in (MalumAltraMetal.m, Malum's MalumV3DMetal.m at e7290ca) → shared ring → malum_gpud.macsi → radeonsi
       → ac_windfall_drm.c → WindfallAccelerator (one GFX ring, VMID 0) → RX 460 → HDMI (GPU direct)
apps:  Metal app → WindfallMetal.bundle (compute only, headless) → windfall-aco kernels → the same ring
```

## Kernel side (`malum/malum-kext/`, linked into Apple's kernel: MIT)

| File | What it does on the Altra | Why it matters, with evidence |
|---|---|---|
| `gpu_pci_altra.cpp`, `.hpp` | Lists the PCIe GPU as 00:01.0 on its bridge, from a read-only copy of its config space, and names its slot. Checks the BARs against `machines/NAME.conf`, turns on memory decode and copies the option ROM. Turns on bus mastering only if the segment's SMMUv3 passes DMA untranslated (CR0.SMMUEN 0, GBPA not aborting). Clears PCIe DevCtl Enable No Snoop. | macOS's PCI families can't see the Altra's ECAM, so the card is shown through a nub. Nothing about the machine is compiled in. That's a project rule, and it lets other Altra machines work. With VMID 0, nothing marks a page snooped, and No-Snoop reads missed the CPU's writes (boots 35–37: `m13-low32`, `m13-nosnoop1/2`). |
| `polaris_accel.cpp`, `.hpp` (from pectin `58abd00`) | Always an `IOAccelerator`, never an `IOGPU`, so WindowServer keeps Malum's device; `WindfallMetal` is headless. The user client adds: the register BAR (root only), the ROM copy, an IDS selector, and MIRROR (root only). The handoff reads the VRAM size. | WindowServer would otherwise pick a device that can't draw. |
| same, `prepare()` | Loads `com.apple.iokit.IOGraphicsFamily` first, then registers its classes while holding OSKext's lock. | HARDWARE.md question 11: a kernel data abort in `OSMetaClass::addInstance` when the accelerator was published before IOGraphicsFamily loaded. It hit 2 of 31 boots with that order and 0 of 45 without. Fixed in PR #56, boot 88 (`m13-kextload-20261220-200112`). |
| `kext_lock_altra.hpp` | The OSKext-lock guard. | `kOSKextLockVa = 0xfffffe000ac7cb08` is `OSKext::sKextLock` in **26B131 only** (it has no symbol). Find it again for any other macOS build. |
| `graphics_altra.cpp` | Copies the RAM framebuffer to the VGA, or the frames that Windfall's VGA call brings. Hosts the accelerator for the Metal plug-in. MIRROR copies frames to the card's scanout. Draws WindowServer's cursor with the card's hardware cursor (VRAM +60 MiB, 128×128). Points CRTC0 at the surface tagged `MalumScanoutSlot` when that framebuffer is swapped in. | GPU-direct HDMI at 57–60 fps (PR #45, boot 57). |
| `build_malum_kext.py --altra` | Adds `-DTARGET_ALTRA -ffixed-x18`. | XNU owns x18: it can change at any interrupt. |

## Memory and DMA (the Altra's facts; the Pi's PCIe differs)

- **Host window.** The loader keeps 768 MiB of RAM below 4 GiB free (`GPU_DMA_SIZE`). The GPU reaches it through its memory controller's AGP aperture: GPU address = physical address. The system aperture must cover it too (boot 22, `m13-hostdma1`). XNU maps it write-back only when `pmap-io-ranges` lists it (boot 23, `m13-hostdma2`). Through that mapping, both coherency checks passed: **the Altra's PCIe snoops the CPU caches, so no cache maintenance is needed.** CPU readback runs at 10–14 GB/s, against 78 MB/s from VRAM. The BCM2712's PCIe is not coherent, so the Pi needs cache maintenance where the Altra skips it.
- **VMID 0, no GPU page tables.** A buffer's GPU address is its VRAM's MC address. Each process takes a 1 GiB block of VRAM (`AC_WINDFALL_HEAP_MB`), starting at 64 MiB. Scanout buffers sit at VRAM +16, +24 and +32 MiB, and the cursor at +60 MiB. `windfall-amdgpu`'s `gfx8.cpp` moves VMID 0's flat apertures above the host window.
- **LOW32.** Buffers that need a 32-bit address live in the host window by default (`address32_hi` 0). Left in VRAM, the desktop hangs (boots 30–34, 38). `AC_WINDFALL_LOW32=0` restores the old placement.
- **The VRAM aperture is Device memory** in XNU, even when write-combining is requested.
  - Aligned stores run at 1.3 GB/s; reads manage at most 78 MB/s.
  - An unaligned access or `DC ZVA` raises SIGBUS. `vram_fixup.c` catches those and replays them one byte at a time. `mesa.patch` keeps SIGBUS unblocked in Mesa's threads, since a blocked synchronous SIGBUS re-faults forever.
  - Stores are posted, so the shim reads the aperture back before each submission.
- **Tile modes.** The shim rewrites the whole 48-entry tile-mode table at start, as root. Until that happens, the CB writes 1D-tiled render targets linearly (boot 38, `m13-replay1`).
- **DCC and 2D tiling are off.** They pass on Linux but fail on macOS (boots 17–21).
- **Memory clock.** Not held any more since Windfall 840e0e5 (`m14-580-18`); the history: `astra-polaris start` ran `windfall-amdgpu clocks --mclk-level max`. At DPM's 300 MHz, the VRAM-to-VRAM blit into the scanout starved the display FIFO, and HDMI repeated one line to the bottom of the frame (boots 49–56). **The opposite holds on the Pi with the RX 580:** pectin `58abd00` made the pin opt-in (`PECTIN_PM_MCLK_HIGH=1`) because the card dropped off the bus with it. Keep it a per-board setting, and check it again when the RX 580 moves to the Astra (ROADMAP M14).
- **No interrupts.** No PCIe interrupt has reached XNU yet on the Altra (HARDWARE.md question 8), so fences and vblank are polled. About 5% of frames take two refreshes because of that (ROADMAP "GPU, after M13").

## User side (now in Windfall: `radeonsi/`, `renderer/`; MIT)

| Piece | Altra specifics |
|---|---|
| `ac_windfall_drm.c` | Mesa's `ac_linux_drm.h` implemented over `WindfallAccelerator`. Command buffers go in order to the one GFX ring; fences and syncobjs are its sequence numbers. There are no SDMA, compute or video rings. A freed buffer waits for the GPU to pass the last submission. |
| `si_probe` and `DEVICE-REV.rec` | radeonsi's start-up queries replay amdgpu's answers, recorded on the Astra's Linux (`astra-polaris record`) into `build/polaris/DEVICE-REV.rec`. That's `67ef-cf.rec` for the RX 460; recordings follow the PCI ID (PR #46). Each new card needs its own recording. |
| `mac_stubs.c` | Fails the libelf, legacy radeon and dma-buf calls that radeonsi links against but never makes. |
| `mesa.patch`, `air.patch` | Mesa `a2ca0acb`. HakiOS's AIR front end, from DarwinTV `14c2b489`. The radeonsi binding: Metal buffer n goes to constant slot n + 1; there is one variable per texture or sampler index; empty slots get placeholders. A render pipeline may have no fragment function. |
| `malum_gpud.c`, `malum_gpu_proto.h`, `MalumAltraMetal.m` | Features are negotiated at `MG_HELLO`, so different builds still talk. `MG_CAP_RING` is a 32 MB shared ring (XNU's 8 KB FIFO cost about 13 ms a frame). `/private/tmp/malum-gpu.sizes` and `MG_CAP_SAME` cut Safari's data from about 9 MB to 0.8 MB a frame. Without `MALUM_GPU_SYNC`, the renderer waits only at present. |
| GPU-direct scanout | `MALUM_GPU_SCANOUT=16 MALUM_GPU_SCANOUT_ONLY=1`, with three scanout buffers, so a frame is never written into the buffer on screen or the one waiting for vblank. |
| `pectin/amdgpu/` (from `58abd00`) | A macOS backend (`malum_iokit.h`, `IOKit.tbd`) and a Linux sysfs backend. Commands `post`, `mirror`, `mirror-off` and `regs`. Refuses chips other than Polaris 10 and 11, by amdgpu's PCI ID lists in `pm/pectin_pm.h`. Check that the RX 580 (`1002:67df`) passes that list before M14. |
| `pectin/polaris/device.m` (from `58abd00`) | Gives Apple's own processes no device (`PECTIN_POLARIS_SYSTEM`; boot 58). Answers `targetDeviceArchitecture`. Builds on the Astra's Linux with zig and lld; the arm64e slice comes from Malum's converter. |
| `local.malum-polaris.plist`, `altra-setup/polaris-boot.sh` | Start the card, its HDMI mode and the renderer at boot. llvmpipe takes over if the card fails. |

## Other limits the merge inherits

- Apps' Metal device is compute only, so CoreImage-drawn icons can be blank ([malum/altra-gpu/README.md](../../malum/altra-gpu/README.md#known-limits)).
- The Safari seam on the Geekbench result page is already in WebKit's CPU-painted tiles (boot 89), so it's not a renderer bug.
- Cinebench's window is blank because `WindfallMetal` can't make textures from an IOSurface. Geekbench Metal gives a valid score on the RX 580 since Windfall PR 30 ([BENCHMARKS.md](../BENCHMARKS.md#notes)).

## Rules carried over

- **Licenses.** MIT for anything linked into Apple's kernel or processes; GPL-3.0-or-later by default ([LICENSING.md](../../LICENSING.md)). Linux code under GPL-2.0-only, and APSL code, are off limits. amdgpu's powerplay and `atom.c` are MIT. GPU firmware is downloaded, never committed. Recordings and Apple's shader libraries stay out of git.
- **Evidence.** Every boot result gets a log in `logs/` and a row in [BRINGUP-LOG.md](../BRINGUP-LOG.md). Nothing about the machine is compiled in.

## Acceptance on the Astra

Run these after the merged driver is packed (`harness/astra-pack --macos --desktop`), then boot with `astra-cycle` and run `astra-desktop`, `astra-polaris install`, `astra-polaris start`:

| Check | How | Pass (RX 460, today) |
|---|---|---|
| Card starts, no panic, several boots | Serial log: `[ALTRA-GFX] display ok, accelerator ok`, no `panic(cpu` | Boot 88 had the risky order and did not panic. |
| radeonsi checks | `si_probe.mac` | All pass with DCC and 2D tiling off. |
| Desktop on the GPU | `astra-polaris boot MALUM_GPU_SCANOUT=16 MALUM_GPU_SCANOUT_ONLY=1`, then reboot | Desktop correct on HDMI from boot. |
| Speed | `test/move.js`; `test/scroll.html` in Safari; `present times` in `/var/log/malum_gpud.log` | Window move 57–58 fps (llvmpipe 30); Safari 59–60 ([METRICS.md](../METRICS.md)). |
| Compute | `windfall-amdgpu client-run fill.paco --check fill-buffer` as a user | Passes (`m13-polaris2-20261219-000831`). |

This session can run these on the Astra, as boots on a branch of this repo, once the merged code is ready.

## Aside: NVMe

Pectin's NVMe driver (`drivers/storage/nvme/`, `Cursor::execute`) runs one command at a time, as Malum's did here. PR #59 moved the Altra to up to 63 commands in flight: 8,300 → 167,796 random-read IOPS at 32 threads, and faster than Linux at one thread ([BENCHMARKS.md](../BENCHMARKS.md#nvme)). The slot design (command IDs, per-slot PRP lists, waiters that reap for everyone) would carry over to the Pi 5. Dropping cache maintenance would not, since the BCM2712's PCIe isn't coherent.
