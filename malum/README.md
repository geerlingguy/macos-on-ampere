# Malum files for the Altra

The parts of [Project Malum](https://github.com/Cam396/ProjectMalum) this repo builds, plus the Altra target. What went upstream, and what still could, is in [docs/UPSTREAM.md](../docs/UPSTREAM.md).

- **Source:** `0befe54` on Malum's `main` (2026-12-22), imported byte for byte in its own commit, at the same relative paths. Files Malum has since replaced or deleted, which the Altra still uses, stay at `e7290ca` (2026-12-15), as the table says.
- **License:** MIT, © 2026 cam396 ([LICENSE](LICENSE)). Our additions here are MIT too.

| File | Status |
|---|---|
| `malum-xlate/malum_el2.c`, `malum-xlate/malum_el2.S` | Modified: `TARGET_ALTRA` added; Pi 5 and QEMU builds stay byte-identical. The Altra also gets Malum's page-sized TLB flushes (`tlb_pages.h`, off with boot-arg `malum_tlb_pages=0`) |
| `tests/test_el1_simd.py`, `tests/el0_simd_probe.c` | New: Malum's emulation of FJCVTZS, SHA-3 and FRINT32/64 on the saved registers (`el0_translate.h`, which the Altra uses unmodified) against exact models of the Arm pseudocode, on the host (natively, or under `qemu-aarch64`) and on macOS. Since Malum's `de956bf` nothing is skipped |
| `malum-xlate/malum_handoff.h`, `malum-xlate/pack_altra.py`, `malum-xlate/xnu_cpus.py`, `malum-xlate/xnu_psets.py`, `tests/test_pack_altra.py` | New |
| `malum-xlate/xnu_ticket.py` | New: ticket locks for 128 CPUs, by YeetTeamYT ([#150](https://github.com/geerlingguy/macos-on-ampere/pull/150)) |
| `tests/ticket_locks.c`, `tests/test_ticket_locks.py` | New: runs the kernel image's own lock functions with that patch, on arm64 with `MALUM_KERNELCACHE=PATH` (`vma2_arm64_e.img`), else skipped |
| `malum-xlate/malum_el1_shim.c`, `malum-xlate/inject_el1_shim.py` | Modified: `--rosetta-timebase` added, which fits Rosetta 2's runtime to the Altra's 25 MHz counter as its pages are read in ([docs/ROSETTA.md](../docs/ROSETTA.md)). Without it the shim stays byte-identical |
| `malum-xlate/rosetta_timebase.h`, `tests/test_rosetta_timebase.c`, `tests/test_rosetta_timebase.py` | New |
| `malum-kext/nvme_bcm2712.cpp`, `malum-kext/malum_pi5_entry.cpp`, `malum-kext/malum_platform.hpp` | Modified: `TARGET_ALTRA` added. It builds only the NVMe driver. Malum's driver has our command slots and `malum_nvme_pollers` since its #38 and #39; what is ours is finding the drive through ECAM, the SMMU and serial checks, No Snoop off instead of cache maintenance, no mapping of a request's buffer while the DMA is coherent, and the serial check before the drive gets any memory. The entry also answers `boot_device.cpp`'s question about a network disk (no), and sets the trap census' shim flags, which Malum's EL1 shim reads. Pi 5 objects stay byte-identical |
| `malum-kext/build_malum_kext.py` | Modified: `--altra` added, which builds the Altra's sources plus Malum's NVMe SMART, boot device, OSMetaClass lock, trap census and status ones, and skips the Pi 5's `sysctl_hv_vmm_present` (Bluetooth) and `halt_all_cpus` hooks |
| `malum-kext/apple_usb_patches.py` | Modified: `altra` option, which skips the Pi 5's DMA and cache hooks |
| `malum-kext/iomfb_pi5.cpp` | At `e7290ca`; Malum replaced it with `display_bcm2712.cpp` in `d8c6711`. Modified: no Pi firmware calls with `TARGET_ALTRA`, and a swap of the same surface with the same unlock seed and cursor is skipped, and a frame the card page-flips is composed for VGA by the VGA's own copy thread, 30 times a second, so no swap waits for it. On the Altra it also offers the modes of the monitor on the card, which Windfall's `display-watch` reads and sets, and scales the desktop to the VGA's size |
| `malum-kext/graphics_altra.cpp` | New: RAM screen, or the frames the card copies to host memory, written to the VGA, and the accelerator for the Metal plug-in. Follows Malum's `display_bcm2712.cpp` and `malum_v3d_service.cpp` |
| `malum-kext/gl_surfaces_altra.hpp` | New (MIT): OpenGL windows on the card. Passes two of IOGPUFamily's own user clients (window surfaces and OpenGL drawables) on from our accelerator, only on the kernel whose offsets were read, and only with the boot argument `malum_opengl=1`, which `pack_altra.py` adds when the payload trusts a Metal plug-in that has `newGLDrawable` |
| `malum-kext/kext_lock_altra.hpp` | New: the OSKext lock guard `graphics_altra.cpp` had, shared with `polaris_accel.cpp`. It takes Malum's `kpi_OSKext_sKextLock`, which `osmetaclass_lock.cpp` now also takes around class registration; the lock is recursive |
| `malum-kext/sysinfo_altra.cpp` | New: sets `effective-production-status-ap` to 1 in `/chosen` (boot-arg `malum_devfused=1` keeps the booted 0) and `IOPrimaryInterface` on en0, so Geekbench Browser keeps the Astra's results; `pack_altra.py` also always boots with `-engineering_sample_hide_status`. Same idea as Project Malum `b576465` for the Pi 5, written for the Astra |
| `malum-kext/usb_altra.cpp` | New: the Astra's USB controller for Apple's driver. The method is Malum's `docs/APPLE-USB-STACK.md` |
| `malum-kext/i210_pci_altra.cpp`, `malum-kext/i210_pci.hpp`, `malum-kext/i210_altra.hpp`, `tests/i210_pci_test.cpp`, `tests/test_i210.py` | New: lists the I210 on the emulated PCI bridge for Apple's `AppleEthernetE1000.dext` ([docs/I210.md](../docs/I210.md)). What macOS's PCI code expects was read from Apple's IOPCIFamily source (APSL-2.0) and binaries, two register offsets from FreeBSD's `sys/dev/e1000` (BSD-3-Clause); no code copied |
| `malum-kext/gpu_pci_altra.cpp`, `gpu_pci_altra.hpp` | New: lists the PCIe GPU as 00:01.0 on that bridge, from a read-only copy of its config space, and names its slot for System Information. Then it checks the GPU's BARs against the machine config, turns on memory decode, copies the option ROM and publishes the accelerator |
| `windfall/` | Submodule: [Windfall](https://github.com/geerlingguy/windfall) (MIT), the Polaris driver shared with Pectin on the Pi 5, which replaced our copies of pectin's `polaris_accel.*`, `pectin-amdgpu`, pectin-aco, the `PectinPolaris` Metal device and the radeonsi winsys (`altra-gpu/pectin/`, `ac_pectin_drm.c`, `vram_fixup.c`, `mac_stubs.c`, `air.patch`, `mesa.patch` and their tests), as its `docs/MALUM-HANDOFF.md` describes. The kext builds `windfall/kernel/windfall_accel.cpp` with `windfall/hosts/malum/windfall_host_impl.hpp`; `astra-polaris build` runs Windfall's `amdgpu/build.sh malum`, `aco/build.sh`, `metal/build-zig.sh` and `renderer/build.sh` (the desktop's radeonsi renderer) |
| `malum-kext/display_altra.hpp` | New (MIT): the declarations of `graphics_altra.cpp`'s display functions that Windfall's glue and `iomfb_pi5.cpp` call, which `polaris_accel.hpp` held |
| `malum-kext/gen_vma2_kpi.py`, `malum-kext/vma2_kpi.hpp` | Modified: DeviceTree and IORegistry property reads, `IOSurface::getUnlockSeed` and what `gl_surfaces_altra.hpp` needs added, at the end of the table so the synthetic Pi 5 build keeps its addresses |
| `malum-kext/altra_machine.hpp`, `malum-xlate/machine_conf.py` | New: the machine's addresses and macOS drive, from `machines/NAME.conf` through the DeviceTree's `/chosen` |
| `malum-metal/` | Removed: the Metal plug-in, its build script and the renderer's source live in Windfall (`windfall/renderer/metal/`, MIT, with their origin in `windfall/renderer/PROVENANCE.md`). `altra-setup/build-tools.sh` builds the plug-in from there |
| `altra-gpu/` | New: builds Windfall's renderer source on llvmpipe for macOS, with patched Mesa and HakiOS's AIR front end (MIT), and `si_probe.linux` for `astra-polaris record`; the launchd jobs. `build.sh` re-applies Windfall's patches when they change. `local.malum-polaris.plist` and `altra-setup/polaris-boot.sh` (MIT) start the card and its renderer at boot. `org.windfall.video.plist` and `altra-setup/windfall-video.sh` (MIT) are the video service's job and the `windfall video` command |
| `altra-setup/` | New: setup of the full system on the NVMe, and `usb_ethernet.c`, a user-space driver for the AX88179 (register facts from FreeBSD's `if_axge.c`, BSD-2-Clause). The steps follow Malum's `build_nvme_image.py`; `desktop.sh` makes an account that logs in automatically and turns off WebKit's JIT for it; `iconwarm.sh` draws every app icon once per renderer build, so icon services doesn't keep placeholders; `warm-shaders.sh` compiles the desktop's shaders before a new renderer is installed; setting the xART role from Linux is [pectin](https://github.com/Cosmo/pectin)'s idea (MIT) |
| `tests/test_nvme_request_memory.py` | New: the NVMe half of Malum's `test_request_memory.py`, which also needs its SD driver, run for the Pi 5 and for the Altra's coherent DMA |
| `tests/` for Malum's own code (FlagM, FP, NEP, LSE2, PAC keys, TLB, AppleImage4, NVMe, AOT supplement), `tests/pi/`, `malum-xlate/insncheck/flagmscan.c` | Unmodified; see [docs/ROSETTA.md](../docs/ROSETTA.md) for `tests/pi/` |
| Everything else except this README | Unmodified |

To see our changes to Malum's files, with the submodule checked out at the source commit above (it is still pinned at `4c51467`, because the fork it points to doesn't have `0befe54` yet; `git -C third_party/ProjectMalum fetch https://github.com/Cam396/ProjectMalum main` gets it):

```bash
for d in malum-xlate malum-kext; do
  diff -r -x __pycache__ third_party/ProjectMalum/$d malum/$d | grep -v '^Only in third_party'
done
```

To run the tests (needs `gcc` on arm64 Linux; on x86-64 also `gcc-aarch64-linux-gnu` and `qemu-user`; `qemu-system-aarch64` for the EL0 vector test): `cd malum && python3 -m unittest discover -s tests`.

When importing another file or a newer Malum version, copy it unmodified in its own commit, then change it in the next, and update this page.
