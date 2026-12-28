# Licensing

This repo is **GPL-3.0-or-later** ([LICENSE](LICENSE)), with one exception: code that gets linked into Apple's kernel or Apple processes is **MIT**.

| Where the code runs | License | Why |
|---|---|---|
| Loader (`loader/`), harness, docs, tools | GPL-3.0-or-later | Standalone programs |
| Kexts, EL1 shim, xlate patches, Metal/GPU plug-ins (anything linked into the kernelcache or an Apple process) | MIT | Matches Malum upstream so it can be contributed there, and avoids GPL code linked into Apple's proprietary binaries |

Every new source file starts with an SPDX line: `SPDX-License-Identifier: GPL-3.0-or-later` or `SPDX-License-Identifier: MIT`.

## Dependencies

| Component | License | Use | Status |
|---|---|---|---|
| [Project Malum](https://github.com/Cam396/ProjectMalum) | MIT (© 2026 cam396) | Files copied into [malum/](malum/README.md) with its license; submodule for reference only | OK |
| Malum's `patches/` (ravynOS/XNU, hfsprogs) | APSL-2.0 | Not used here | ⚠️ APSL-2.0 is GPL-incompatible: never copy into GPL files |
| Malum's `patches/` (QEMU) | GPL-2.0(-or-later) | Not used here | Don't copy GPL-2.0-only code |
| Malum's EFI loader patch (ravynOS/EDK2) | BSD-2-Clause-Patent | Possible reference for the loader | OK with GPLv3 |
| Mesa (Gallium, llvmpipe, NIR) | MIT | CPU rendering and radeonsi: fetched at build time by [malum/altra-gpu](malum/altra-gpu/README.md) and Windfall, with Windfall's patches | OK |
| HakiOS's AIR front end, from [DarwinTV](https://github.com/elkir0/darwintv) | MIT for `tools/gpu/air` | Same | OK. Use only that folder |
| Zig | MIT | Cross compiler for the same build | OK |
| LLVM | Apache-2.0 WITH LLVM-exception | Malum toolchains, llvmpipe | OK with GPLv3 |
| gnu-efi | Mostly BSD-3-Clause; a few files BSD-4-Clause, one LGPL-2.1+ | Loader: two objects and headers | OK (below) |
| HPL 2.3 (netlib) | BSD-style with an advertising clause (University of Tennessee) | Benchmark: downloaded and checked by `bench/hpl/build.sh`, never committed | OK as a separate program; see below |
| OpenBLAS 0.3.34 | BSD-3-Clause | Benchmark: downloaded and checked by `bench/hpl/build-openblas.sh`, never committed | OK |
| System76 logo, from [system76/thelio](https://github.com/system76/thelio) | CC BY-SA 4.0 | In the picture of the Thelio Astra in `machines/astra/`, which is therefore CC BY-SA 4.0 too, not GPL or MIT ([notice](machines/astra/LICENSE.md)) | OK as a separate file; keep the notice with every copy. No trademark license comes with it |
| macOS (IPSW, kernelcache, DeviceTree, TrustCaches) | Apple proprietary | Supplied by the user at build time | Never commit, never distribute built images |

## Flags

- **gnu-efi:** BSD-4-Clause (advertising clause) is GPL-incompatible. `MalumAmpere.efi` links only `crt0-efi-aarch64.o` (BSD-2-Clause or GPL-2.0+) and `reloc_aarch64.o` (BSD-3-Clause), with the BSD-3-Clause linker script. Don't link `libefi` or include `protocol/efidbg.h` (BSD-4-Clause) without rechecking gnu-efi's `debian/copyright`.
- **Linux kernel:** GPL-2.0-only, incompatible with GPLv3 and MIT. Linux drivers (ACPI, GICv3/ITS, PCIe, NVMe, amdgpu) may be read for **register facts only**; write our own code. Malum already notes this in `pcie_bcm2712.*`.
- **XNU / ravynOS / Apple open source:** APSL-2.0. Read for understanding; don't copy code into this repo. The kext's declarations of `SecureDTLookupEntry`, `SecureDTGetProperty`, `IORegistryEntry::fromPath` and `getProperty` (`malum/malum-kext/vma2_kpi.hpp`) are signatures, facts read from `pexpert/device_tree.h` and `IORegistryEntry.h`, written fresh.
- **ACPICA:** dual BSD-3-Clause / GPL-2.0. If used, take it under BSD-3-Clause. A small parser of our own is simpler.
- **Pectin (Cosmo/pectin):** MIT since at least commit b428f5c (2026-12-17). Its code may be copied with its notice; its `air_stitch.c` and `air_stitch.h` are copied unmodified, with its LICENSE, into `malum/altra-gpu/pectin/`; otherwise only ideas are used (the kext lock order in `malum/malum-kext/nvme_bcm2712.cpp`).
- **Apple Kernel Debug Kit (26B131):** Apple-licensed; the copy used came from Dortania's mirror ([KdkSupportPkg](https://github.com/dortania/KdkSupportPkg)), checksum matching the release. It stays outside the repo. Only facts are taken from it: symbol addresses, array sizes and struct layouts of `kernel.release.vmapple`.
- **HPL:** its advertising clause makes it GPL-incompatible, so none of its code is in this repo; `xhpl` is a separate program built from the downloaded source. Our headers and one-rank MPI (`bench/hpl/`, MIT) are written from the C, POSIX and MPI interfaces. Materials that mention HPL carry its acknowledgement ([docs/HPL.md](docs/HPL.md)).
- **Ampere documentation:** use only public documents. No NDA material in code, comments or docs.
- **Apple binaries:** patch scripts may carry the short "expected original bytes" needed to verify a patch site, as Malum's do. No larger Apple code or data in git. Logs stay git-ignored; quote only a few lines in PRs.

## Clean-room rules

1. Facts (register addresses, bit layouts, ABIs, offsets in the user's kernelcache) come from public specs, our own measurements, or reading other code for facts. Each one gets a comment citing its source.
2. Code is written fresh. Never paste or line-by-line translate code from a project whose license we can't use.
3. When an idea comes from a specific project, credit it in the commit message or a comment.
4. Unsure? Open an issue tagged `licensing` before merging.
