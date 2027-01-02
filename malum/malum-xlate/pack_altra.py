#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Pack a translated macOS 27.2.1 (26B131) vma2 kernelcache for an Ampere Altra booted through UEFI.

Writes the payload described in malum_handoff.h: EL2 stub, handoff, TrustCache, kernelcache, DeviceTree,
boot_args and optionally the restore ramdisk, each at a fixed physical address. The UEFI loader reserves the region, copies the segments
and enters the stub.

The board values below are from the System76 Thelio Astra's ACPI tables (MADT, SPCR) and CPU registers.
They are repeated in the payload header so the loader can refuse to boot on a machine where they differ.

XNU matches CPUs and GIC redistributors on MPIDR_EL1[15:0], which repeats across Altra cores. The EL2 stub shows it
each CPU's redistributor index there instead, the DeviceTree uses the same IDs, and GICR_PATCHES index by them.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import subprocess
from pathlib import Path

from appledt import DeviceTree, Property
from extract_ipsw import unwrap_im4p
from malum_xlate import VMA2_VIRT_BASE
from nvram import NVRAMBootSpec, empty_bank
import xnu_clock
import xnu_cpus
import xnu_psets

SRC = Path(__file__).resolve().parent
WORK = Path(os.environ.get("MALUM_WORK_DIR", "build/work"))
DOWNLOADS = Path(os.environ.get("MALUM_DOWNLOADS_DIR", "build/downloads/macos27-27.2.1-26B131"))


def read_machine(path: Path) -> dict[str, str]:
    """machines/NAME.conf, written by machine_conf.py; harness/astra-pack copies it to build/machine.conf."""
    conf = {}
    for line in path.read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            key, _, value = line.partition("=")
            conf[key.strip()] = value.strip()
    return conf


MACHINE = read_machine(Path(os.environ.get("MALUM_MACHINE", "build/machine.conf")))
UART_PA = int(MACHINE["UART_PA"], 0)
GICD_PA = int(MACHINE["GICD_PA"], 0)
GICR_FRAME_SIZE = 0x20000
GICR_PA, GICR_SIZE = int(MACHINE["GICR_PA"], 0), int(MACHINE["GICR_SIZE"], 0)
BOOT_MPIDR = int(MACHINE["BOOT_MPIDR"], 0)
BOOT_FRAME = int(MACHINE["BOOT_FRAME"])  # index of the boot CPU's redistributor
MAX_FRAMES = 128  # MAX_CPUS in malum_el2.c


def cpu_frames(machine: dict[str, str]) -> list[int]:
    """Redistributor indices of the machine's CPUs. Altras with fewer cores have gaps in them."""
    count, size = int(machine["CPUS"]), int(machine["GICR_SIZE"], 0)
    if "CPU_FRAMES" in machine:
        spans = [[int(n) for n in span.split("-")] for span in machine["CPU_FRAMES"].split(",")]
        frames = [f for span in spans for f in range(span[0], span[-1] + 1)]
    elif size == count * GICR_FRAME_SIZE:
        frames = list(range(count))
    else:
        raise SystemExit("the machine config does not say which redistributors have a CPU: run astra-machine again")
    if len(frames) != count or frames != sorted(set(frames)) or int(machine["BOOT_FRAME"]) not in frames:
        raise SystemExit("the machine config's CPU_FRAMES, CPUS and BOOT_FRAME do not agree")
    if frames[-1] >= min(size // GICR_FRAME_SIZE, MAX_FRAMES):
        raise SystemExit(f"a CPU's redistributor is outside the GICR range or past the first {MAX_FRAMES}")
    return frames


CPU_FRAMES = cpu_frames(MACHINE)
BOARD_CPUS = len(CPU_FRAMES)
CNTFRQ_HZ = int(MACHINE["CNTFRQ_HZ"])
# One 64 GiB device window for the UART and the GIC, from the aligned block that holds the lowest of them.
ARM_IO_SIZE = 0x1000000000
ARM_IO_BASE = min(UART_PA, GICD_PA, GICR_PA) // ARM_IO_SIZE * ARM_IO_SIZE
if max(UART_PA + 0x1000, GICD_PA + 0x10000, GICR_PA + GICR_SIZE) > ARM_IO_BASE + ARM_IO_SIZE:
    raise SystemExit("the machine's UART and GIC are not in one 64 GiB window")

# Same offsets as malum_pack.py's Pi layout, moved to the start of the machine's largest DRAM range. XNU maps
# itself with 32 MiB blocks, so PHYS_BASE and VIRT_BASE must agree modulo 32 MiB.
REGION_PA = int(MACHINE["RAM_PA"], 0)
if REGION_PA % (32 << 20):
    raise SystemExit("the machine's largest RAM range does not start on a 32 MiB boundary")
RTC_PA = REGION_PA + 0x60000
HANDOFF_PA = REGION_PA + 0x70000
EL2_PA = REGION_PA + 0x80000
PHYS_BASE = REGION_PA + 0x2F04000
VIRT_BASE = 0xFFFFFE0006F04000
KC_PA = PHYS_BASE + (VMA2_VIRT_BASE - VIRT_BASE)
DT_PA = REGION_PA + 0x8200000
BA_PA = REGION_PA + 0x8280000
RD_PA = REGION_PA + 0x8400000
# Volume UUID of the 26B131 restore ramdisk (141-12288-179.dmg).
RD_VOLUME_UUID = "D10C5F4D-49C2-499F-96A2-16C7463AC473"
# Volume UUID of the 26B131 Base System (022-22150-178.dmg.aea), which astra-install puts on the NVMe.
BASE_VOLUME_UUID = "F8F791DE-D5B6-45E2-8E34-CA058F274722"
# Volume UUID of the 26B131 System volume (141-12228-174.dmg.aea), which astra-install-macos puts there.
MACOS_VOLUME_UUID = "368C57E1-2C56-4EE3-8238-AA5CA2E8187D"
MEM_SIZE = 0x1BC000000
FB_SIZE = 4 * 1024 * 1024
BA_VIDEO = 40  # offset of boot_args.Video
MAX_RAM_GIB = int(MACHINE["RAM_GIB"])  # from REGION_PA to the end of that range
KERNEL_ENTRY_VA = 0xFFFFFE0009ED0480

RTC_IO_OFFSET = ARM_IO_SIZE  # child address of the RTC page, just past the device window
RTC_SIZE = 0x4000
# More child addresses: the page Apple's PCI bridge takes for an MSI frame, and the USB controller's BAR.
MSI_IO_OFFSET, MSI_SIZE = ARM_IO_SIZE + 0x10000, 0x4000
USB_IO_OFFSET, USB_BAR_PA, USB_BAR_SIZE = ARM_IO_SIZE + 0x100000, int(MACHINE["USB_BAR_PA"], 0), 0x100000  # usb_altra.cpp
if USB_BAR_PA % USB_BAR_SIZE:
    raise SystemExit("the machine's USB BAR is not 1 MiB aligned, as usb_altra.cpp claims")


def config_offset(bdf: str) -> int:
    """Where a PCI function's config space is in its segment's ECAM."""
    bus, dev, fn = int(bdf[5:7], 16), int(bdf[8:10], 16), int(bdf[11], 16)
    return bus << 20 | dev << 15 | fn << 12


# XNU asks for one physical range per segment of packet buffers and does not check that it covers the segment. An IOMMU
# would make it contiguous; without one, a segment must be a single page, or the card writes into other memory.
I210_ARGS = " skmem_drv_buf_seg_size=16384"


def bridge_window() -> tuple[int, int]:
    """The emulated PCI bridge's memory window: the USB controller's 1 MiB, and the I210's next to it if the
    machine config has that port. The two fill it, so macOS has no room to move either."""
    if "ETH" not in MACHINE:
        return USB_BAR_PA, USB_BAR_SIZE
    if "ETH_INTID" not in MACHINE:
        raise SystemExit("the machine config has the I210 but no ETH_INTID: run astra-machine again")
    if MACHINE["ETH_INTID"] == MACHINE["USB_INTID"]:
        raise SystemExit("the I210 and the USB controller share an interrupt, which the kext raises by hand for each")
    eth = int(MACHINE["ETH_BAR_PA"], 0)
    if eth % USB_BAR_SIZE or abs(eth - USB_BAR_PA) != USB_BAR_SIZE:
        raise SystemExit(f"the I210's BAR at {eth:#x} is not next to the USB controller's at {USB_BAR_PA:#x}: "
                         "run astra-machine without the network port")
    return min(eth, USB_BAR_PA), 2 * USB_BAR_SIZE


def product_properties(cpus: int) -> list[tuple[str, bytes]]:
    """The names in About This Mac and System Settings. macOS says Apple Virtual Machine 1 and no chip without them.
    System Settings shows the part in parentheses on a line of its own; About This Mac needs desktop.sh's setting too.
    XNU also gives product-soc-name out as machdep.cpu.brand_string."""
    names = {"product-soc-name": MACHINE.get("CHIP")}
    if "MODEL" in MACHINE:
        details = f"{cpus} core{'s' if cpus > 1 else ''}"
        if "CPU_MHZ" in MACHINE:
            details += f", {int(MACHINE['CPU_MHZ']) / 1000:.1f} GHz"
        names |= {"product-name": f"{MACHINE['MODEL']} ({details})", "product-description": MACHINE["MODEL"]}
    return [(name, value.encode("ascii") + b"\0") for name, value in names.items() if value]


# iBoot's table of factory data (case color, region and so on), valid but without entries. Without it libMobileGestalt
# waits 5 s for the kernel service AppleDiagnosticDataAccessReadOnly in each new process that asks for one of them.
EMPTY_SYSCFG = b"gfCS" + bytes(20)


def machine_properties() -> list[tuple[str, bytes]]:
    """What the Altra kext drivers read from /chosen (altra_machine.hpp)."""
    u64 = lambda key: struct.pack("<Q", int(MACHINE[key], 0))
    off = lambda key: struct.pack("<Q", config_offset(MACHINE[key]))
    return [
        ("malum-nvme-serial", MACHINE["MACOS_NVME_SERIAL"].encode() + b"\0"),
        ("malum-nvme-ecam", u64("NVME_ECAM")), ("malum-nvme-smmu", u64("NVME_SMMU")),
        ("malum-nvme-root-port", off("NVME_ROOT_PORT")), ("malum-nvme-endpoint", off("NVME_ENDPOINT")),
        ("malum-nvme-root-port-id", u64("NVME_ROOT_PORT_ID")),
        ("malum-usb-ecam", u64("USB_ECAM")), ("malum-usb-smmu", u64("USB_SMMU")), ("malum-usb-cfg", off("USB")),
        ("malum-usb-id", u64("USB_ID")), ("malum-usb-bar", u64("USB_BAR_PA")),
        ("malum-usb-intid", struct.pack("<Q", int(MACHINE["USB_INTID"]))),
        ("malum-gicd", u64("GICD_PA")), ("malum-boot-mpidr", u64("BOOT_MPIDR")),
    ] + ([("malum-gpu-ecam", u64("GPU_ECAM")), ("malum-gpu-cfg", off("GPU")), ("malum-gpu-id", u64("GPU_ID")),
          ("malum-gpu-vram", u64("GPU_VRAM_PA")), ("malum-gpu-vram-size", u64("GPU_VRAM_SIZE")),
          ("malum-gpu-regs", u64("GPU_REGS_PA")), ("malum-gpu-regs-size", u64("GPU_REGS_SIZE")),
          ("malum-gpu-rom", u64("GPU_ROM_PA")), ("malum-gpu-rom-size", u64("GPU_ROM_SIZE"))]
         if "GPU" in MACHINE else []) \
      + ([("malum-gpu-bridge", off("GPU_BRIDGE")),
          ("malum-gpu-windows", b"".join(struct.pack("<I", int(a, 0)) for a in MACHINE["GPU_BRIDGE_WINDOWS"].split(","))),
          ("malum-gpu-bars", b"".join(struct.pack("<I", int(a, 0)) for a in MACHINE["GPU_BARS"].split(",")))]
         if "GPU_BRIDGE" in MACHINE else []) \
      + ([("malum-gpu-bridges", b"".join(struct.pack("<Q", config_offset(b)) for b in MACHINE["GPU_BRIDGES"].split(",")))]
         if "GPU_BRIDGES" in MACHINE else []) \
      + ([("malum-gpu-sound", off("GPU_SOUND"))] if "GPU_SOUND" in MACHINE else []) \
      + ([("malum-gpu-sound-bars", b"".join(struct.pack("<I", int(a, 0)) for a in MACHINE["GPU_SOUND_BARS"].split(",")))]
         if "GPU_SOUND_BARS" in MACHINE else []) \
      + ([("malum-gpu-smmu", u64("GPU_SMMU")), ("malum-gpu-dma", u64("GPU_DMA_PA")),
          ("malum-gpu-dma-size", u64("GPU_DMA_SIZE"))] if "GPU_DMA_PA" in MACHINE else []) \
      + ([("malum-eth-ecam", u64("ETH_ECAM")), ("malum-eth-smmu", u64("ETH_SMMU")), ("malum-eth-cfg", off("ETH")),
          ("malum-eth-id", u64("ETH_ID")), ("malum-eth-bar", u64("ETH_BAR_PA")),
          ("malum-eth-intid", struct.pack("<Q", int(MACHINE["ETH_INTID"]))),
          ("malum-eth-bridges", b"".join(struct.pack("<Q", config_offset(b)) for b in MACHINE["ETH_BRIDGES"].split(",")))]
         if "ETH" in MACHINE else []) \
      + ([("malum-sfp-ecam", u64("SFP_ECAM")), ("malum-sfp-smmu", u64("SFP_SMMU")), ("malum-sfp-id", u64("SFP_ID")),
          ("malum-sfp-cfg", b"".join(struct.pack("<Q", config_offset(b)) for b in MACHINE["SFP"].split(","))),
          ("malum-sfp-regs", b"".join(struct.pack("<Q", int(a, 0)) for a in MACHINE["SFP_REGS_PA"].split(","))),
          ("malum-sfp-bells", b"".join(struct.pack("<Q", int(a, 0)) for a in MACHINE["SFP_BELLS_PA"].split(","))),
          ("malum-sfp-bridges", b"".join(struct.pack("<Q", config_offset(b)) for b in MACHINE["SFP_BRIDGES"].split(",")))]
         if "SFP" in MACHINE else [])

PAYLOAD_MAGIC = 0x444C59504D4C414D
HANDOFF_MAGIC = 0x46444E484D4C414D
FORMAT_VERSION = 6
MAX_SEGMENTS = 8
HEADER = struct.Struct("<QII17Q")
SEGMENT = struct.Struct("<3Q")
HEADER_SIZE = HEADER.size + MAX_SEGMENTS * SEGMENT.size
ALIGN = 4096

# XNU programs TCR_EL1.IPS = 0b010 (40-bit physical addresses). Altra DRAM and MMIO need up to 46 bits, and
# Neoverse N1 supports 48 (IPS = 0b101). The kernel compares TCR_EL1 with the stored copies.
PA48_PATCHES = (
    (0xFFFFFE0009ED4290, "<I", 0xF2C00441, 0xF2C004A1),  # movk x1, #0x22 -> #0x25, lsl #32
    (0xFFFFFE00078A4700, "<Q", 0x000800226511A511, 0x000800256511A511),
    (0xFFFFFE00078A4778, "<Q", 0x000800226511A511, 0x000800256511A511),
    (0xFFFFFE00078A4688, "<Q", 0x0008002265112511, 0x0008002565112511),  # 4 KB pages, for x86_64 processes
)

# Altra's console is an SBSA Generic UART (ACPI ARMH0011), which has no UARTCR or UARTLCR_H. XNU's PL011 init
# does nothing but write those two, so return from it at once; firmware has already configured the port.
UART_PATCHES = (
    (0xFFFFFE000A7F9A24, "<I", 0x90002428, 0xD65F03C0),  # adrp x8, ... -> ret
)
# AppleVirtualPlatform maps devices Apple's hypervisor puts at fixed low addresses. Altra has nothing there, so
# touching them raises an SError. Each function returns 0 when its mapping fails; make it do that at once.
RETURN_ZERO = 0xD65F03C0_D2800000  # mov x0, #0; ret
PLATFORM_PATCHES = (
    (0xFFFFFE0008AA9518, "<Q", 0xD10203FF_D503237F, RETURN_ZERO),  # host interface at 0x30010000
    (0xFFFFFE0008AB806C, "<Q", 0xD10183FF_D503237F, RETURN_ZERO),  # device at 0x4ffff8
    (0xFFFFFE0008AB821C, "<Q", 0xD10283FF_D503237F, RETURN_ZERO),  # registers from 0x400000
)
# Both GICv3 users look for the redistributor whose GICR_TYPER affinity equals the CPU's 16-bit ID. Use the ID as
# the frame index instead.
GICR_PATCHES = (
    (0xFFFFFE000A7F7B34, "<I", 0xD2800009, 0xD36F3C09),  # pe_fiq_init: mov x9, #0 -> ubfiz x9, x0, #17, #16
    (0xFFFFFE000A7F7B3C, "<I", 0x9100214B, 0x14000015),  # add x11, x10, #8 -> b (frame found)
    (0xFFFFFE0007FAFCCC, "<I", 0xD360BF36, 0xD351FF16),  # AppleARMGICv3: ubfx x22, x25, #32, #16 -> lsr x22, x24, #17
)
SCREEN_PATCHES = (
    # initialize_screen maps the framebuffer write-combining, which loses pixels over this PCIe bus; use device memory.
    (0xFFFFFE000A0783E4, "<I", 0x528000C2, 0x528000E2),  # mov w2, #6 -> mov w2, #7
)
KERNEL_PATCHES = PA48_PATCHES + UART_PATCHES + PLATFORM_PATCHES + GICR_PATCHES + SCREEN_PATCHES
STOCK_CPUS = 32  # the kernel's MAX_CPUS; more need xnu_cpus.patch_cpus
MASK_BITS = xnu_psets.MASK_BITS  # 64: one processor set's cpumap_t; more need a second set
XNU_MAX_CPUS = xnu_psets.MAX_CPUS  # 128; above 127 needs the non-PV ticket-lock kernelcache patch


def pset_split(cpus: int, split: int | None = None) -> int | None:
    """First CPU of the second processor set, or None for one set."""
    return MASK_BITS if split is None and cpus > MASK_BITS else split


def patch_kernel(kc: bytes, cpus: int = STOCK_CPUS, split: int | None = None, tickets: bool = False) -> bytes:
    """Return kc with KERNEL_PATCHES applied, and room for cpus. Raises without a partial result on a mismatch."""
    split = pset_split(cpus, split)
    if split is not None:
        out = bytearray(xnu_psets.patch_psets(kc, cpus, split, tickets))
    elif tickets:
        raise ValueError(f"the ticket patch needs the second processor set: more than {MASK_BITS} CPUs or a split")
    else:
        out = bytearray(kc if cpus <= STOCK_CPUS else xnu_cpus.patch_cpus(kc, cpus))
    for va, fmt, old, new in KERNEL_PATCHES:
        off = va - VMA2_VIRT_BASE
        if off + struct.calcsize(fmt) > len(kc):
            raise ValueError(f"kernelcache too small for the patch at {va:#x}")
        (got,) = struct.unpack_from(fmt, kc, off)
        if got != old:
            raise ValueError(f"unexpected value at {va:#x}: {got:#x} != {old:#x}")
        struct.pack_into(fmt, out, off, new)
    return bytes(out)


def build_stub(work: Path, watch: bool = False, cpus: int = 1, split: int | None = None) -> bytes:
    elf, binf = work / "malum_el2_altra.elf", work / "malum_el2_altra.bin"
    defs = ["-DMALUM_EL2_WATCH"] if watch else []
    if watch and cpus > 1:  # sample from a spare CPU, because interrupts or timers on XNU's CPUs can hide a hang
        if len(set(cpu_ids(cpus))) >= BOARD_CPUS:
            raise ValueError("--watch needs a spare CPU, which XNU uses when all board CPUs are enabled")
        defs += ["-DMALUM_EL2_WATCHDOG", f"-DWATCHDOG_CPU={cpu_ids(BOARD_CPUS)[-1]}u"]
    if pset_split(cpus, split) is not None:
        defs += [f"-DXNU_CPU_SLOTS={xnu_psets.CAPACITY}u"]
    # Rosetta 2's exec gate (Malum's malum_pack.py has it on). Off here: x86_64 execs hang on the Altra (sync2-1..3).
    if os.environ.get("MALUM_EL2_ROSETTA_AIDR", "0") != "0":
        defs += ["-DMALUM_ROSETTA_AIDR"]
    if os.environ.get("MALUM_EL2_PMU", "0") != "0":  # programs may read the performance counters: for measurements only
        defs += ["-DMALUM_EL2_PMU"]
    subprocess.run(
        ["aarch64-linux-gnu-gcc", "-ffreestanding", "-nostdlib", "-static", "-no-pie", "-Os", "-Wall", "-Wextra",
         "-Werror", "-mcpu=cortex-a76", "-DTARGET_ALTRA", *defs, "-Wl,--build-id=none",
         "-Wl,-T," + str(SRC / "malum_el2.ld"), str(SRC / "malum_el2.S"), str(SRC / "malum_el2.c"), "-o", str(elf)],
        check=True)
    subprocess.run(["aarch64-linux-gnu-objcopy", "-O", "binary", str(elf), str(binf)], check=True)
    return binf.read_bytes()


def cdhash(macho: bytes) -> bytes:
    """Hash of a thin 64-bit Mach-O's first CodeDirectory, truncated to 20 bytes as the kernel does."""
    magic, *_, ncmds = struct.unpack_from("<5I", macho)
    if magic != 0xFEEDFACF:
        raise ValueError("not a thin 64-bit Mach-O")
    off = 32
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<2I", macho, off)
        if cmd == 0x1D:  # LC_CODE_SIGNATURE
            sig, = struct.unpack_from("<I", macho, off + 8)
            _, _, count = struct.unpack_from(">3I", macho, sig)
            for i in range(count):
                start = sig + struct.unpack_from(">2I", macho, sig + 12 + i * 8)[1]
                blob, length = struct.unpack_from(">2I", macho, start)
                if blob == 0xFADE0C02:  # CodeDirectory
                    return hashlib.sha256(macho[start:start + length]).digest()[:20]
        off += size
    raise ValueError("Mach-O is not signed")


def slices(macho: bytes) -> list[bytes]:
    """The thin Mach-Os in a universal binary, or the binary itself."""
    magic, count = struct.unpack_from(">2I", macho)
    if magic != 0xCAFEBABE:
        return [macho]
    entries = (struct.unpack_from(">5I", macho, 8 + 20 * i) for i in range(count))
    return [macho[offset:offset + size] for _, _, offset, size, _ in entries]


def external_trustcache(raws: list[bytes], cdhashes: list[bytes] | None = None) -> bytes:
    """Merge raw or IM4P TrustCaches (v1 or v2) and extra hashes into the single external module XNU reads."""
    cdhashes = cdhashes or []
    entries = {}
    uuid = b""
    for raw in raws:
        tc = unwrap_im4p(raw) if raw[:1] == b"\x30" else raw
        if len(tc) < 24 or struct.unpack_from("<I", tc)[0] not in (1, 2):
            raise ValueError("not a version 1 or 2 TrustCache")
        if len(raws) == 1 and not cdhashes:
            return struct.pack("<II", 1, 8) + tc
        version, count = struct.unpack_from("<I", tc)[0], struct.unpack_from("<I", tc, 20)[0]
        size = 24 if version == 2 else 22
        if len(tc) != 24 + count * size:
            raise ValueError("TrustCache size does not match its entry count")
        uuid = uuid or tc[4:20]
        for i in range(count):
            entry = tc[24 + i * size:24 + (i + 1) * size]
            # Drop the launch constraint category, as Malum does: files copied off their volume would violate it.
            entries.setdefault(entry[:20], entry[:22] + bytes(2))
    for h in cdhashes:
        entries[h] = h + bytes([2, 0, 0, 0])  # hash type 2 is SHA-256
    body = b"".join(entries[k] for k in sorted(entries))
    return struct.pack("<III", 1, 8, 2) + uuid + struct.pack("<I", len(entries)) + body


def top_of_kernel_data(rd_size: int) -> int:
    """XNU treats everything from here up as free memory, so it must lie above the ramdisk."""
    return (RD_PA + rd_size + 0x3FFFFF) & ~0x3FFFFF


def root_match(volume_uuid: str) -> bytes:
    """IOFindBSDRoot prefers this over rd=. Disk numbers depend on which other disks are found first."""
    return ("<dict><key>IOProviderClass</key><string>AppleAPFSVolume</string><key>IOPropertyMatch</key>"
            f"<dict><key>UUID</key><string>{volume_uuid}</string></dict></dict>").encode() + b"\0"


def ram_size(gib: int) -> int:
    """XNU's memory and the framebuffer after it: gib GiB for macOS, so that it reports a round number, or what is left
    of the machine's RAM range after the first 47 MiB, which hold the stub and other data."""
    if not 8 <= gib <= MAX_RAM_GIB:
        raise ValueError(f"ram must be 8 to {MAX_RAM_GIB} GiB")
    return min((gib << 30) + FB_SIZE, REGION_PA + (MAX_RAM_GIB << 30) - PHYS_BASE)


def default_cpus(board: int, watch: bool = False) -> int:
    """CPUs macOS starts without --cpus: all of them. --watch keeps one back."""
    return min(XNU_MAX_CPUS, max(board - watch, 1))


def cpu_ids(cpus: int) -> list[int]:
    """Redistributor indices of the CPUs XNU may start, boot CPU first."""
    most = min(xnu_psets.MAX_CPUS, BOARD_CPUS)
    if not 1 <= cpus <= most:
        raise ValueError(f"cpus must be 1 to {most}")
    boot = CPU_FRAMES.index(BOOT_FRAME)
    return (CPU_FRAMES[boot:] + CPU_FRAMES[:boot])[:cpus]


def add_cpu_nodes(dt: DeviceTree, cpus: int) -> None:
    """Copy the stock tree's last CPU node until there are cpus of them, each with its own number and phandle."""
    parent = "/device-tree/cpus"
    model = dt.children[parent][-1]
    phandle = max(struct.unpack_from("<I", p["AAPL,phandle"].value)[0] for p in dt.nodes.values()
                  if "AAPL,phandle" in p)
    for i in range(len(dt.children[parent]), cpus):
        path = f"{parent}/cpu{i}"
        dt.nodes[path] = {name: Property(name, p.value, p.placeholder) for name, p in dt.nodes[model].items()}
        dt.children[path] = []
        dt.children[parent].append(path)
        dt.set(path, "name", f"cpu{i}".encode() + b"\0")
        dt.set_u32(path, "cpu-id", i)
        phandle += 1
        dt.set_u32(path, "AAPL,phandle", phandle)


def add_usb_bridge(dt: DeviceTree, msi_frame_pa: int) -> None:
    """Make the stock PCI bridge node lead to the USB controller and the I210. The kext emulates its config space."""
    arm_io = "/device-tree/arm-io"
    pcie = arm_io + "/pcie"
    window_pa, window_size = bridge_window()
    if msi_frame_pa % MSI_SIZE:
        raise ValueError(f"MSI frame at {msi_frame_pa:#x} is not page-aligned")
    dt.set(arm_io, "ranges", dt.get(arm_io, "ranges") + struct.pack(
        "<6Q", MSI_IO_OFFSET, msi_frame_pa, MSI_SIZE, USB_IO_OFFSET, window_pa, window_size))
    dt.set(arm_io + "/gic", "reg", dt.get(arm_io + "/gic", "reg") + struct.pack("<QQ", MSI_IO_OFFSET, 0x1000))
    dt.set(pcie, "reg", struct.pack("<QQ", MSI_IO_OFFSET, 0x1000))  # config space; never read through this
    dt.set(pcie, "ranges", struct.pack("<I3Q", 0x02000000, window_pa, USB_IO_OFFSET, window_size))
    dt.set(pcie, "bus-range", struct.pack("<II", 0, 8))
    dt.set(pcie, "dev-range", struct.pack("<II", 0, 0xFF))
    dt.set_u32(pcie, "msi-frame-index", 2)
    dt.set(pcie, "device-interrupt-parent", dt.get(arm_io + "/gic", "AAPL,phandle"))


def build_devicetree(stock: bytes, tc_size: int, rd_size: int = 0, root_uuid: str = "", cpus: int = 1,
                     mem_size: int = MEM_SIZE, msi_frame_pa: int = 0, desktop: bool = False) -> bytes:
    dt = DeviceTree(stock)
    dt.resolve_placeholders()
    managed = mem_size - FB_SIZE
    chosen, arm_io = "/device-tree/chosen", "/device-tree/arm-io"

    dt.set_u32("/device-tree", "clock-frequency", CNTFRQ_HZ)
    dt.set("/device-tree", "platform-name", b"vma2macos\0")
    dt.put_u64(chosen, "dram-base", PHYS_BASE)
    dt.put_u64(chosen, "dram-size", managed)
    dt.put(chosen, "random-seed", os.urandom(256))
    dt.put(chosen, "protected-data-access", bytes(4))
    dt.put(chosen, "sepfw-load-at-boot", bytes(4))
    dt.put(chosen, "syscfg-v2-data", EMPTY_SYSCFG)
    for name, value in machine_properties():
        dt.put(chosen, name, value)
    for name, value in product_properties(cpus):
        dt.put("/device-tree/product", name, value)
    # No SEP or iSC container here. IOKit treats a present property as true even when it is zero.
    dt.nodes["/device-tree/defaults"].pop("has-xart", None)
    dt.nodes["/device-tree/defaults"].pop("force-sep-nonce", None)
    if "GPU_DMA_PA" in MACHINE:
        # XNU maps physical pages outside its RAM as Device memory unless pmap-io-ranges gives them attributes:
        # addr, len, wimg (VM_WIMG_COPYBACK = 2, write-back), a four-character tag.
        dt.put("/device-tree/defaults", "pmap-io-ranges", struct.pack("<QQI4s", int(MACHINE["GPU_DMA_PA"], 0),
                                                                    int(MACHINE["GPU_DMA_SIZE"], 0), 2, b"AMDG"))
    dt.nodes["/device-tree/filesystems-props"].pop("isc_size", None)
    dt.put(chosen, "nvram-proxy-data",
           empty_bank(NVRAMBootSpec(format="chrp-v2", bank_size=0x4000, bank_count=1, common_end=0x2000)))
    for name, value in (("nvram-bank-size", 0x4000), ("nvram-bank-count", 1), ("nvram-current-bank", 0),
                        ("nvram-total-size", 0x4000)):
        dt.set_u32(chosen, name, value)
    dt.set("/device-tree/memory", "reg", struct.pack("<QQ", PHYS_BASE, managed))
    dt.put(chosen + "/memory-map", "TrustCache", struct.pack("<QQ", PHYS_BASE, tc_size))
    dt.put(chosen + "/memory-map", "Framebuffer", struct.pack("<QQ", PHYS_BASE + managed, FB_SIZE))
    if rd_size:
        dt.put(chosen, "boot-ramdmg-size", struct.pack("<Q", rd_size))
        dt.put(chosen, "boot-ramdmg-extents", struct.pack("<QQ", RD_PA, rd_size))
        dt.put(chosen, "apfs-preboot-uuid", RD_VOLUME_UUID.encode() + b"\0")
    if root_uuid:
        dt.put(chosen, "root-matching", root_match(root_uuid))
        # iBoot's job: kern.bootuuid. Without it AppSSODaemon aborts, and Safari's page loads wait on it forever.
        dt.put(chosen, "boot-uuid", root_uuid.encode() + b"\0")

    ids = {f"/device-tree/cpus/cpu{i}": frame for i, frame in enumerate(cpu_ids(cpus))}
    add_cpu_nodes(dt, cpus)
    for path in list(dt.children["/device-tree/cpus"]):
        if path not in ids:
            dt.children["/device-tree/cpus"].remove(path)
            del dt.nodes[path]
    for path, frame in ids.items():
        dt.set_u32(path, "reg", frame)
        for name in ("timebase-frequency", "fixed-frequency"):
            dt.put_u64(path, name, CNTFRQ_HZ)

    dt.set(arm_io, "ranges", struct.pack("<6Q", 0, ARM_IO_BASE, ARM_IO_SIZE, RTC_IO_OFFSET, RTC_PA, RTC_SIZE))
    dt.set(arm_io + "/uart0", "reg", struct.pack("<QQ", UART_PA - ARM_IO_BASE, 0x1000))
    dt.set(arm_io + "/gic", "reg", struct.pack("<4Q", GICD_PA - ARM_IO_BASE, 0x10000,
                                             GICR_PA - ARM_IO_BASE, GICR_SIZE))
    # bsd_init needs a pl031; Altra has none, so this is a zeroed RAM page outside XNU's memory. It reads as 1970.
    dt.set(arm_io + "/pl031-rtc", "reg", struct.pack("<QQ", RTC_IO_OFFSET, 0x1000))
    for name in ("aes", "avp-ctrr", "avp-rtc", "avp-sealed-registers", "gfx", "pl061-buttons", "pvpanic",
                 "iosurface-mapper"):
        dt.children[arm_io].remove(f"{arm_io}/{name}")
        del dt.nodes[f"{arm_io}/{name}"]
    if msi_frame_pa:
        add_usb_bridge(dt, msi_frame_pa)
    else:
        dt.children[arm_io].remove(f"{arm_io}/pcie")
        del dt.nodes[f"{arm_io}/pcie"]
    dt.children["/device-tree"].remove("/device-tree/port-virtual-1")
    del dt.nodes["/device-tree/port-virtual-1"]
    if desktop:
        # IOMobileFramebuffer.framework looks for as many displays as arm-io has nodes of this type.
        disp = arm_io + "/disp0"
        dt.nodes[disp] = {n: Property(n, v) for n, v in (("name", b"disp0\0"), ("device_type", b"display-subsystem\0"))}
        dt.children[arm_io].append(disp)
        dt.children[disp] = []
    return dt.serialize()


def build_boot_args(dt_size: int, extra_args: str, rd_size: int = 0, root_uuid: str = "",
                    cpus: int = 1, mem_size: int = MEM_SIZE, screen: bool = False, single_user: bool = True) -> bytes:
    managed = mem_size - FB_SIZE
    ba = bytearray(0x1000)
    struct.pack_into("<HH", ba, 0, 2, 2)
    struct.pack_into("<4Q", ba, 8, VIRT_BASE, PHYS_BASE, managed, top_of_kernel_data(rd_size))
    # Not displayed; the loader replaces it with the UEFI screen if there is one.
    struct.pack_into("<6Q", ba, BA_VIDEO, PHYS_BASE + managed, 1, 4096, 1024, 768, 32)
    struct.pack_into("<QI", ba, 0x60, VIRT_BASE + (DT_PA - PHYS_BASE), dt_size)
    root = "-s" if root_uuid and single_user else ""
    # Bit 0 sends the console to the UART instead of the screen; bit 1 reads typing from the UART.
    serial = 2 if screen else 3
    # -engineering_sample_hide_status: hw.engineering_sample reads 1 otherwise, and Geekbench Browser drops the results.
    # Every NVMe waiter polls by default (nvme_bcm2712.cpp says why); extra_args may set another count.
    pollers = "" if "malum_nvme_pollers=" in extra_args else "malum_nvme_pollers=63"
    # fips_mode=64: corecrypto's self-test at boot skips the hash of its own code, as on the Pi 5. Then the shim may rewrite
    # the pointer-authentication instructions there; else each return in it is emulated, 80 million in the first 6 minutes.
    cmdline = (f"debug=0x14e serial={serial} -v -noprogressonce keepsyms=1 -vm_compressor_wk_sw -engineering_sample_hide_status fips_mode=64 "
               f"{pollers} cpus={cpus} {root} {extra_args}")
    cmdline = " ".join(cmdline.split())
    encoded = cmdline.encode("ascii")
    if len(encoded) > 1023:
        raise ValueError(f"boot-args are {len(encoded)} bytes; XNU's CommandLine holds at most 1023 + NUL")
    ba[0x6C:0x6C + len(encoded)] = encoded
    struct.pack_into("<Q", ba, 0x478, managed)
    return bytes(ba)


def opengl_args(binaries: list[bytes], extra_args: str) -> str:
    """The boot argument for OpenGL windows (gl_surfaces_altra.hpp), when every desktop Metal plug-in the payload trusts
    can open one. With an older plug-in Apple's OpenGL layer would abort each app that uses OpenGL."""
    plugins = [b for b in binaries if b"RavynV3DMTLDevice" in b]
    if "malum_opengl=" in extra_args or not plugins or not all(b"newGLDrawable" in b for b in plugins):
        return ""
    return " malum_opengl=1"


def pack_payload(segments: list[tuple[int, bytes]], rd_size: int = 0, mem_size: int = MEM_SIZE) -> bytes:
    """Serialize header and segments. segments holds (physical address, data)."""
    region_size = PHYS_BASE + mem_size - REGION_PA
    top_kd = top_of_kernel_data(rd_size)
    # XNU writes its first page tables just above top_kd with the MMU off, so no dirty cache line may remain there.
    clean_size = top_kd - REGION_PA + 0x400000
    if not 0 < len(segments) <= MAX_SEGMENTS:
        raise ValueError(f"{len(segments)} segments; the format holds 1 to {MAX_SEGMENTS}")
    end = REGION_PA
    for pa, data in sorted(segments):
        if pa < end or pa + len(data) > top_kd:
            raise ValueError(f"segment at {pa:#x} (+{len(data):#x}) overlaps its neighbor or the region end")
        end = pa + len(data)
    header = HEADER.pack(PAYLOAD_MAGIC, FORMAT_VERSION, len(segments), REGION_PA, region_size, clean_size,
                         EL2_PA, HANDOFF_PA, UART_PA, GICD_PA, GICR_PA, GICR_SIZE, BOOT_FRAME, BOOT_MPIDR,
                         CNTFRQ_HZ, BA_PA + BA_VIDEO, int(MACHINE.get("GPU_DMA_PA", "0"), 0),
                         int(MACHINE.get("GPU_DMA_SIZE", "0"), 0), int(MACHINE.get("GPU_VRAM_PA", "0"), 0),
                         int(MACHINE.get("GPU_VRAM_SIZE", "0"), 0))
    table, body = bytearray(), bytearray()
    for pa, data in segments:
        body += bytes(-len(body) % ALIGN)
        table += SEGMENT.pack(ALIGN + len(body), pa, len(data))
        body += data
    return (header + table).ljust(ALIGN, b"\0") + bytes(body)


def build_handoff() -> bytes:
    entry_pa = KC_PA + (KERNEL_ENTRY_VA - VMA2_VIRT_BASE)
    return struct.pack("<QII6Q", HANDOFF_MAGIC, FORMAT_VERSION, 0, UART_PA, entry_pa, BA_PA, GICD_PA, GICR_PA,
                       GICR_SIZE)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kernelcache", type=Path, default=WORK / "vma2_arm64_e.img",
                    help="output of inject_el1_shim.py and build_malum_kext.py --altra")
    ap.add_argument("--devicetree", type=Path, default=DOWNLOADS / "DeviceTree.vma2macosap.bin")
    ap.add_argument("--trustcache", type=Path, action="append", required=True,
                    help="raw or IM4P TrustCache; repeat to merge several")
    ap.add_argument("--trust-binary", type=Path, action="append", default=[], help="also trust this signed Mach-O, all its architectures")
    root = ap.add_mutually_exclusive_group()
    root.add_argument("--nvme-root", action="store_true",
                      help="boot single-user from the Base System on the NVMe (harness/astra-install)")
    root.add_argument("--with-ramdisk", action="store_true",
                      help="boot single-user from WORK/ramdisk_gpt.raw (extract_ipsw.py --ramdisk)")
    root.add_argument("--macos", action="store_true",
                      help="boot the full system on the NVMe (harness/astra-install-macos)")
    ap.add_argument("--single-user", action="store_true", help="with --macos: stop at a root shell")
    ap.add_argument("--cpus", type=int,
                    help=f"1 to {min(XNU_MAX_CPUS, BOARD_CPUS)}; default all. "
                         f"Above {MASK_BITS} uses a second processor set, slower for some work")
    ap.add_argument("--pset-split", type=int, metavar="N",
                    help=f"debug: put CPUs from N on in a second processor set, as above {MASK_BITS} CPUs")
    ap.add_argument("--ticket-patch", action="store_true",
                    help="debug: change the kernel's ticket locks as for 128 CPUs, with fewer")
    ap.add_argument("--ram", type=int, metavar="GIB", default=min(256, MAX_RAM_GIB), help=f"macOS's RAM: 8 to {MAX_RAM_GIB}; default %(default)s")
    ap.add_argument("--screen", action="store_true",
                    help="console on the UEFI screen; typing still comes from serial")
    ap.add_argument("--no-usb", action="store_true", help="leave the USB controller alone")
    ap.add_argument("--usb-layout", type=Path, default=Path("build/malum-kext/apple_usb.json"),
                    help="written by build_malum_kext.py --altra")
    ap.add_argument("--desktop", action="store_true", help="a display for WindowServer on the UEFI screen")
    ap.add_argument("--extra-args", default="", help="extra XNU boot-args")
    ap.add_argument("--watch", action="store_true",
                    help=f"debug: the stub prints XNU's PC, fault registers and backtrace; with several CPUs, "
                         f"only after 200 seconds (not usable at {min(XNU_MAX_CPUS, BOARD_CPUS)} CPUs: no spare)")
    ap.add_argument("--out", type=Path, default=WORK / "payload.bin")
    args = ap.parse_args()
    mem_size = ram_size(args.ram)
    if args.cpus is None:
        args.cpus = default_cpus(BOARD_CPUS, args.watch)

    trusted = [p.read_bytes() for p in args.trust_binary]
    tc = external_trustcache([p.read_bytes() for p in args.trustcache], [cdhash(s) for b in trusted for s in slices(b)])
    if len(tc) > KC_PA - PHYS_BASE:
        raise SystemExit(f"TrustCache is {len(tc):,} B; only {KC_PA - PHYS_BASE:,} B fit below the kernel")
    rd = (WORK / "ramdisk_gpt.raw").read_bytes() if args.with_ramdisk else b""
    root_uuid = (RD_VOLUME_UUID if args.with_ramdisk else BASE_VOLUME_UUID if args.nvme_root
                 else MACOS_VOLUME_UUID if args.macos else "")
    frame_va = int(json.loads(args.usb_layout.read_text())["msi_frame_va"], 0)
    dt = build_devicetree(args.devicetree.read_bytes(), len(tc), len(rd), root_uuid, args.cpus, mem_size,
                          0 if args.no_usb else KC_PA + frame_va - VMA2_VIRT_BASE, args.desktop)
    extra_args = args.extra_args + (" altra_desktop=1" if args.desktop else "")
    extra_args += opengl_args(trusted, extra_args) if args.desktop else ""
    extra_args += I210_ARGS if "ETH" in MACHINE and not args.no_usb else ""
    segments = [
        (RTC_PA, bytes(RTC_SIZE)),
        (HANDOFF_PA, build_handoff()),
        (EL2_PA, build_stub(args.out.parent, args.watch, args.cpus, args.pset_split)),
        (PHYS_BASE, tc),
        (KC_PA, xnu_clock.patch_clock(patch_kernel(args.kernelcache.read_bytes(), args.cpus, args.pset_split, args.ticket_patch), CNTFRQ_HZ)),
        (DT_PA, dt),
        (BA_PA, build_boot_args(len(dt), extra_args, len(rd), root_uuid, args.cpus,
                                mem_size, args.screen, args.single_user or not args.macos)),
    ]
    payload = pack_payload(segments + ([(RD_PA, rd)] if rd else []), len(rd), mem_size)
    tmp = args.out.with_name(args.out.name + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, args.out)
    print(f"[ALTRA] {args.out}: {len(payload):,} B, XNU memory {PHYS_BASE:#x} +{mem_size - FB_SIZE:#x}")


if __name__ == "__main__":
    main()
