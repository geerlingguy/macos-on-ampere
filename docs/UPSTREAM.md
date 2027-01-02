<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# What could go upstream

Our changes in [malum/](../malum/README.md), sorted into general fixes, Altra support and local-only ([ROADMAP](../ROADMAP.md#upstream)). Sending anything needs the owner's OK.

Compared on 2026-12-22 by reading the code; nothing was built or booted for this list:

| Tree | Commit |
|---|---|
| This repo | `8b0510a` |
| [Project Malum](https://github.com/Cam396/ProjectMalum) `main` | `f67b762`; the NVMe row was checked again at `0befe54`, where our copies came from then; they are at `9e7ee66` since 2026-12-26, the EL1 shim and its parts at `6f631a6` since 2026-12-30 (some files at `e7290ca`) |
| [pectin](https://github.com/Cosmo/pectin) | `fe76fc6` |
| [DarwinTV](https://github.com/elkir0/darwintv) | `be9fb79` (`tools/gpu/air` unchanged since our pin, `14c2b48`) |
| [Windfall](https://github.com/geerlingguy/windfall) `master` | `6200219` |
| Mesa `main` | fetched 2026-12-22 |

## General: could be offered now

| Change | Ours | Offer to | Why | Before sending |
|---|---|---|---|---|
| Stop the NVMe controller before freeing its queues when setup fails | Malum has its own since `b29dace` | pectin | It frees the queues with the controller possibly still enabled, so a late completion can be written to freed memory | Point to Malum's version, which also takes Bus Master away; ours is gone. The failure path has not been tested on hardware |
| Set `VTTBR_EL2` to 0 on every CPU and clear stale EL1 TLB entries | `el2_setup_cpu()` in `malum_el2.c` | Malum, pectin | Neither sets it. Its VMID tags EL1 TLB entries even without stage 2, is unknown after reset, and broadcast invalidations only reach CPUs with the same value ([KERNEL.md](KERNEL.md)) | Correct by the architecture, but no known Pi 5 failure: it may always reset to 0 there. On the Astra it was not the only cause of the M6 hang (`m6-smp8`). Boot a Pi 5 |
| Compile from a copy of the shader, so the disk cache finds every variant | `lp_bld_nir_soa.c` in Windfall's `radeonsi/mesa.patch` | Mesa (llvmpipe) | `main` still changes the shader that variants share | Rebase on `main`, run Mesa's own tests |
| Flush, don't wait, when a fragment shader samples an earlier pass | `lp_state_sampler.c`, same patch | Mesa (llvmpipe) | `main` still waits | As above; Mesa may want proof that scene order is guaranteed for shared resources |
| Imageblock size separate from the threadgroup size | `air_intrinsics.c`, `air_metal.c`, `nir_air.h` in Windfall's `radeonsi/air.patch` | DarwinTV | It still uses the threadgroup size | Split out of `air.patch`, which mixes it with radeonsi support |
| 16-bit image loads and stores on llvmpipe | `lp_image_16bit_instr()` in `air_metal.c`, same patch | DarwinTV | Halves stored to an image made invalid LLVM code | Same |

On 2026-12-22, before `b29dace`, no pull request in either repo has the NVMe or `VTTBR_EL2` change: the head of every one, open or closed, was checked. pectin #25 changes the same NVMe driver but not its failure path. pectin once set `VTTBR_EL2` in an optional stage-2 mode, which its #30 removed.

The last four rows are in Windfall now, not in `malum/`; they are here because the roadmap listed them.

## Already upstream: drop our copy at the next Malum sync

| Change | Upstream |
|---|---|
| Check that an address is in RAM before the EL1 shim asks `phystokv` for its alias, so an emulated access to a graphics card's memory doesn't panic macOS | Malum `265f1f2` ([#58](https://github.com/Cam396/ProjectMalum/pull/58)). Sent to pectin too ([#71](https://github.com/Cosmo/pectin/pull/71)) |
| Ask the add-on's bundle for a device in apps too | Malum `c38d1c0` ([#59](https://github.com/Cam396/ProjectMalum/pull/59)); pectin's version is its #61 |
| Up to 63 NVMe commands in flight, TRIM and flush in slots, sleeping waiters, retry after a reset, `malum_nvme_pollers` | Malum `648eb02`, `ed068ef`, `e3d8082`, `812f9a8` (from our Malum PR 38). Upstream moved the slots to `nvme_io_slots.hpp`, with a host test. pectin has its own, driven by interrupts |
| `tests/test_el1_simd.py`, `tests/el0_simd_probe.c` | Malum `09bf7af`, `64772d0`. The probe is identical; take upstream's test, which follows its new `fp_fast_emulate` |
| `-ffixed-x18` for kernel code | Malum `49f06a3`, pectin (`kernel/interfaces/build.py`). Already in our base, so `--altra` passes it twice |
| en0 as primary interface, `effective-production-status-ap`, `-engineering_sample_hide_status` | Malum `b576465`, `4c51467`; pectin has all three. `sysinfo_altra.cpp` stays, because en0 here is another driver's |
| Disabling `imagent`, `axassetsd` and `intelligenceflowd` | Malum's `build_nvme_image.py` (`IDLE_AGENTS`). `desktop.sh` still needs its own list, because we don't use that script |
| Setting the xART role | Malum's `apfs_xart.py`, from pectin. Ours edits a partition from Linux, theirs an image file |
| Mesa: thread barrier fix, `streaming-load-memcpy` labels | Fixed on Mesa `main` |

## No longer worth sending

- **The GPU daemon changes** (manifest lines cut at 48 words, pipelines without a label, compute kernels, mip levels, image block sizes). Malum doesn't build `malum_gpud` any more, and its `malum-metal/README.md` says not to start it. Ours lives on in Windfall.
- **Skipping swaps of an unchanged frame** in `iomfb_pi5.cpp`. Malum replaced that file with `display_bcm2712.cpp`, which already returns early when the picture on screen is swapped again.

## Altra support: moving to Malum

Malum's maintainer asked for the Astra as a board on 2026-12-30 ([issue 224](https://github.com/geerlingguy/macos-on-ampere/issues/224)), in small pull requests. This repo stays the place for experiments.

- **First part:** start from UEFI with a serial console on up to 32 cores, and read the NVMe drive. It's [in Malum](https://github.com/Cam396/ProjectMalum/pull/151) since 2026-12-31 (`520a31e`). Apple's Base System gets to a root shell with it (`thelio-astra-3`).
- **Second part:** writing to the one drive that is named by its serial number. In Malum since 2026-12-31 ([155](https://github.com/Cam396/ProjectMalum/pull/155), [157](https://github.com/Cam396/ProjectMalum/pull/157)). An installed macOS starts with it (`thelio-astra-4`).
- **More cores and the clock:** in Malum since 2026-12-31: 64 cores ([159](https://github.com/Cam396/ProjectMalum/pull/159)), up to 126 ([161](https://github.com/Cam396/ProjectMalum/pull/161)), and the clock ([163](https://github.com/Cam396/ProjectMalum/pull/163), `thelio-astra-13`).
- **USB:** in Malum since 2027-01-01 ([162](https://github.com/Cam396/ProjectMalum/pull/162), [164](https://github.com/Cam396/ProjectMalum/pull/164), `thelio-astra-14`).
- **128 cores:** in Malum since 2027-01-01 ([165](https://github.com/Cam396/ProjectMalum/pull/165), `thelio-astra-12`). It has the places of YeetTeamYT's ticket-lock patch (MIT, [#150](https://github.com/geerlingguy/macos-on-ampere/pull/150)) and names them, because it isn't our own work.
- **Network:** the I210 is in Malum since 2027-01-01 ([172](https://github.com/Cam396/ProjectMalum/pull/172), `thelio-astra-15`).
- **SFP28:** the driver is in Malum since 2027-01-01 ([175](https://github.com/Cam396/ProjectMalum/pull/175)). Joined frames and the send thread followed on 2027-01-02 ([176](https://github.com/Cam396/ProjectMalum/pull/176)). Both are tested together (`thelio-astra-17`).
- **License:** what goes there is MIT, so only code that is wholly ours can go. The 128-CPU ticket-lock work by TheContentMaker3000 is not included.
- **Graphics:** the card code stays in Windfall. Malum only gets what an add-on driver needs from the board, through its own `core/kext/addon_slot.h`, as Malum's maintainer asked on 2027-01-02. New members of `struct addon_host` go at the end, after those that pectin already has. The slot's call with the card's place is written but not run on the Astra yet; the display hand-off is open.

Here, each part builds only with `TARGET_ALTRA` or `--altra`:

| Part | Files |
|---|---|
| EL2 stub: handoff from the loader, GICv3 virtual interrupts, CPU IDs by redistributor, 128 CPUs, watchdog sampler | `malum_el2.c`, `malum_el2.S`, `malum_handoff.h` |
| Packer, machine config, more than 32 CPUs | `pack_altra.py`, `machine_conf.py`, `xnu_cpus.py`, `xnu_psets.py` (more than 64), `tests/test_pack_altra.py` |
| Kext build and entry | `build_malum_kext.py`, `malum_pi5_entry.cpp`, `malum_platform.hpp`, `altra_machine.hpp`, `gen_vma2_kpi.py`, `vma2_kpi.hpp` |
| NVMe: finding the drive by ECAM, the SMMU check, No Snoop off instead of cache maintenance | `nvme_bcm2712.cpp` |
| USB through Apple's driver on a cache-coherent controller | `usb_altra.cpp`, `apple_usb_patches.py` |
| Display and GPU | `graphics_altra.cpp`, `display_altra.hpp`, `gpu_pci_altra.*`, `kext_lock_altra.hpp`, `iomfb_pi5.cpp` |
| System information | `sysinfo_altra.cpp` |

`xnu_cpus.py` (moves XNU's per-CPU arrays) is the part another machine with more than 32 cores could use as it is. It holds offsets for build 26B131 only.

## Local-only

- `altra-setup/setup.sh`, `desktop.sh`, `polaris-boot.sh`, `build-tools.sh`, `set_xart_role.py`, `libSystem.tbd`: our install and boot steps. Malum has its own installer.
- `altra-setup/iconwarm.sh`: works around our renderer's cold shader cache.
- `altra-setup/usb_ethernet.c`: the AX88179 driver. It isn't tied to the Altra, but neither project needs it on a Pi 5, and it is still being debugged (USB drops). Look again once it is stable.
- `altra-gpu/`: the llvmpipe build and its launchd jobs.
- The one-drive serial check in `nvme_bcm2712.cpp`: it protects this machine's Linux drive.
- The Neoverse N1 tuning in `mesa.patch`.

## Our pectin pull requests

Checked on 2026-12-25 against pectin `main` at `9eafbae`. All of them are on `main`:

| PR | On `main` as |
|---|---|
| #22 USB startup keystore | `8848b68` and `bcdf52c` |
| #24 Geekbench Browser | Separate commits |
| #25 63 NVMe commands in flight | pectin's own version, driven by interrupts |
| #31 Slot for add-on drivers, which Windfall's Pi 5 package needs | `9b4d8ba` |
| #37 Display sharing with add-ons | `72c8b22` |
| #39 Flip count and cursor size for add-ons | `d3a2895`, `8f4ce31` |
| #40 Stricter display sharing for add-ons | `a5f8214` |
| #41 Real grid size in Metal kernels | `53f703c`. Windfall has its own fix |
| #45 Desktop back on the GPU after failed jobs | `b47af63` |
| #47 Argument buffers and what else Weather needs | `3a504ca`, `9c81f60`, `5584d00` |
| #48 Desktop without a monitor on the Pi, at the size of the card's monitor | `c07baac` to `e84cba8` |
| #53 A mapped page behind every V3D buffer | `bd2f237` |

These fixes are for the Pi 5's display driver, NVMe driver, GPU driver and Metal plug-in. Nothing in `malum/` changes with them.

## Suggested order

1. The NVMe teardown fix to pectin: smallest, and the reason is plain from the code.
2. `VTTBR_EL2` to both, described as a precaution.
3. The two llvmpipe changes to Mesa, and the two DarwinTV ones.
4. Altra support, in small parts (see above). It doesn't wait for 1 to 3.
