# Project Malum → Ampere Altra Max (Thelio Astra) audit

> The first look at the port, from 2026-12-16, before macOS had booted. Kept as a record; [HARDWARE.md](../HARDWARE.md), [KERNEL.md](../KERNEL.md) and [BOOT-FLOW.md](../BOOT-FLOW.md) have what turned out to be true.

Audited `geerlingguy/ProjectMalum` @ `e7290ca` (main). Goal: reach a serial-console shell, then a framebuffer desktop, on the Thelio Astra.

## Summary

| Layer | Carries over? | Notes |
|---|---|---|
| `malum_xlate.py` (arm64e → v8.2 static translation) | **Yes** | Neoverse N1 = A76-class v8.2, no PAuth. Same rewrites apply. |
| Runtime user-space PAC rewriting (EL1 shim trap path) | **Yes** | Same ISA gap. |
| 16 KiB pages | **Yes, verify** | N1 supports 16K granule. EL2 stub already prints `ID_AA64MMFR0`; check TGran16 on first boot. |
| `malum_el1_shim.c` interrupt hooks | **Mostly** | Already has a GICv3 path (`has_gicv3_sysregs()` → stock vma2 GICR/ICC code). Stock vma2 *is* GICv3, so Altra is closer to stock than the Pi. |
| `malum_el2.c` EL2 stub | **Needs a board target** | Pi constants hard-coded (below). |
| `malum_pack.py` image + DT | **Needs a board target** | Linux `Image`-header blob loaded by Pi firmware at fixed PAs. Altra boots via UEFI. |
| `malum-kext` | **No (and must stay off)** | All BCM2712/RP1/V3D. Gated by `malum_pi5=1`, so it's inert if that arg is omitted. |
| `malum-metal` / `air2v3d` / `drm-xnu` | **No** | V3D only. Desktop would be CPU-composited on a dumb framebuffer. |
| `malum-bmc` | **Replaced** | The Astra's real BMC (power + SOL serial) does the Pico BMC's job. |

## Pi-specific constants to parameterize

`malum-xlate/malum_el2.c`
- `UART_BASE` (RP1 UART0 `0x1c00030000`), `GICD_BASE`/`GICC_BASE` (GIC-400) under `TARGET_PI5`.
- `KERNEL_ENTRY_PA`, `BOOT_ARGS_PA`, `RAMDISK_PA` are fixed physical addresses in Pi DRAM (`0x4300_4000`…). These may not be usable RAM on Altra.
- `MAX_CPUS 4`; PSCI `CPU_ON` builds the target as `target << 8` ("BCM2712 uses Aff1 = core ID"). Altra MPIDRs must come from ACPI MADT.
- WFI/WFE trap + `HCR_EL2.IMO|VI` relay is a GIC-400 nIRQ workaround. Probably unnecessary on GICv3; make it Pi-only.
- `cntfrq` fallback `54000000`.

`malum-xlate/malum_pack.py`
- `PHYS_BASE`, `TC_PA`, `KC_PA`, `DT_PA`, `BA_PA`, `RD_PA`, `EL2_PA`, `MEM_SIZE` (2.93 GiB) — fixed Pi layout.
- DT: `clock-frequency`/`timebase-frequency` = 54 MHz (use real `CNTFRQ_EL0`); `cpu0..3` only; `/arm-io ranges` → `0x10_0000_0000`; `gic` forced to `ARM,gicv2` with GIC-400 regs; `pl031-rtc` mapped onto BCM2712 SYS_TIMER; `disp0` setup.
- Framebuffer comes from the VideoCore mailbox (asm stub). On Altra it comes from UEFI GOP.
- Boot stub is an arm64 Linux `Image` header + copy loop — Pi firmware only.

## Altra-side facts the port depends on (verify on hardware)

- UEFI + ACPI firmware, hands off at EL2 (needed for the EL2 stub).
- GICv3 with per-core redistributors and an ITS. Get GICD/GICR bases from MADT.
- SBSA/PL011-compatible UART; base from ACPI SPCR. One UART should be routed to BMC Serial-over-LAN.
- PCIe: multiple ECAM root complexes (MCFG), cache-coherent (BCM2712 PCIe is not — simpler).
- Display: ASPEED BMC VGA via GOP is what your KVM sees. That's the framebuffer target; the NVIDIA card has no macOS arm64 driver.
- DRAM is split across several regions; pick one contiguous region for XNU (`dram-base`/`dram-size`), start with ~8–16 GiB.

## Proposed plan

### 1. UEFI loader (`malum-efi/`)
Small EFI app on a USB stick or ESP. It:
- reads MADT (MPIDRs, GIC), SPCR (UART), MCFG (ECAM), GOP (framebuffer), memory map, `CNTFRQ_EL0`;
- allocates the kernel/TC/DT/boot_args region from the UEFI memory map;
- patches the Apple DT and `boot_args` with those values (port the DT logic from `malum_pack.py`, or have `malum_pack.py` emit a template the loader fills in);
- `ExitBootServices()`, then jumps to the EL2 stub at EL2.

ravynOS's EDK2-based EFI loader (`THIRD_PARTY_NOTICES.md`, `patches/efiloader-*`, `gop-*`) already does GOP → console handoff; check whether it can be reused for arm64.

### 2. Board target in the EL2 stub and packer
`--board pi5|altra` in `malum_pack.py`; `TARGET_ALTRA` in `malum_el2.c`. Pass UART/GIC/entry/boot_args addresses from the loader in registers instead of `#define`s. Keep the Pi path byte-identical (upstream-friendly).

### 3. First milestone: restore ramdisk, serial shell, `cpus=4`
Same as Pi bring-up: `--with-ramdisk`, no `malum_pi5`, console on SOL. Success = `root#` on SOL.

### 4. Storage, USB and display via Apple's own drivers
Stock vma2 has `AppleVirtualPlatformPCIE` (`pcie,vmapple1`) on a generic ECAM host (see `docs/APPLE-USB-STACK.md`). On Altra, point it at a **real** ECAM segment instead of emulated config space:
- xHCI → `AppleUSBXHCIPCI` (keyboard, mouse, USB Ethernet).
- NVMe → Apple's generic NVMe driver, if present in the vma2 kernelcache (check; Virtualization.framework offers an NVMe device, so likely).
- **Blocker to check:** `AppleVirtualPlatformPCIEMSIController` maps a GIC MSI *frame*. Altra uses ITS. Options: INTx only, polled, or an ITS shim.
- Display: boot_args video struct from GOP → existing simple-framebuffer path (`malum_iomfb_old`-style), no GPU.

### 5. Scale up
Raise `cpus` stepwise (4 → 8 → 32 → 128) to find XNU's limit, then RAM.

## Debug loop on the Astra
- Build natively on Linux on the Astra (aarch64 host, 128 cores).
- `sudo efibootmgr --bootnext XXXX && sudo reboot` = Pi `tryboot` equivalent; next power cycle returns to Linux.
- Serial: `ipmitool -I lanplus -H BMC -U USER -E sol activate` logged to a file (the `tio` equivalent).
- Hung boot: `ipmitool ... chassis power cycle`.

## Open questions (answer on first boot)
1. `ID_AA64MMFR0_EL1` TGran16 field and `CNTFRQ_EL0` value.
2. Which UART SOL is wired to, and its SPCR base.
3. Does vma2's kernelcache include a generic NVMe driver?
4. XNU arm64 CPU-count ceiling in this kernel.
5. Thelio Astra firmware: any EL2/secure-boot restrictions on unsigned EFI apps.
