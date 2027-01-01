# Thelio Astra hardware notes

Fill in from measurements (M0) and the EFI inventory (M1). Mark each value with its source.

## Known

| Item | Value | Source |
|---|---|---|
| CPU | Ampere Altra Max, 128× Neoverse N1 (ARMv8.2, no PAuth) | Ampere |
| Page sizes | 4K / 16K / 64K granules supported | Ampere docs |
| RAM | 512 GB: 8× 64 GB DDR4-3200 RDIMM | Owner |
| BMC | OpenBMC at `astra-bmc.mmoffice.net` | Owner |
| BMC identity | ASRock Rack (manufacturer 49622), product 8257, firmware revision 1.06 | `ipmitool mc info` |
| BMC host console | `ssh -p 2200` with a password (via sshpass); shows firmware checkpoints, UEFI prompts and Linux systemd output | Owner |
| BMC console account | Must be created as Administrator | Owner |
| Board, UEFI | ALTRAD8UD2-1L2Q, BIOS 2.01.SYS01 (11/22/2024) | Linux kernel log (DMI) |
| UEFI mode | "MFG mode" | Owner |
| Display | UEFI and macOS draw to the BMC's VGA (KVM); Linux switches to the card | Owner |
| Secure Boot | Disabled | Owner, `mokutil --sb-state` |
| Linux | Ubuntu 26.04 on the Kingston NVMe, LVM root | Owner, `lsblk` |
| Linux NVMe (never write) | KINGSTON SKC3000S1024G, serial `50026B7686D50F6C` | `lsblk` |
| macOS NVMe | KXG60ZNV1T02 TOSHIBA, serial `51IF300SFQH1`; free to erase. Holds the Base System (`harness/astra-install`). Link trains at x1 of x4 | Owner, `lsblk`, `lspci` |
| GPU | Changed often; [GPUS.md](GPUS.md) has the cards that ran, and `machines/astra.conf` the one it was last written for. The first: AMD RX 460 (Polaris11, `1002:67ef`, XFX `1682:9460`) at `0004:01:00.0`, with HDMI audio at `.1`. BAR0 4 GiB and BAR2 2 MiB, 64-bit prefetchable, at `0x2800_0000_0000` and `0x2801_0000_0000`; BAR5 (registers) 256 KiB at `0x20000000`; ROM at `0x20040000`. Linux and firmware agree. Gen3 x8 | `lspci`, sysfs, `[ALTRA-GPU]` boot log |
| USB | One controller, ASMedia ASM3042 (`1b21:3042`) at `0003:04:00.0`, BAR 0 `0x11300000`; its INTA is GIC INTID 148, as is every INTA of segment 3, the I210's too. ACPI's `_PRT` also gives the segment 149 to 151, which nothing uses | `lspci`, `/proc/interrupts`, DSDT |
| Network | In use: USB adapter, ASIX AX88179 (`0b95:1790`), and the built-in Intel I210 port (`0003:05:00.0`, 1 Gb/s, [driver](I210.md)). UEFI puts the I210's BAR 0 at `0x11200000`; Linux moves it to `0x11500000`. Two SFP28 ports, one with a cable to a 10 Gb/s switch since 2026-12-26: Broadcom BCM57414 (`14e4:16d7`, `0002:03:00.0` and `.1`, [driver](SFP28.md)), behind root port `0002:00:03.0` on a PCIe 3.0 x4 link (31.5 Gb/s, the chip can do x8), which got stuck at 5 GT/s once ([SFP28.md](SFP28.md#limits)). Firmware 224.0.158.0. UEFI puts their BAR 0 at `0x200000210000` and `0x200000200000` and BAR 2 at `0x200000100000` and `0x200000000000`; Linux moves them (`m0-run1-20261216-170843`). A virtual USB adapter (`26ce:00a0`) leads only to the BMC | `lsusb`, `ip link` |
| UEFI boot entries | `Boot0000` Ubuntu, `Boot0003` built-in EFI Shell | `efibootmgr` |

NVMe device names (`nvme0n1`, `nvme1n1`) are not stable identifiers; use serials.

## Phase 0 (M0)

- [x] BMC firmware: OpenBMC, firmware revision 1.06.
- [x] Host console: `ssh -p 2200`; shows UEFI output, not just Linux.
- [x] Console baud: 115200 (ACPI SPCR, from the Linux kernel log).
- [ ] BMC SSH key login supported?
- [x] Power control: IPMI over LAN works at OPERATOR privilege. Redfish untested.
- [x] The BMC can report "on" while the board has no main power; `chassis power cycle` then does nothing. Seen once (2026-12-16, after `m6-smp8w`): console silent, no network, 12 V and 5 V sensors at 0. Off, 30 s, on brought it back (`recover-power-20261216-231040`), and 12 V read 11.9 V. `astra-cycle` now does this if Linux stays away. Other BMC sensors are known to be unreliable (owner).
- [ ] What caused it? Suspect: the stub's PSCI reset and the harness's power cycle came together. The multi-CPU debug build no longer resets.
- [x] UEFI boot entry ID to use for `BootNext`: `0001` (`Malum`), not in `BootOrder`. `Boot0003` is the EFI Shell.
- [x] Second NVMe for macOS: Toshiba, serial `51IF300SFQH1`.

## M1 inventory

Source: [inventory/astra.txt](inventory/astra.txt), printed by `MalumAmpere.efi`. The MADT, SPCR and MCFG addresses match Linux's copies of the tables.

| Item | Value |
|---|---|
| Firmware entry EL | EL2 |
| `MIDR_EL1` | `0x413fd0c1` (Neoverse N1 r3p1) |
| `ID_AA64MMFR0_EL1` | `0x101125`: 16K, 4K and 64K granules supported, 48-bit physical addresses |
| `CNTFRQ_EL0` | 25 MHz |
| macOS timebase | `hw.tbfrequency` 25000000; `mach_timebase_info` 40/1, not Apple's 125/3; `mach_absolute_time` against the Pi's clock over 60 s: 10 ppm apart. A program that hardcodes 125/3 would run 4% slow; none found (`logs/m12-dock1-20261218-154956-timebase.txt`) |
| MPIDR layout | 128 CPUs, all enabled: Aff2 0-63, Aff1 0-1, Aff0 0. The boot CPU is `0x120000`, not `0x0`, and MADT order is not MPIDR order |
| GICD | `0x100100000000`, GICv3 |
| GICR | One range at `0x100100140000`, length `0x1000000` (128 × 128 KiB). MADT GICC entries carry no GICR base |
| ITS | 8, at `0x100100040000` + n × `0x20000` |
| SPCR UART | `0x100002600000`, interface type 3 (PL011), 32-bit access, GSIV 98, 115200. The ACPI device is `ARMH0011`, and Linux drives it as an SBSA UART, which has no control, line control or baud registers |
| macOS NVMe on PCIe | `0000:01:00.0`, behind root port `0000:00:01.0` (`1def:e101`); firmware sets BAR0 to `0x70000000`, 16 KiB (`lspci`, `dmesg`). It sits in an M.2-to-PCIe adapter wired for one lane, so the link is Gen3 x1, under 1 GB/s; a x4 adapter is possible later (owner) |
| macOS NVMe's SMMUv3 | `0x3fffe0000000`, segment 0 only (sysfs, from the IORT). The Linux NVMe is on segment 2 |
| ECAM segments (MCFG) | 8: segments 0-5, 12, 13, buses 0-255 each (bases in the inventory) |
| GOP | 1920×1080, stride 1920 pixels, format 1 (BGRx), framebuffer `0x10000000`, size `0x7e9000` |
| Largest contiguous DRAM range | `0x80100000000`-`0x88000000000` (508 GiB) after `ExitBootServices()`; 252 GiB of it is free before |
| DRAM below 4 GiB | Largest free block `0x92780000`-`0xe70c0000` (1353 MiB) |
| Timer GSIVs | EL1 physical 30, EL1 virtual 27, EL2 physical 26 |
| PSCI | Present, called with SMC (FADT ARM boot arch `0x1`) |
| RX 460 DMA into host RAM | Through the MC's AGP aperture over a window below 4 GiB, which the system aperture must cover too (boot 22). CP DMA: 1.47 GB/s to the host, 1.03 GB/s from it. Coherent with the CPU's caches both ways (boot 23, `logs/m13-hostdma2-20261219-045155-host-dma.log`); XNU maps the window write-back only once `pmap-io-ranges` lists it |
| Writes to the BMC's VGA | At most 97 MB/s, 85 ms for a full 1920x1080 screen: about 6 million writes a second, whether of 8 or 16 bytes, no faster with 32- or 64-byte stores or from up to 16 cores (`harness/vga-write-test.c` under Linux, all pixels right). At 60 Hz about 19% of the screen can change per frame. The bridge's link runs at its most, 5 GT/s x1. Untested: write-combining, and the card writing there itself |
| Write-combined VRAM under Linux | Loses CPU writes: zeros written to 1 MiB, then scattered dwords over them, left 52,098 of 262,144 dwords wrong (RX 6700 XT, `navi22-6`; 52,348 in `navi22-12`). A plain mapping of the same memory: none wrong. Whether the RX 580 or the BMC's framebuffer lose writes the same way is not measured |
| Write-combined VRAM under macOS (`kIOMapWriteCombineCache`) | Corrupts gathered writes that have a gap, every time: 0x01010101 lands in the gap and the word after it is lost, even with `dsb` between the copy and the patch (RX 6700 XT, `navi-si-7`, `logs/navi-si-7-20261222-200025-vram-store.log`). Copies without gaps are right. Default and inhibited mappings lose nothing. `memcpy`: 6,679 MB/s write-combined, 456 MB/s otherwise. Not measured with the Polaris cards |
| RX 460 VRAM mapped into a macOS process | Device memory, even with `kIOMapWriteCombineCache`: unaligned access and `DC ZVA` raise SIGBUS (ESR `0x92000061`), aligned access works. Write-combine: 64-byte stores 1318 MB/s, 8-byte stores 106 MB/s, reads 42 MB/s (8-byte) to 78 MB/s (16 bytes or wider); default mapping 84 MB/s stores, 4 MB/s reads. Boot 13's first test, which tried every mapping mode including copyback, ended in an SError panic; which mode did it is unknown. Forked children lose the mapping (`logs/m13-render1-20261219-031018-vram-*.log`) |

For M2:

- The boot CPU's redistributor is not the first: Linux finds it at `0x1001005c0000`, index 36 (Aff2 × 2 + Aff1). Only that one is checked, so find each by matching `GICR_TYPER` affinity.
- Nearly all DRAM, and every GIC, UART and ECAM address, needs 44-46 physical address bits.

## Another Ampere system (M10)

`harness/astra-machine` reads each machine's values from its own Linux into `machines/NAME.conf`: UART (SPCR), GIC distributor and redistributors (MADT), each CPU's redistributor and the boot CPU (MADT, kernel log), timer frequency (kernel log), RAM (`/proc/iomem`), ECAM and SMMU per PCI segment (MCFG, IORT), and the macOS NVMe and USB controller with their root port, IDs, BAR and interrupt (sysfs). The packer checks them and passes the drivers' share in the DeviceTree's `/chosen`. Nothing machine-specific is compiled in. The drive is still chosen by serial, and `machine_conf.py` refuses one that Linux uses.

Another system needs Linux on its own drive, a second NVMe for macOS, and a USB controller macOS can have to itself, then `astra-machine`. It also needs what the code still assumes, which `machine_conf.py` or the packer checks and refuses otherwise:

| Assumption | Where | Checked |
|---|---|---|
| One socket: GICv3 with one redistributor range, at most 128 frames. Frames without a CPU are skipped | `machine_conf.py`, `pack_altra.py` | Yes |
| UART and GIC within one 64 GiB aligned window | `pack_altra.py` (`ARM_IO_SIZE`) | Yes |
| Each PCI segment's ECAM starts at bus 0 | `machine_conf.py` | Yes |
| The NVMe's and USB controller's DMA passes their SMMUv3 untranslated | NVMe and USB drivers | Yes, at start |
| The GPU's DMA passes its segment's SMMUv3 untranslated; else the kext leaves bus mastering off | `gpu_pci_altra.cpp` | Yes, at start |
| The GPU's DMA window (`GPU_DMA_PA`, 768 MiB below 4 GiB, which the card's 40-bit addresses reach) is free RAM when UEFI exits | `loader/boot.c` | Yes, at boot |
| USB BAR 1 MiB aligned | `pack_altra.py`, `usb_altra.cpp` | Yes |
| Console is an SBSA Generic UART set up by firmware | `UART_PATCHES` | No |
| A UEFI GOP framebuffer in 32-bit BGRX, for the screen | `loader/boot.c` | At boot |

What stays specific to the kernel, not the machine: every `*_PATCHES` entry in `pack_altra.py` is an address in the 26B131 kernelcache, as are the ones that lift its limit of 32 CPUs. A newer macOS needs these found again; another Ampere machine does not.

### Other Altra chips

Only the 128-core Altra Max has booted macOS. The packer takes any one-socket Altra or Altra Max with these limits:

| Chip | Cores | State |
|---|---|---|
| Altra Max M128 | 128 | Works on the Astra, with up to all 128 CPUs |
| Altra Max M96 | 96 | Packs in host tests with made-up gaps; not booted |
| Altra Q80, Q64, Q32 | 80, 64, 32 | Same, and Linux logs of three 80-core machines parse; not booted |
| Two sockets | up to 256 | Refused by `astra-machine`: a second redistributor range, and more CPUs than the kernel can have |

The two families look alike to this code. Ampere's open firmware ([edk2-platforms](https://github.com/tianocore/edk2-platforms), `Silicon/Ampere/AmpereAltraPkg`) serves both, with the UART, GIC distributor and redistributors at the Astra's addresses. Linux logs of three 80-core Gigabyte boards ([linuxhw/Dmesg](https://github.com/linuxhw/Dmesg)) show the same UART, CPU type (`0x413fd0c1`), boot CPU (`0x120000`, frame 36) and frame numbering (Aff2 × 2 + Aff1). The differences that matter:

- **Fewer cores leave gaps.** Firmware turns cores off in pairs and lists only the others in the MADT, but always gives a redistributor range of 128 frames, on 80-core chips too. `astra-machine` therefore records which frames have a CPU (`CPU_FRAMES`), from Linux's log. Which ones a 96-core chip lacks is not known.
- **Less RAM.** `--ram` defaults to 256 GiB or all of the machine's largest range, if that is smaller.

The ADLINK Ampere Altra Developer Platform (32 to 128 cores) is the next one to try. From its [datasheet](https://mouser.com/datasheet/2/452/Ampere_Altra_Developer_Platform_datasheet_20230816-3532634.pdf) and the [module's manual](https://mouser.com/datasheet/2/452/COM_HPC_ALT_50M_00115_1000_01_manual_20230110-3561134.pdf), not measured: two M.2 slots, VGA from an AST2500, an Intel I210, and a Renesas uPD720201 USB controller. To find out there:

- Does the USB controller work with Apple's driver? Only the Astra's ASM3042 has been tried. Some uPD720201 boards need the operating system to load its firmware, which we don't do.
- Is the I210's BAR next to the USB controller's? If not, `astra-pack` refuses it: run `astra-machine` without the port and use the AX88179 adapter.
- Which console does the SPCR name, and how is the machine power-cycled? The harness expects the Astra's BMC ([HARNESS.md](HARNESS.md#without-this-bmc)).

## Open questions

1. ~~Does the vma2 kernelcache include a generic NVMe driver?~~ No ([KERNEL.md](KERNEL.md)).
2. ~~Can `AppleVirtualPlatformPCIEMSIController` work without a GICv2m MSI frame (Altra has ITS)?~~ It starts with a page of memory posing as the frame, as long as no device uses MSI ([KERNEL.md](KERNEL.md)).
3. ~~XNU arm64 CPU-count ceiling in 26B131.~~ 32 as shipped, 128 with our patches ([CORES.md](CORES.md)).
4. Is the GIC-400 WFI relay in Malum's EL2 stub needed on GICv3? Not so far: XNU reached its root device wait without it, with interrupts passed through the virtual GIC interface ([KERNEL.md](KERNEL.md)).
5. Does vma2 XNU accept DRAM and device addresses above 8 TiB (`0x80000000000`)? Not as shipped: it sets a 40-bit limit. With a three-word patch to 48 bits it runs from DRAM there ([KERNEL.md](KERNEL.md)); its console and timer interrupts, through the UART and GIC at `0x100000000000` and up, work too.
6. ~~Is large memory fully usable?~~ Yes: with 500 GiB and 126 CPUs, one process filled 450 GiB and read all of it back intact (`cores126-ram500-20261224-035117`). Still open: With 256 jobs on 32 CPUs, macOS was about 5 times slower than with 96 jobs on the same CPUs and memory (`m6-ram500-steps-20261217-010015`). Cause unknown; pipe buffers are the first suspect.
7. Which CPUs share a quadrant of the chip, and how much does crossing one cost? Firmware reports one NUMA node (SRAT, `lscpu`), so neither Linux nor we know. XNU gets 32 consecutive redistributors starting at the boot CPU's. Measure core-to-core latency under Linux before choosing others. The firmware setup also offers "hemisphere" and "quadrant" layouts (from the owner; not tried). One node fits "monolithic". After a change, run `astra-machine` again before booting macOS: the RAM may be split into several ranges (we use only the largest one), and the order of the redistributors and the boot CPU (`BOOT_FRAME`, `BOOT_MPIDR`) may differ. We have seen no sign that this kernel places memory near a CPU, so a gain is not certain.
8. Why does no interrupt from the USB controller reach XNU? With its wired interrupt, `powermetrics` counted no device interrupts and events were handled about every 2 s (`m7-usb1-20261217-032505`, `m7-usb2-20261217-040243`). With MSI aimed at `GICD_SETSPI_NSR` (the GIC reports support), Apple's driver never saw its first command finish (`m7-usb3-20261217-040922`). Making the same INTID pending by hand works, so the path from the GIC to Apple's driver is fine. The NVMe may have the same problem. Next: check the root port, and try the ITS.
9. Why did USB 3 stop working in `m7-ssh1`? The adapter and its hub stopped answering during a long transfer into macOS with 8 receive buffers queued. With 64 it has not happened again in 49 GB (`m7-net1`), but the cause is not known.
10. ~~Does the firmware give an 8 GB RX 580 an 8 GiB VRAM BAR?~~ Yes: Linux logs BAR 0 `[mem 0x280000000000-0x2801ffffffff]` assigned 0.24 s into boot, before `amdgpu` loads, and macOS's kext sees the same (`m14-580-1`). The RX 580 then runs `post` and, with `gfx-init --no-pm`, compute (`m14-580-5`). Windfall's power management took the card off the bus (`m14-580-3`, `-4`) for two reasons, both fixed in `m14-580-8`: the SMC's engine PLL settings were byte-swapped (`ATOM_BIG_ENDIAN`), and its PCIe link levels asked the x16 link for x8.
11. What causes the intermittent kernel data abort just after `PectinPolarisAccelerator published` (pc `0xfffffe000a65a7f8`)? It hit 2 of about 80 M13 boots (`m13-nosnoop1-20261219-094259`, `m13-lines2-20261220-095528`); `m13-mirror1` was a different panic, an SError late in the run. Symbolicated with the 26B131 KDK (runtime address - `0x2bc8000`): `OSMetaClass::addInstance` reached from `IOService::doServiceMatch` on the IOKit config thread, for the superclass `IOAccelerator::gMetaClass` (`x20`, in IOGraphicsFamily's `__DATA`), whose `reserved` was still NULL: IOGraphicsFamily had not loaded yet. Both panics came on boots where the Polaris service was published before `[ALTRA-GFX] … accelerator ok` (whose IOGPUFamily load brings IOGraphicsFamily in); 31 of 76 boots had that order, none of the other 45 panicked. Fix: `polaris_accel.cpp` loads IOGraphicsFamily first (branch `m13-kextload`). Closed once enough boots pass without it.

12. Would real CPU clusters make XNU's thread wakeups scale? `pack_altra.py` copies the vma2 tree's one CPU node, so XNU sees one 64-CPU cluster (`hw.perflevel0.cpusperl2: 64`), one processor set and one scheduler lock. `bench/io/wake` (`bench-wake-macos-20261221`) gives 13.5 us per wakeup with 1 thread pair, 21.6 with 8 and 180.6 with 32, and total wakeups/s fall past 8 pairs. Linux on the same machine, same source (`bench-wake-linux-20261221`): 5.8, 6.1 and 6.7 us. NVMe waiters that sleep lose 60% of 32-thread random IOPS for it (`nvme-sleep1..3`), so they spin. Next: `cluster-id` per group of CPUs (from the Altra's real cluster layout, question 7) and whether this kernel builds a processor set per cluster.

Answered: unsigned EFI apps boot (`m1-inventory1-20261216-174226`).

13. Why does the USB 3 hub with the AX88179 drop off the bus during a long full-speed transfer into macOS? In `sync2-1`, about two minutes into streaming 6.4 GB from the Pi, XNU logged `AppleUSBHub::hardwareException … 0xe00002d6`, then tore down the hub, the AX88179 and the USB7206 hub behind it. Nothing re-enumerated until a power cycle. Linux's ax88179 driver has timed out on the same adapter (`app10`). Large copies are limited to 20 MB/s (`curl --limit-rate`) until this is understood. It happened again after about 7 GB at full speed (`m15-10-20261221-224958`) and after 5.6 GB at 60 MB/s (`m15-11-20261221-231812`), both starting with `hub did not complete control request 0xa3 00 0000 0002 0004 in 500 ms`. Under Linux the same adapter and hub took 30 GB at line rate without an error (`m15-linux-ax88179-20261221-230843`), so it is not simply bad hardware. At 20 MB/s macOS took 22 GB without a drop (`m15-12-20261222-003919`). The built-in I210 port has no such limit: 30 GB each way in `i210-apple-2` ([I210.md](I210.md)).
14. Why did the SFP28 chip offer only 5 GT/s of PCIe from 2026-12-24 until a wall power cut on 2026-12-26? Steps in [SFP28.md](SFP28.md#to-check-on-the-astra).
