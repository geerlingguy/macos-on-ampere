#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Write a machine's config for pack_altra.py from its own Linux: ACPI tables, sysfs and the kernel log.

Run as root on the machine:  machine_conf.py NAME --macos-nvme SERIAL --usb SEG:BUS:DEV.FN [--gpu SEG:BUS:DEV.FN]
                  [--ethernet SEG:BUS:DEV.FN] [--sfp SEG:BUS:DEV.FN[,SEG:BUS:DEV.FN]] > NAME.conf
The macOS drive and the USB controller are named, never guessed. Everything else is read: MADT (GIC, CPUs),
SPCR (UART), MCFG (ECAM per PCI segment), IORT (SMMUv3 per segment), /proc/iomem (RAM), sysfs (PCI),
the DSDT's _PRT (a spare interrupt for the network port), SMBIOS (the names About This Mac shows),
and the kernel log for the timer frequency and each CPU's redistributor frame, which no table records.
"""

from __future__ import annotations

import argparse
import datetime
import os
import re
import struct
import subprocess
import sys

TABLES = "/sys/firmware/acpi/tables"
GICR_FRAME_SIZE = 0x20000
MIN_RAM_GIB = 8
BDF = r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]"


def table(name: str) -> bytes:
    with open(os.path.join(TABLES, name), "rb") as f:
        return f.read()


def madt() -> dict:
    m = table("APIC")
    out = {"mpidrs": [], "gicrs": 0}
    o = 44
    while o + 2 <= len(m) and m[o + 1] >= 2:
        kind, length = m[o], m[o + 1]
        if kind == 0xB and struct.unpack_from("<I", m, o + 12)[0] & 1:  # GICC, enabled
            out["mpidrs"].append(struct.unpack_from("<Q", m, o + 68)[0])
        elif kind == 0xC:  # GICD
            out["gicd"] = struct.unpack_from("<Q", m, o + 8)[0]
        elif kind == 0xE:  # GICR discovery range
            out["gicr"], out["gicr_size"] = struct.unpack_from("<QI", m, o + 4)
            out["gicrs"] += 1
        o += length
    return out


def spcr_uart() -> int:
    s = table("SPCR")
    if s[40] != 0:  # address space: system memory
        sys.exit("SPCR's UART is not memory-mapped")
    return struct.unpack_from("<Q", s, 44)[0]


def mcfg() -> dict[int, int]:
    c = table("MCFG")
    ecam = {}
    for o in range(44, len(c) - 15, 16):
        base, seg, start_bus = struct.unpack_from("<QHB", c, o)
        if start_bus != 0:
            sys.exit(f"segment {seg}'s ECAM starts at bus {start_bus}; only bus 0 is handled")
        ecam[seg] = base
    return ecam


def iort_smmus() -> dict[int, int]:
    """The SMMUv3 each PCI segment's root complex maps through."""
    t = table("IORT")
    count, first = struct.unpack_from("<II", t, 36)
    nodes, o = {}, first
    for _ in range(count):
        nodes[o] = t[o]
        o += struct.unpack_from("<H", t, o + 1)[0]
    smmu = {}
    for o, kind in nodes.items():
        if kind != 2:  # root complex
            continue
        nmap, ref = struct.unpack_from("<II", t, o + 8)
        seg = struct.unpack_from("<I", t, o + 28)[0]
        for k in range(nmap):
            out = struct.unpack_from("<I", t, o + ref + 20 * k + 12)[0]
            if nodes.get(out) == 4:  # SMMUv3
                smmu[seg] = struct.unpack_from("<Q", t, out + 16)[0]
    return smmu


def largest_ram() -> tuple[int, int]:
    best = (0, 0)
    with open("/proc/iomem") as f:
        for line in f:
            m = re.match(r"\s*([0-9a-f]+)-([0-9a-f]+) : System RAM$", line)
            if m:
                lo, hi = int(m[1], 16), int(m[2], 16) + 1
                best = max(best, (hi - lo, lo))
    if not best[0]:
        sys.exit("no System RAM in /proc/iomem (run as root)")
    return best[1], best[0]


GPU_DMA_SIZE = 768 << 20  # the desktop takes 128 MiB, each app with Metal up to 128 as it needs it


def gpu_dma_window() -> tuple[int, int]:
    """Host memory for the GPU to write: its MC reaches 40 bits (amdgpu's gmc_v8_0.c sets a 40-bit DMA mask) and
    macOS's RAM lies higher. GPU_DMA_SIZE from the middle of the largest System RAM range below 4 GiB, 4 MiB
    aligned (the AGP aperture's unit); the loader refuses to boot unless UEFI leaves it free."""
    best = (0, 0)
    with open("/proc/iomem") as f:
        for line in f:
            m = re.match(r"\s*([0-9a-f]+)-([0-9a-f]+) : System RAM$", line)
            if m and int(m[2], 16) < 1 << 32:
                lo, hi = int(m[1], 16), int(m[2], 16) + 1
                best = max(best, (hi - lo, lo))
    size, lo = best
    pa = (lo + size // 2 - GPU_DMA_SIZE // 2) & ~((4 << 20) - 1)
    if pa < lo or pa + GPU_DMA_SIZE > lo + size:
        sys.exit("no System RAM below 4 GiB for the GPU's DMA window")
    return pa, GPU_DMA_SIZE


def kernel_log() -> str:
    try:
        return subprocess.run(["journalctl", "-k", "-b", "0", "--no-pager"], capture_output=True, text=True).stdout
    except OSError:
        return subprocess.run(["dmesg"], capture_output=True, text=True).stdout


def redistributors(log: str, gic: dict) -> dict[int, int]:
    """The redistributor frame of each CPU by MPIDR, as Linux found them. An Altra with fewer cores than its family's
    largest may have frames without a CPU, and the MADT's range covers 128 of them on every model."""
    frames = {}
    for m in re.finditer(r"CPU\d+: found redistributor ([0-9a-f]+) region \d+:0x([0-9a-f]+)", log):
        frame, rest = divmod(int(m[2], 16) - gic["gicr"], GICR_FRAME_SIZE)
        if rest or not 0 <= frame < gic["gicr_size"] // GICR_FRAME_SIZE:
            sys.exit(f"CPU {m[1]}'s redistributor is not in the MADT's range")
        frames[int(m[1], 16)] = frame
    if set(frames) != set(gic["mpidrs"]):
        sys.exit(f"the kernel log has {len(frames)} CPUs' redistributors, the MADT {len(gic['mpidrs'])} CPUs: reboot Linux "
                 "with all of them on (no maxcpus= or nr_cpus=) and run again")
    return frames


def spans(numbers: list[int]) -> str:
    """0-3,8 for [0, 1, 2, 3, 8]."""
    out = []
    for n in sorted(numbers):
        if out and out[-1][1] == n - 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def processor(smbios: bytes) -> tuple[str, int]:
    """The first processor's Version string (SMBIOS type 4, offset 16), such as Ampere(R) Altra(R) Max Processor,
    without the marks and the last word, and its Max Speed in MHz (offset 20). Empty and 0 if the firmware gives none."""
    o = 0
    while o + 4 <= len(smbios):
        kind, length = smbios[o], smbios[o + 1]
        end = smbios.find(b"\0\0", o + length)
        if length < 4 or end < 0:
            break
        if kind == 4 and length >= 22:
            strings, number = smbios[o + length:end].split(b"\0"), smbios[o + 16]
            name = strings[number - 1].decode("ascii", "ignore") if 0 < number <= len(strings) else ""
            return " ".join(re.sub(r"\((R|TM)\)|\bProcessor\b", " ", name).split()), struct.unpack_from("<H", smbios, o + 20)[0]
        o = end + 2
    return "", 0


def names() -> dict[str, str]:
    """What About This Mac says about the machine and its chip. What the firmware lacks is left out."""
    model = read("/sys/class/dmi/id/product_name")
    with open("/sys/firmware/dmi/tables/DMI", "rb") as f:
        chip, mhz = processor(f.read())
    return {key: str(value) for key, value in (("MODEL", model), ("CHIP", chip), ("CPU_MHZ", mhz)) if value}


def pci(bdf: str) -> str:
    path = f"/sys/bus/pci/devices/{bdf}"
    if not os.path.isdir(path):
        sys.exit(f"no PCI device {bdf}")
    return path


def read(path: str) -> str:
    with open(path) as f:
        return f.read().strip()


def pci_id(path: str) -> int:
    return int(read(path + "/device"), 16) << 16 | int(read(path + "/vendor"), 16)


def parse_bdf(bdf: str) -> tuple[int, int, int, int]:
    m = re.fullmatch(r"([0-9a-f]{4}):([0-9a-f]{2}):([0-9a-f]{2})\.([0-7])", bdf)
    if not m:
        sys.exit(f"not a PCI address: {bdf}")
    return int(m[1], 16), int(m[2], 16), int(m[3], 16), int(m[4])


def nvme_by_serial(serial: str) -> str:
    found = [n for n in os.listdir("/sys/class/nvme") if read(f"/sys/class/nvme/{n}/serial") == serial]
    if len(found) != 1:
        sys.exit(f"need exactly one NVMe with serial {serial}, found {len(found)}")
    with open("/proc/mounts") as f:
        mounted = {line.split()[0].rsplit("/", 1)[-1] for line in f}
    for blk in os.listdir(f"/sys/class/nvme/{found[0]}"):
        if not re.fullmatch(found[0] + r"n\d+", blk):
            continue
        for part in [blk] + [p for p in os.listdir(f"/sys/class/block/{blk}") if p.startswith(blk + "p")]:
            if part in mounted or os.listdir(f"/sys/class/block/{part}/holders"):
                sys.exit(f"the drive with serial {serial} is in use by this Linux ({part})")
    return os.path.basename(os.path.realpath(f"/sys/class/nvme/{found[0]}/device"))


def gpu_bars(bdf: str, log: str, intel: bool = False) -> dict[str, int]:
    """The GPU's VRAM aperture (largest prefetchable memory BAR), register BAR (non-prefetchable, 256 KiB or more)
    and option ROM as UEFI set them, from the kernel log's first lines about the card: a bus reset since then
    (harness/astra-navi) or Linux itself may have moved or resized what sysfs shows. Nothing reads an Intel card's ROM."""
    bars, rom = {}, None
    for m in re.finditer(re.escape(bdf) + r": (?:BAR (\d)|(ROM)) \[mem (0x[0-9a-f]+)-(0x[0-9a-f]+)((?: \w+)*)\](?!: )", log):
        lo, size = int(m[3], 16), int(m[4], 16) - int(m[3], 16) + 1
        if m[2]:
            rom = rom or (lo, size)
        else:
            bars.setdefault(m[1], (lo, size, "pref" in m[5].split()))
    if any(b[0] == 0 for b in bars.values()):
        return assigned_bars(bdf, intel)
    vram = max((b for b in bars.values() if b[2]), key=lambda b: b[1], default=None)
    regs = next((b for b in bars.values() if not b[2] and b[1] >= 256 << 10), None)
    if intel:  # its registers are BAR 0, prefetchable too
        regs, rom = bars.get("0"), rom or (0, 0)
    if not vram or not regs or not rom:
        sys.exit(f"the kernel log lacks the BARs or ROM UEFI gave {bdf} (log rotated?): reboot Linux and run this again")
    return {"GPU_VRAM_PA": vram[0], "GPU_VRAM_SIZE": vram[1], "GPU_REGS_PA": regs[0], "GPU_REGS_SIZE": regs[1],
            "GPU_ROM_PA": rom[0], "GPU_ROM_SIZE": rom[1]}


def assigned_bars(bdf: str, intel: bool = False) -> dict[str, int | str]:
    """The same for a card that UEFI gave no addresses (seen with a 128 GiB BAR): the ones Linux chose, for
    malum-kext/gpu_pci_altra.cpp to write into the card and the bridge above it."""
    dev = pci(bdf)
    bridges = bridges_above(dev)
    if len(bridges) != 1:
        sys.exit(f"UEFI gave {bdf} no addresses, and it has {len(bridges)} PCI bridges above it; the kext handles 1")
    with open(dev + "/config", "rb") as f:
        card = struct.unpack("<16I", f.read(64))
    with open(pci(bridges[0]) + "/config", "rb") as f:
        bridge = struct.unpack("<16I", f.read(64))
    size = lambda lo, hi, _: hi - lo + 1
    res = [tuple(int(x, 16) for x in line.split()) for line in read(dev + "/resource").splitlines()[:7]]
    mem = [r for r in res[:6] if r[0] and r[2] & 0x200]  # IORESOURCE_MEM
    vram = max((r for r in mem if r[2] & 0x2000), key=lambda r: size(*r), default=None)  # IORESOURCE_PREFETCH
    regs = next((r for r in mem if not r[2] & 0x2000 and size(*r) >= 256 << 10), None)
    if intel:
        regs = res[0] if res[0] in mem else None
    if not vram or not regs or (not intel and not res[6][0]):
        sys.exit(f"neither UEFI nor Linux gave {bdf} addresses for its registers, memory and ROM")
    if any((card[4 + i] & ~0xF) != r[0] & 0xFFFFFFFF for i, r in enumerate(res[:6]) if r in mem):
        sys.exit(f"{bdf}'s BARs aren't what sysfs says: is a driver resetting it?")
    conf = {"GPU_VRAM_PA": vram[0], "GPU_VRAM_SIZE": size(*vram), "GPU_REGS_PA": regs[0], "GPU_REGS_SIZE": size(*regs),
            "GPU_ROM_PA": res[6][0], "GPU_ROM_SIZE": size(*res[6]) if res[6][0] else 0, "GPU_BRIDGE": bridges[0],
            "GPU_BRIDGE_WINDOWS": ",".join(f"{x:#x}" for x in bridge[8:12]), "GPU_BARS": ",".join(f"{x:#x}" for x in card[4:10])}
    sound = sound_bars(f"{dev[:-1]}1") if bdf.endswith(".0") else None
    if sound:
        conf["GPU_SOUND_BARS"] = ",".join(f"{x:#x}" for x in sound)
    return conf


def sound_bars(dev: str) -> tuple[int, int] | None:
    """BAR0 and 1 of the card's HD Audio function, or None if there is none or Linux gave it no address."""
    if not os.path.isdir(dev):
        return None
    with open(dev + "/config", "rb") as f:
        head = struct.unpack("<16I", f.read(64))
    if head[2] >> 16 != 0x0403 or not head[4] & ~0xF or head[4] & 1:
        return None
    return head[4], head[5]


def switch_sound(gpu: str, bridges: list[str]) -> str | None:
    """The HD Audio function behind another port of the switch that the card has (an Arc's), or None."""
    top = os.path.dirname(os.path.dirname(os.path.realpath(gpu)))  # the switch's upstream port
    if os.path.basename(top) != bridges[-2]:
        return None
    for port in sorted(os.listdir(top)):
        for bdf in sorted(os.listdir(f"{top}/{port}")) if os.path.isdir(f"{top}/{port}") and re.fullmatch(BDF, port) else []:
            dev = f"{top}/{port}/{bdf}"
            if re.fullmatch(BDF, bdf) and read(dev + "/class").startswith("0x0403") and read(dev + "/vendor") == read(gpu + "/vendor"):
                return bdf
    return None


I210_ID = 0x15338086  # the only Ethernet chip malum-kext/i210_pci_altra.cpp lists


def bridges_above(dev: str) -> list[str]:
    """The PCI bridges between a device's root bus and the device, from its sysfs path."""
    path = os.path.realpath(dev).split("/")
    return [p for p in path[:-1] if re.fullmatch(BDF, p)]


BNXT_ID = 0x16D714E4  # the only chip malum-kext/eth_bnxt_altra.cpp drives


def firmware_bar(bdf: str, bar: int, log: str) -> int:
    """A BAR as UEFI set it, which is what macOS finds: Linux may move it, and sysfs shows only the new place."""
    m = re.search(re.escape(bdf) + rf": (?:BAR {bar}|reg {0x10 + 4 * bar:#x}:) \[mem (0x[0-9a-f]+)-0x[0-9a-f]+"
                  r"(?: 64bit)?(?: pref)?\](?!: assigned)", log)
    if not m:
        sys.exit(f"the kernel log has no line with the BAR {bar} UEFI gave {bdf} (log rotated?): reboot Linux and run this again")
    return int(m[1], 16)


def aml_int(t: bytes, o: int) -> tuple[int, int]:
    """An AML integer constant and the offset after it."""
    if t[o] in (0x00, 0x01):  # ZeroOp, OneOp
        return t[o], o + 1
    size = {0x0A: 1, 0x0B: 2, 0x0C: 4, 0x0E: 8}.get(t[o])
    if not size:
        raise ValueError(f"no integer at {o:#x}")
    return int.from_bytes(t[o + 1:o + 1 + size], "little"), o + 1 + size


def aml_length(t: bytes, o: int) -> tuple[int, int]:
    """The offsets where the contents after an AML PkgLength start and end."""
    more = t[o] >> 6
    length = t[o] & (0x0F if more else 0x3F)
    for i in range(more):
        length |= t[o + 1 + i] << (4 + 8 * i)
    return o + 1 + more, o + length


def interrupt_routes(t: bytes, seg: int) -> dict[tuple[int, int], int]:
    """GIC INTID by (root bus device, pin 0 to 3) from the _PRT of a PCI segment's host bridge in the DSDT."""
    bodies = []
    for m in re.finditer(rb"\x5b\x82", t):  # DeviceOp
        start, end = aml_length(t, m.end())
        body = t[start:end]
        s, p = body.find(b"\x08_SEG"), body.find(b"\x08_PRT\x12")  # NameOp, and for _PRT PackageOp
        if s >= 0 and p >= 0 and aml_int(body, s + 5)[0] == seg:
            bodies.append((len(body), body, p + 6))
    if not bodies:
        sys.exit(f"the DSDT has no _PRT package for PCI segment {seg}")
    _, body, o = min(bodies)  # the innermost device that has both
    routes = {}
    o, end = aml_length(body, o)
    o += 1  # number of entries
    while o < end:
        start, after = aml_length(body, o + 1)
        try:
            address, q = aml_int(body, start + 1)
            pin, q = aml_int(body, q)
            source, q = aml_int(body, q)
            intid, q = aml_int(body, q)
        except ValueError:
            source = 1
        if body[o] != 0x12 or source:
            sys.exit(f"the _PRT of PCI segment {seg} has an entry that is not a plain interrupt number")
        routes[address >> 16, pin] = intid
        o = after
    return routes


def root_pin(bdf: str) -> tuple[int, int] | None:
    """The root bus device and pin (0 to 3) a function's INTx arrives at, or None if it has no interrupt pin.
    Every bridge on the way turns the pin by the device number below it (PCI-to-PCI Bridge specification 9.1)."""
    with open(pci(bdf) + "/config", "rb") as f:
        pin = f.read(64)[61] - 1
    if pin < 0:
        return None
    chain = bridges_above(pci(bdf)) + [bdf]
    for below in reversed(chain[1:]):
        pin = (pin + parse_bdf(below)[2]) % 4
    return parse_bdf(chain[0])[2], pin


def spare_intid(routes: dict[tuple[int, int], int], pins: set[tuple[int, int]], taken: set[int]) -> int:
    """An interrupt ACPI gives this segment that none of its functions raises and Linux does not use."""
    used = {routes[p] for p in pins if p in routes} | taken
    free = sorted(set(routes.values()) - used)
    if not free:
        sys.exit("this PCI segment has no spare interrupt line for the network port")
    return free[0]


def ethernet_intid(bdf: str) -> int:
    """The interrupt for Apple's driver. The kext raises it by hand with the card's own INTx off, so it need not be
    the card's; on the Astra that one is the USB controller's too."""
    seg = parse_bdf(bdf)[0]
    pins = {root_pin(d) for d in os.listdir("/sys/bus/pci/devices") if parse_bdf(d)[0] == seg}
    taken = set()
    for irq in os.listdir("/sys/kernel/irq"):
        hwirq = read(f"/sys/kernel/irq/{irq}/hwirq")
        if hwirq and read(f"/sys/kernel/irq/{irq}/chip_name").startswith("GIC"):
            taken.add(int(hwirq))
    return spare_intid(interrupt_routes(table("DSDT"), seg), pins - {None}, taken)


def sfp_ports(ports: list[str], ecam: dict[int, int], smmu: dict[int, int], log: str) -> dict:
    """The ports of one BCM57414. They share the bridges above the card, and so a segment."""
    for bdf in ports:
        if pci_id(pci(bdf)) != BNXT_ID:
            sys.exit(f"{bdf} is not a Broadcom BCM57414 ({BNXT_ID & 0xffff:04x}:{BNXT_ID >> 16:04x})")
    if len(ports) > 2 or len({bdf[:-2] for bdf in ports}) != 1 or len(set(ports)) != len(ports):
        sys.exit("name one or two different ports of the same card")
    seg, bridges = parse_bdf(ports[0])[0], bridges_above(pci(ports[0]))
    if seg not in ecam or seg not in smmu:
        sys.exit(f"segment {seg} has no ECAM or SMMUv3 in ACPI")
    if not 1 <= len(bridges) <= 4:
        sys.exit(f"{ports[0]} has {len(bridges)} PCI bridges above it; the kext handles 1 to 4")
    bars = lambda n: ",".join(f"{firmware_bar(bdf, n, log):#x}" for bdf in ports)
    return {"SFP": ",".join(ports), "SFP_ID": BNXT_ID, "SFP_ECAM": ecam[seg], "SFP_SMMU": smmu[seg],
            "SFP_REGS_PA": bars(0), "SFP_BELLS_PA": bars(2), "SFP_BRIDGES": ",".join(bridges)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("name")
    ap.add_argument("--macos-nvme", required=True, metavar="SERIAL", help="the drive macOS may use, by serial")
    ap.add_argument("--usb", required=True, metavar="BDF", help="the xHCI controller to give macOS")
    ap.add_argument("--gpu", metavar="BDF", help="a PCIe GPU for macOS to list (optional)")
    ap.add_argument("--ethernet", metavar="BDF", help="an Intel I210 network port for macOS to drive (optional)")
    ap.add_argument("--sfp", metavar="BDF[,BDF]", help="ports of a Broadcom BCM57414 for macOS to drive (optional)")
    args = ap.parse_args()

    gic = madt()
    if not gic.get("gicd") or not gic.get("gicr") or not gic["mpidrs"]:
        sys.exit("MADT has no GICD, GICR range or enabled CPUs")
    if gic["gicrs"] != 1:
        sys.exit(f"the MADT has {gic['gicrs']} redistributor ranges, one per socket; only one-socket machines are handled")
    log = kernel_log()
    m = re.search(r"CPU0: found redistributor ([0-9a-f]+) region \d+:0x([0-9a-f]+)", log)
    t = re.search(r"arch_timer: cp15 timers? running at ([0-9.]+)MHz", log)
    if not m or not t:
        sys.exit("the kernel log has lost its boot messages; reboot Linux and run again")
    boot_mpidr, frames = int(m[1], 16), redistributors(log, gic)
    ram_pa, ram_size = largest_ram()
    if ram_size >> 30 < MIN_RAM_GIB:
        sys.exit("the largest RAM range is too small")
    ecam, smmu = mcfg(), iort_smmus()

    nvme_ep = nvme_by_serial(args.macos_nvme)
    nvme_rp = os.path.basename(os.path.dirname(os.path.realpath(pci(nvme_ep))))
    usb = pci(args.usb)
    if read(usb + "/class") != "0x0c0330":
        sys.exit(f"{args.usb} is not an xHCI controller")
    bar = int(read(usb + "/resource").split()[0], 16)
    irq = read(usb + "/irq")
    intid = int(read(f"/sys/kernel/irq/{irq}/hwirq"))

    v = names() | {
        "UART_PA": spcr_uart(), "GICD_PA": gic["gicd"], "GICR_PA": gic["gicr"], "GICR_SIZE": gic["gicr_size"],
        "CPUS": len(gic["mpidrs"]), "BOOT_MPIDR": boot_mpidr, "BOOT_FRAME": frames[boot_mpidr],
        "CPU_FRAMES": spans(list(frames.values())),
        "CNTFRQ_HZ": round(float(t[1]) * 1e6), "RAM_PA": ram_pa, "RAM_GIB": ram_size >> 30,
        "MACOS_NVME_SERIAL": args.macos_nvme, "NVME_ROOT_PORT": nvme_rp, "NVME_ENDPOINT": nvme_ep,
        "NVME_ROOT_PORT_ID": pci_id(pci(nvme_rp)), "USB": args.usb, "USB_ID": pci_id(usb), "USB_BAR_PA": bar,
        "USB_INTID": intid,
    }
    for key, bdf in (("NVME", nvme_ep), ("USB", args.usb)):
        seg = parse_bdf(bdf)[0]
        if seg not in ecam or seg not in smmu:
            sys.exit(f"segment {seg} has no ECAM or SMMUv3 in ACPI")
        v[key + "_ECAM"], v[key + "_SMMU"] = ecam[seg], smmu[seg]
    if parse_bdf(nvme_rp)[0] != parse_bdf(nvme_ep)[0]:
        sys.exit("the NVMe's root port is on another segment")
    if args.gpu:
        gpu = pci(args.gpu)
        if not read(gpu + "/class").startswith("0x03"):
            sys.exit(f"{args.gpu} is not a display controller")
        seg = parse_bdf(args.gpu)[0]
        if seg not in ecam:
            sys.exit(f"segment {seg} has no ECAM in ACPI")
        v.update({"GPU": args.gpu, "GPU_ID": pci_id(gpu), "GPU_ECAM": ecam[seg]})
        if seg in smmu:
            v["GPU_SMMU"] = smmu[seg]
            v["GPU_DMA_PA"], v["GPU_DMA_SIZE"] = gpu_dma_window()
        bridges = bridges_above(gpu)
        if len(bridges) > 1:  # a switch on the card: UEFI may leave bus mastering off in it
            sound = switch_sound(gpu, bridges)
            if sound:
                v["GPU_SOUND"] = sound
                bridges += [b for b in bridges_above(pci(sound)) if b not in bridges]
            v["GPU_BRIDGES"] = ",".join(bridges)
        v.update(gpu_bars(args.gpu, log, v["GPU_ID"] & 0xffff == 0x8086))
    if args.ethernet:
        eth = pci(args.ethernet)
        if pci_id(eth) != I210_ID:
            sys.exit(f"{args.ethernet} is not an Intel I210 ({I210_ID & 0xffff:04x}:{I210_ID >> 16:04x})")
        seg, bridges = parse_bdf(args.ethernet)[0], bridges_above(eth)
        if seg not in ecam or seg not in smmu:
            sys.exit(f"segment {seg} has no ECAM or SMMUv3 in ACPI")
        if not 1 <= len(bridges) <= 4:
            sys.exit(f"{args.ethernet} has {len(bridges)} PCI bridges above it; the kext handles 1 to 4")
        v.update({"ETH": args.ethernet, "ETH_ID": I210_ID, "ETH_ECAM": ecam[seg], "ETH_SMMU": smmu[seg],
                  "ETH_BAR_PA": firmware_bar(args.ethernet, 0, log), "ETH_BRIDGES": ",".join(bridges),
                  "ETH_INTID": ethernet_intid(args.ethernet)})
    if args.sfp:
        v.update(sfp_ports(args.sfp.split(","), ecam, smmu, log))

    print(f"# {args.name}: written by machine_conf.py on {datetime.date.today()} from ACPI, sysfs and the kernel log")
    for key, val in v.items():
        print(f"{key}={val:#x}" if isinstance(val, int) and key not in ("CPUS", "BOOT_FRAME", "CNTFRQ_HZ", "RAM_GIB",
                                                                             "USB_INTID", "ETH_INTID") else f"{key}={val}")


if __name__ == "__main__":
    main()
