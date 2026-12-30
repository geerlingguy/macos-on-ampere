#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Deterministic unit tests for malum-xlate/pack_altra.py and the Altra EL2 stub."""
from __future__ import annotations

import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
XLATE = REPO_ROOT / "malum-xlate"
sys.path.insert(0, str(XLATE))
os.environ.setdefault("MALUM_MACHINE", str(REPO_ROOT.parent / "machines" / "astra.conf"))

import pack_altra as pa  # noqa: E402
import xnu_clock  # noqa: E402
import xnu_cpus  # noqa: E402
import xnu_psets  # noqa: E402
import xnu_ticket  # noqa: E402
from appledt import DeviceTree  # noqa: E402


def fake_kernelcache() -> bytearray:
    kc = bytearray(max(va for va, *_ in pa.KERNEL_PATCHES) - pa.VMA2_VIRT_BASE + 8)
    for va, fmt, old, _ in pa.KERNEL_PATCHES:
        struct.pack_into(fmt, kc, va - pa.VMA2_VIRT_BASE, old)
    return kc


class TestMachine(unittest.TestCase):
    def test_astra_matches_what_was_compiled_in(self) -> None:
        """machines/astra.conf gives the addresses the packer and the kext had built in before M10."""
        self.assertEqual((pa.UART_PA, pa.GICD_PA, pa.GICR_PA, pa.GICR_SIZE), (0x100002600000, 0x100100000000,
                                                                             0x100100140000, 128 * 0x20000))
        self.assertEqual((pa.BOOT_MPIDR, pa.BOOT_FRAME, pa.CNTFRQ_HZ), (0x120000, 36, 25_000_000))
        self.assertEqual((pa.ARM_IO_BASE, pa.REGION_PA, pa.MAX_RAM_GIB, pa.USB_BAR_PA),
                         (0x100000000000, 0x80100000000, 508, 0x11300000))
        props = dict(pa.machine_properties())
        number = lambda name: struct.unpack("<Q", props[name])[0]
        self.assertEqual(props["malum-nvme-serial"], b"51IF300SFQH1\0")
        self.assertEqual((number("malum-nvme-ecam"), number("malum-nvme-smmu"), number("malum-nvme-root-port"),
                          number("malum-nvme-endpoint"), number("malum-nvme-root-port-id")),
                         (0x3FFFF0000000, 0x3FFFE0000000, 1 << 15, 1 << 20, 0xE1011DEF))
        self.assertEqual((number("malum-usb-ecam"), number("malum-usb-smmu"), number("malum-usb-cfg"),
                          number("malum-usb-id"), number("malum-usb-bar"), number("malum-usb-intid")),
                         (0x27FFF0000000, 0x27FFE0000000, 4 << 20, 0x30421B21, 0x11300000, 148))

    def test_names_for_about_this_mac(self) -> None:
        self.assertEqual(dict(pa.product_properties(128)), {
            "product-name": b"Thelio Astra (128 cores, 3.0 GHz)\0", "product-description": b"Thelio Astra\0",
            "product-soc-name": b"Ampere Altra Max\0"})
        bare = {k: v for k, v in pa.MACHINE.items() if k != "CPU_MHZ"}  # written before it existed
        with mock.patch.dict(pa.MACHINE, bare, clear=True):
            self.assertEqual(dict(pa.product_properties(1))["product-name"], b"Thelio Astra (1 core)\0")
        bare = {k: v for k, v in bare.items() if k not in ("MODEL", "CHIP")}
        with mock.patch.dict(pa.MACHINE, bare, clear=True):
            self.assertEqual(pa.product_properties(128), [])

    def test_card_without_addresses_from_uefi(self) -> None:
        """The RTX PRO 6000's 128 GiB BAR: the BARs UEFI's log line shows are at 0, so Linux's go into the payload."""
        import machine_conf as mc
        bdf, up = "0004:01:00.0", "0004:00:01.0"
        log = "\n".join(f"pci {bdf}: BAR {n} [mem {r}]" for n, r in (
            (0, "0x00000000-0x03ffffff"), (1, "0x00000000-0x1fffffffff 64bit pref"), (3, "0x00000000-0x01ffffff 64bit pref")))
        bars = [0x20000000, 0xC, 0x2800, 0xC, 0x2820, 1]
        windows = [0x24002000, 0x01F10001, 0x2800, 0x2820]  # as Linux left them
        with tempfile.TemporaryDirectory() as root:
            bridge = Path(root, "pci0004:00", up)
            card = bridge / bdf
            card.mkdir(parents=True)
            (card / "config").write_bytes(struct.pack("<16I", 0x2BB410DE, 6, 0, 0, *bars, *[0] * 6))
            (bridge / "config").write_bytes(struct.pack("<16I", *[0] * 8, *windows, *[0] * 4))
            (card / "resource").write_text("\n".join(f"{lo:#018x} {hi:#018x} {flags:#018x}" for lo, hi, flags in (
                (0x20000000, 0x23FFFFFF, 0x40200), (0x280000000000, 0x281FFFFFFFFF, 0x14220C), (0, 0, 0),
                (0x282000000000, 0x282001FFFFFF, 0x14220C), (0, 0, 0), (0, 0x7F, 0x40101), (0x24000000, 0x2407FFFF, 0x46200))) + "\n")
            sound = bridge / "0004:01:00.1"
            with mock.patch.object(mc, "pci", lambda b: str({bdf: card, up: bridge}[b])):
                self.assertNotIn("GPU_SOUND_BARS", mc.gpu_bars(bdf, log))
                sound.mkdir()
                (sound / "config").write_bytes(struct.pack("<16I", 0x22E810DE, 6, 0x040300A1, 0x800000, 0x24080000, *[0] * 11))
                conf = mc.gpu_bars(bdf, log)
        self.assertEqual((conf["GPU_VRAM_PA"], conf["GPU_VRAM_SIZE"], conf["GPU_REGS_PA"], conf["GPU_REGS_SIZE"],
                          conf["GPU_ROM_PA"], conf["GPU_ROM_SIZE"], conf["GPU_BRIDGE"]),
                         (0x280000000000, 128 << 30, 0x20000000, 64 << 20, 0x24000000, 512 << 10, up))
        with mock.patch.dict(pa.MACHINE, {k: str(v) for k, v in conf.items()}):
            props = dict(pa.machine_properties())
        self.assertEqual(struct.unpack("<6I", props["malum-gpu-bars"]), tuple(bars))
        self.assertEqual(struct.unpack("<4I", props["malum-gpu-windows"]), tuple(windows))
        self.assertEqual(struct.unpack("<2I", props["malum-gpu-sound-bars"]), (0x24080000, 0))
        self.assertEqual(props["malum-gpu-bridge"], struct.pack("<Q", 1 << 15))
        self.assertNotIn("malum-gpu-bridge", dict(pa.machine_properties()))

    def test_processor_from_smbios(self) -> None:
        import machine_conf as mc
        entry = lambda kind, body, *strings: (bytes([kind, 4 + len(body), 0, 0]) + body +
                                              (b"".join(s + b"\0" for s in strings) or b"\0") + b"\0")
        cpu = lambda version, mhz, *strings: entry(4, bytes(12) + bytes([version]) + bytes(3) + struct.pack("<H", mhz) +
                                                   bytes(26), *strings)
        system = entry(1, b"\1\2", b"System76", b"Thelio Astra")
        name = b"Ampere(R) Altra(R) Max Processor"
        self.assertEqual(mc.processor(system + entry(32, bytes(7)) + cpu(2, 3000, b"Ampere(R)", name)), ("Ampere Altra Max", 3000))
        self.assertEqual(mc.processor(system + cpu(0, 0)), ("", 0))
        self.assertEqual(mc.processor(system), ("", 0))

    def test_default_cpus(self) -> None:
        for board, watch, cpus in ((128, False, 128), (128, True, 127), (96, False, 96), (32, True, 31), (1, True, 1)):
            self.assertEqual(pa.default_cpus(board, watch), cpus)

    def test_ethernet_is_optional(self) -> None:
        """Addresses here are made up: the Astra's come from astra-machine."""
        bare = {k: v for k, v in pa.MACHINE.items() if not k.startswith("ETH")}
        with mock.patch.dict(pa.MACHINE, bare, clear=True):
            self.assertFalse([n for n, _ in pa.machine_properties() if n.startswith("malum-eth")])
        eth = {"ETH": "0003:05:00.0", "ETH_ID": "0x15338086", "ETH_ECAM": "0x1000", "ETH_SMMU": "0x2000",
               "ETH_BAR_PA": "0x3000", "ETH_INTID": "150", "ETH_BRIDGES": "0003:00:05.0,0003:02:01.0"}
        with mock.patch.dict(pa.MACHINE, eth):
            props = dict(pa.machine_properties())
        self.assertEqual([struct.unpack("<Q", props["malum-eth-" + n])[0] for n in
                          ("ecam", "smmu", "cfg", "id", "bar", "intid")],
                         [0x1000, 0x2000, 5 << 20, 0x15338086, 0x3000, 150])
        self.assertEqual(struct.unpack("<2Q", props["malum-eth-bridges"]), (5 << 15, 2 << 20 | 1 << 15))

    def test_bridges_above_a_device(self) -> None:
        import machine_conf
        path = "/sys/devices/pci0003:00/0003:00:05.0/0003:05:00.0"
        with mock.patch("os.path.realpath", return_value=path):
            self.assertEqual(machine_conf.bridges_above("x"), ["0003:00:05.0"])

    def test_bar_is_firmwares_not_linuxs(self) -> None:
        import machine_conf
        other = "kernel: pci 0003:04:00.0: BAR 0 [mem 0x11300000-0x11307fff 64bit]\n"
        moved = "kernel: pci 0003:05:00.0: BAR 0 [mem 0x11500000-0x1157ffff]: assigned\n"
        first = "kernel: pci 0003:05:00.0: BAR 0 [mem 0x11200000-0x1127ffff]\n"
        self.assertEqual(machine_conf.firmware_bar("0003:05:00.0", 0, other + first + moved), 0x11200000)
        with self.assertRaisesRegex(SystemExit, "no line with the BAR 0 UEFI gave 0003:05:00.0"):
            machine_conf.firmware_bar("0003:05:00.0", 0, other + moved)

    def test_sfp_ports(self) -> None:
        """Lines and addresses as in logs/m0-run1-20261216-170843.log, where Linux then moves the BARs."""
        import machine_conf as mc
        a, b = "0002:03:00.0", "0002:03:00.1"
        line = lambda bdf, n, lo, end="": f"kernel: pci {bdf}: BAR {n} [mem {lo:#x}-{lo + 0xffff:#x} 64bit pref]{end}\n"
        log = (line(a, 0, 0x200000210000) + line(a, 2, 0x200000100000) + line(a, 4, 0x200000222000) +
               line(b, 0, 0x200000200000) + line(b, 2, 0x200000000000) + line(a, 0, 0x200000600000, ": assigned"))
        with mock.patch.object(mc, "pci", lambda bdf: bdf), mock.patch.object(mc, "pci_id", lambda _: mc.BNXT_ID), \
                mock.patch.object(mc, "bridges_above", return_value=["0002:00:03.0"]):
            conf = mc.sfp_ports([a, b], {2: 0x1000}, {2: 0x2000}, log)
            for bad in ([a, a], [a, "0002:04:00.0"]):
                self.assertRaises(SystemExit, mc.sfp_ports, bad, {2: 0x1000}, {2: 0x2000}, log)
        with mock.patch.dict(pa.MACHINE, {k: v if isinstance(v, str) else hex(v) for k, v in conf.items()}):
            props = dict(pa.machine_properties())
        two = lambda name: struct.unpack("<2Q", props["malum-sfp-" + name])
        self.assertEqual(two("cfg"), (3 << 20, 3 << 20 | 1 << 12))
        self.assertEqual(two("regs"), (0x200000210000, 0x200000200000))
        self.assertEqual(two("bells"), (0x200000100000, 0x200000000000))
        self.assertEqual(struct.unpack("<Q", props["malum-sfp-bridges"]), (3 << 15,))
        bare = {k: v for k, v in pa.MACHINE.items() if not k.startswith("SFP")}
        with mock.patch.dict(pa.MACHINE, bare, clear=True):
            self.assertFalse([n for n, _ in pa.machine_properties() if n.startswith("malum-sfp")])

    def test_redistributors_from_kernel_log(self) -> None:
        import machine_conf as mc
        line = "GICv3: CPU{}: found redistributor {:x} region 0:0x{:016x}\n".format
        cores = [36, 37, 0, 1, 5]
        mpidr = lambda f: f // 2 << 16 | f % 2 << 8
        gic = {"gicr": 0x100100140000, "gicr_size": 128 * 0x20000, "mpidrs": [mpidr(f) for f in cores]}
        log = "".join(line(i, mpidr(f), gic["gicr"] + f * 0x20000) for i, f in enumerate(cores))
        frames = mc.redistributors(log, gic)
        self.assertEqual(frames, {mpidr(f): f for f in cores})
        self.assertEqual(mc.spans(list(frames.values())), "0-1,5,36-37")
        self.assertEqual(mc.spans(list(range(128))), "0-127")
        with self.assertRaisesRegex(SystemExit, "4 CPUs' redistributors, the MADT 5 CPUs"):
            mc.redistributors(log[:log.rindex("GICv3")], gic)
        with self.assertRaisesRegex(SystemExit, "not in the MADT's range"):
            mc.redistributors(log, gic | {"gicr_size": 0x20000})

    @staticmethod
    def aml(op: bytes, body: bytes) -> bytes:
        """An AML object with a PkgLength."""
        if len(body) < 0x3F:
            return op + bytes([len(body) + 1]) + body
        n = len(body) + 2
        return op + bytes([0x40 | n & 0xF, n >> 4]) + body

    def host_bridge(self, seg: int, first: int, source: bytes = b"\0") -> bytes:
        """A made-up host bridge: devices 1 and 2, each with INTA to INTD on four interrupts from `first`."""
        entry = lambda dev, pin: self.aml(b"\x12", b"\x04\x0c\xff\xff" + bytes([dev, 0]) +
                                          (bytes([pin]) if pin < 2 else bytes([0x0A, pin])) + source +
                                          b"\x0b" + struct.pack("<H", first + pin))
        prt = self.aml(b"\x12", b"\x08" + b"".join(entry(d, p) for d in (1, 2) for p in range(4)))
        return self.aml(b"\x5b\x82", b"PCI0\x08_SEG\x0a" + bytes([seg]) + b"\x08_PRT" + prt)

    def test_interrupt_routes_from_prt(self) -> None:
        import machine_conf as mc
        dsdt = b"DSDT junk" + self.host_bridge(2, 600) + self.host_bridge(3, 700)
        self.assertEqual(mc.interrupt_routes(dsdt, 3), {(d, p): 700 + p for d in (1, 2) for p in range(4)})
        self.assertEqual(mc.interrupt_routes(dsdt, 2)[2, 1], 601)
        with self.assertRaisesRegex(SystemExit, "no _PRT package for PCI segment 5"):
            mc.interrupt_routes(dsdt, 5)
        with self.assertRaisesRegex(SystemExit, "not a plain interrupt number"):
            mc.interrupt_routes(self.host_bridge(3, 700, b"LNKA"), 3)

    def test_spare_interrupt(self) -> None:
        import machine_conf as mc
        routes = {(d, p): 700 + p for d in (1, 2) for p in range(4)}
        self.assertEqual(mc.spare_intid(routes, {(1, 0), (2, 0)}, set()), 701)
        self.assertEqual(mc.spare_intid(routes, {(1, 0), (2, 1)}, {702}), 703)
        with self.assertRaisesRegex(SystemExit, "no spare interrupt line"):
            mc.spare_intid(routes, {(1, 0), (2, 1)}, {702, 703})

    def test_pin_turns_at_each_bridge(self) -> None:
        import machine_conf as mc
        config = mock.mock_open(read_data=bytes(61) + b"\x01" + bytes(2))
        with mock.patch.object(mc, "pci", side_effect=lambda b: b), mock.patch("builtins.open", config), \
                mock.patch.object(mc, "bridges_above", return_value=["0003:00:04.0", "0003:05:01.0"]):
            self.assertEqual(mc.root_pin("0003:06:02.0"), (4, 3))


class TestKernelPatches(unittest.TestCase):
    def test_only_ips_changes(self) -> None:
        for _, fmt, old, new in pa.PA48_PATCHES:
            if fmt == "<Q":
                self.assertEqual((old >> 32) & 7, 0b010)
                self.assertEqual((new >> 32) & 7, 0b101)
                self.assertEqual(old & ~(7 << 32), new & ~(7 << 32))
            else:  # MOVK Xd, #imm16, LSL #32: the immediate holds TCR_EL1[47:32]
                self.assertEqual(old & ~(0xFFFF << 5), new & ~(0xFFFF << 5))
                self.assertEqual(((old >> 5) & 0xFFFF, (new >> 5) & 0xFFFF), (0x22, 0x25))

    def test_patches_every_site(self) -> None:
        out = pa.patch_kernel(bytes(fake_kernelcache()))
        for va, fmt, _, new in pa.KERNEL_PATCHES:
            self.assertEqual(struct.unpack_from(fmt, out, va - pa.VMA2_VIRT_BASE)[0], new)

    def test_rejects_unexpected_or_short_input(self) -> None:
        for va, _, _, _ in pa.KERNEL_PATCHES:
            kc = fake_kernelcache()
            kc[va - pa.VMA2_VIRT_BASE] ^= 1
            with self.assertRaises(ValueError):
                pa.patch_kernel(bytes(kc))
        with self.assertRaises(ValueError):
            pa.patch_kernel(bytes(64))


def adrp(pc: int, target: int, rd: int = 9) -> int:
    imm = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def page_of(insn: int, pc: int) -> int:
    imm = ((insn >> 29) & 3) | (((insn >> 5) & 0x7FFFF) << 2)
    return (pc & ~0xFFF) + ((imm - (1 << 21) if imm & (1 << 20) else imm) << 12)


def fake_cpu_kernel() -> bytearray:
    """Zeroed image with each moved site encoded as adrp x9 / add x9, x9, #lo naming its old address."""
    base = xnu_cpus.BASE
    kc = bytearray(xnu_cpus.POOL + xnu_cpus.POOL_SIZE - base)
    for off, dist, name, at in xnu_cpus.SITES:
        old = xnu_cpus.ARRAYS[name][0] + at
        struct.pack_into("<I", kc, off, adrp(base + off, old))
        if dist:
            struct.pack_into("<I", kc, off + dist, 0x91000129 | ((old & 0xFFF) << 10))
    for va, old, _ in xnu_cpus.CODE_PATCHES + xnu_cpus.WINDOW_PATCHES + xnu_cpus.HINT_PATCHES + xnu_cpus.SLOT_PATCHES:
        struct.pack_into("<I", kc, va - base, old)
    struct.pack_into("<Q", kc, xnu_cpus.TOPOLOGY_CPUS - base,
                     0x10000000000000 | (xnu_cpus.ARRAYS["topology_cpu_array"][0] - base))
    return kc


class TestClock(unittest.TestCase):
    """The shortest real-time computation, in the code of 26B131's sched_realtime_timebase_init."""
    CODE = (0xF0006048, 0x91000108, 0xB9400108, 0x5282EB29, 0x72BA36E9, 0x9BA97D09, 0xD36EFD29, 0xB000628A, 0xB90B7549,
            0x529999A9, 0x72B99989, 0x9BA97D09, 0xD364FD29, 0xB000628A, 0xB90B7149)

    def image(self, *places: int) -> bytes:
        kc = bytearray(0x1000)
        for at in places:
            struct.pack_into("<15I", kc, at, *self.CODE)
        return bytes(kc)

    def test_limit_is_1200_ticks(self) -> None:
        kc = bytearray(self.image(0x400))
        struct.pack_into("<4I", kc, 0x800, *self.CODE[3:7])  # another division by 20000
        out = xnu_clock.patch_clock(bytes(kc), 25_000_000)
        self.assertEqual({i & ~3 for i in range(len(kc)) if kc[i] != out[i]}, {0x418})
        insn = struct.unpack_from("<I", out, 0x418)[0]
        self.assertEqual((insn & 0xFFE0001F, insn >> 5 & 0xFFFF), (0x52800009, 1200))  # mov w9, #1200
        self.assertEqual(25_000_000 * 0xD1B71759 >> 46, 1250)  # what it was

    def test_a_macs_counter_needs_nothing(self) -> None:
        self.assertEqual(xnu_clock.patch_clock(bytes(64), 24_000_000), bytes(64))

    def test_refuses_none_or_two(self) -> None:
        for kc in (self.image(), self.image(0x400, 0x800)):
            with self.assertRaises(ValueError):
                xnu_clock.patch_clock(kc, 25_000_000)


class TestCpus(unittest.TestCase):
    def test_layout_fits_beside_the_halved_pool(self) -> None:
        new = xnu_cpus.layout()
        spans = sorted((at, at + xnu_cpus.ARRAYS[n][1] * xnu_cpus.CAPACITY) for n, at in new.items())
        self.assertGreaterEqual(spans[0][0], xnu_cpus.FREE)
        self.assertLessEqual(spans[-1][1], xnu_cpus.POOL + xnu_cpus.POOL_SIZE)
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))
        self.assertEqual(new["lck_mcs_array"] & 0xFFF, 0)
        self.assertLessEqual(pa.XNU_MAX_CPUS, xnu_psets.CAPACITY)
        self.assertEqual(pa.MASK_BITS, xnu_cpus.CAPACITY)

    def test_moves_every_site(self) -> None:
        base, new = xnu_cpus.BASE, xnu_cpus.layout()
        out = xnu_cpus.patch_cpus(bytes(fake_cpu_kernel()))
        word = lambda off: struct.unpack_from("<I", out, off)[0]
        for off, dist, name, at in xnu_cpus.SITES:
            target = new[name] + at
            self.assertEqual(page_of(word(off), base + off), target & ~0xFFF)
            if dist:
                self.assertEqual((word(off + dist) >> 10) & 0xFFF, target & 0xFFF)
        ptr = struct.unpack_from("<Q", out, xnu_cpus.TOPOLOGY_CPUS - base)[0]
        self.assertEqual(ptr, 0x10000000000000 | (new["topology_cpu_array"] - base))
        for va, _, insn in xnu_cpus.CODE_PATCHES:
            self.assertEqual(word(va - base), insn)

    def test_copy_windows_change_only_above_48(self) -> None:
        kc = bytes(fake_cpu_kernel())
        word = lambda out, va: struct.unpack_from("<I", out, va - xnu_cpus.BASE)[0]
        at48, at64 = xnu_cpus.patch_cpus(kc, 48), xnu_cpus.patch_cpus(kc, 64)
        for va, old, new in xnu_cpus.WINDOW_PATCHES:
            self.assertEqual((word(at48, va), word(at64, va)), (old, new))
        with self.assertRaises(ValueError):
            xnu_cpus.patch_cpus(kc, 65)

    def test_programs_see_small_cpu_numbers_above_63(self) -> None:
        kc = bytes(fake_cpu_kernel())
        word = lambda out, va: struct.unpack_from("<I", out, va - xnu_cpus.BASE)[0]
        at63, at64 = xnu_cpus.patch_cpus(kc, 63), xnu_cpus.patch_cpus(kc, 64)
        for va, old, new in xnu_cpus.HINT_PATCHES:
            self.assertEqual((word(at63, va), word(at64, va)), (old, new))
            # and wD, wN, #(1 << n) - 1: n - 1 is in bits 10 to 15, and nothing else changes
            self.assertEqual([(i & ~0xFC00, (i >> 10 & 63) + 1) for i in (old, new)],
                             [(old & ~0xFC00, 12), (old & ~0xFC00, 5)])

    def test_malloc_gets_16_slots_above_63(self) -> None:
        kc = bytes(fake_cpu_kernel())
        word = lambda out, va: struct.unpack_from("<I", out, va - xnu_cpus.BASE)[0]
        at63, at64 = xnu_cpus.patch_cpus(kc, 63), xnu_cpus.patch_cpus(kc, 64)
        for va, old, new in xnu_cpus.SLOT_PATCHES:
            self.assertEqual((word(at63, va), word(at64, va)), (old, new))
        for _, _, insn in xnu_cpus.SLOT_PATCHES[:2]:  # bfi wD, wD, #12, #4: 16 clusters, from the CPU number itself
            rd = insn & 31
            self.assertEqual(insn, 0x33000000 | (32 - 12) << 16 | (4 - 1) << 10 | rd << 5 | rd)
        self.assertEqual(xnu_cpus.SLOT_PATCHES[2][2] >> 5 & 0xFFFF, xnu_cpus.MALLOC_SLOTS)

    def test_rejects_a_changed_site(self) -> None:
        site = xnu_cpus.SITES[0][0]  # the adrp's page, then the add's immediate, then a whole instruction
        for off, bit in ((site, 0x20), (site + 5, 0x04), (xnu_cpus.CODE_PATCHES[0][0] - xnu_cpus.BASE, 0x20)):
            kc = fake_cpu_kernel()
            kc[off] ^= bit
            with self.assertRaises(ValueError):
                xnu_cpus.patch_cpus(bytes(kc))

    def test_cpu_nodes(self) -> None:
        def node(props: dict[str, bytes], kids: list[bytes] = []) -> bytes:
            out = struct.pack("<2I", len(props), len(kids))
            for k, v in props.items():
                out += k.encode().ljust(32, b"\0") + struct.pack("<I", len(v)) + v + bytes(-len(v) & 3)
            return out + b"".join(kids)
        cpu0 = node({"name": b"cpu0\0", "cpu-id": bytes(4), "AAPL,phandle": struct.pack("<I", 7), "state": b"x\0"})
        dt = DeviceTree(node({"name": b"device-tree\0", "AAPL,phandle": struct.pack("<I", 9)},
                             [node({"name": b"cpus\0"}, [cpu0])]))
        pa.add_cpu_nodes(dt, 3)
        cpus = dt.children["/device-tree/cpus"]
        self.assertEqual(cpus, [f"/device-tree/cpus/cpu{i}" for i in range(3)])
        self.assertEqual([struct.unpack("<I", dt.get(c, "cpu-id"))[0] for c in cpus], [0, 1, 2])
        self.assertEqual([struct.unpack("<I", dt.get(c, "AAPL,phandle"))[0] for c in cpus], [7, 10, 11])
        self.assertEqual(dt.get(cpus[2], "name"), b"cpu2\0")
        self.assertEqual(DeviceTree(dt.serialize()).children["/device-tree/cpus"], cpus)


def fake_pset_kernel() -> bytearray:
    """fake_cpu_kernel plus every site and value xnu_psets.py checks."""
    base = xnu_psets.BASE
    kc = fake_cpu_kernel()
    put = lambda va, insn: struct.pack_into("<I", kc, va - base, insn)
    for sites, old in ((xnu_psets.PSETS_SITES, xnu_psets.PSETS_OLD), (xnu_psets.PSET_ARRAY_SITES, xnu_psets.PSET_ARRAY_OLD)):
        for va in sites:
            put(va, adrp(va, old))
            put(va + 4, 0x91000129 | ((old & 0xFFF) << 10))
    for va, old, *_ in (xnu_psets.PATCHES + xnu_psets.BASE_SITES + xnu_psets.LOAD_SITES +
                        (xnu_psets.CHOOSE_NEXT_PSET, xnu_psets.DEADLINE_RECOMMENDED, xnu_psets.DEADLINE_ARRAY,
                         xnu_psets.SIGNAL_IDLE, xnu_psets.SCHED_INIT, xnu_psets.PICK_PSET)):
        put(va, old)
    for va, old, _ in xnu_ticket.TICKET_PATCHES:
        put(va, old)
    struct.pack_into("<2I", kc, xnu_psets.MSGBUF - base, *xnu_psets.MSGBUF_HEAD)
    kc[xnu_psets.NUM_PSETS - base] = 0xFF
    return kc


@mock.patch.object(xnu_psets, "CODE_CRC", zlib.crc32(bytes(xnu_psets.CODE_SIZE)))
class TestPsets(unittest.TestCase):
    def setUp(self) -> None:
        self.kc = bytes(fake_pset_kernel())

    def test_layout_stays_in_the_freed_memory(self) -> None:
        new = xnu_psets.layout()
        sizes = {n: size * xnu_psets.CAPACITY for n, (_, size, _) in xnu_cpus.ARRAYS.items()}
        sizes |= {"psets": 2 * xnu_psets.PSET_SIZE, "pset_array": 16}
        spans = sorted((at, at + sizes[n]) for n, at in new.items())
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(spans, spans[1:])))
        for a, b in spans:
            self.assertTrue(xnu_cpus.FREE <= a and b <= xnu_cpus.POOL + xnu_cpus.POOL_SIZE or
                            xnu_psets.MSG_FREE <= a and b <= xnu_psets.MSG_END)

    def test_moves_and_detours_every_site(self) -> None:
        base, new = xnu_psets.BASE, xnu_psets.layout()
        out = xnu_psets.patch_psets(self.kc, 128)
        word = lambda va: struct.unpack_from("<I", out, va - base)[0]
        for sites, name in ((xnu_psets.PSETS_SITES, "psets"), (xnu_psets.PSET_ARRAY_SITES, "pset_array")):
            for va in sites:
                self.assertEqual(page_of(word(va), va) + ((word(va + 4) >> 10) & 0xFFF), new[name])
        for va, _, insn in xnu_psets.PATCHES + xnu_cpus.HINT_PATCHES + xnu_cpus.SLOT_PATCHES:
            self.assertEqual(word(va), insn)
        for va, insn in (xnu_psets.WIDER | xnu_psets.WIDER_WINDOWS).items():
            self.assertEqual(word(va), insn)
        detours = [s[0] for s in xnu_psets.BASE_SITES + xnu_psets.LOAD_SITES] + [
            s[0] for s in (xnu_psets.CHOOSE_NEXT_PSET, xnu_psets.DEADLINE_RECOMMENDED, xnu_psets.DEADLINE_ARRAY,
                           xnu_psets.SIGNAL_IDLE, xnu_psets.SCHED_INIT, xnu_psets.PICK_PSET)]
        code = range(xnu_psets.CODE, xnu_psets.CODE + xnu_psets.CODE_SIZE, 4)
        target = lambda va: va + (((word(va) & 0x3FFFFFF) ^ 0x2000000) - 0x2000000) * 4
        self.assertEqual(len({target(va) for va in detours}), len(detours))
        backs = {target(va) for va in code if word(va) >> 26 == 5}  # b, not bl
        for va in detours:
            self.assertIn(target(va), code)
            if va != xnu_psets.SCHED_INIT[0]:
                self.assertIn(va + (8 if va == xnu_psets.SIGNAL_IDLE[0] else 4), backs)
        self.assertEqual(out[xnu_psets.NUM_PSETS - base], 2)
        self.assertEqual(word(xnu_psets.MSGBUF + 4), 0x10000)

    def test_split(self) -> None:
        for cpus, split in ((129, 64), (96, 32), (96, 65), (64, 64), (64, 0), (32, 40)):
            with self.assertRaises(ValueError):
                xnu_psets.patch_psets(self.kc, cpus, split)
        wide, narrow = xnu_psets.patch_psets(self.kc, 128), xnu_psets.patch_psets(self.kc, 64, 32)
        self.assertNotEqual(wide, narrow)
        self.assertEqual(xnu_psets.patch_psets(self.kc, 126), xnu_psets.patch_psets(self.kc, 65))
        self.assertEqual(xnu_psets.patch_psets(self.kc, 127), xnu_psets.patch_psets(self.kc, 126))
        self.assertNotEqual(wide, xnu_psets.patch_psets(self.kc, 126))
        self.assertEqual([pa.pset_split(*a) for a in ((64,), (65,), (126,), (128,), (64, 32))], [None, 64, 64, 64, 32])

    def test_ticket_patch_list(self) -> None:
        self.assertEqual(len(xnu_ticket.TICKET_PATCHES), 54)
        self.assertEqual(len({va for va, _, _ in xnu_ticket.TICKET_PATCHES}), 54)
        self.assertTrue(all(old != new for _, old, new in xnu_ticket.TICKET_PATCHES))

    def test_ticket_patch_requires_pv_disabled(self) -> None:
        kc = bytearray(self.kc)
        struct.pack_into("<I", kc, xnu_ticket.HAS_LOCK_PV_STORE - xnu_psets.BASE, 0x39052100)
        with self.assertRaises(ValueError):
            xnu_ticket.assert_pv_disabled(kc)
        struct.pack_into("<I", kc, xnu_ticket.HAS_LOCK_PV_STORE - xnu_psets.BASE, xnu_ticket.HAS_LOCK_PV_DISABLED)
        xnu_ticket.assert_pv_disabled(kc)

    def test_ticket_patch_at_128(self) -> None:
        out = xnu_psets.patch_psets(self.kc, 128)
        word = lambda va: struct.unpack_from("<I", out, va - xnu_psets.BASE)[0]
        for va, _, new in xnu_ticket.TICKET_PATCHES:
            self.assertEqual(word(va), new, hex(va))

    def test_ticket_patch_unchanged_at_126(self) -> None:
        out = xnu_psets.patch_psets(self.kc, 126)
        word = lambda va: struct.unpack_from("<I", out, va - xnu_psets.BASE)[0]
        for va, old, _ in xnu_ticket.TICKET_PATCHES:
            self.assertEqual(word(va), old, hex(va))

    def test_ticket_patch_option(self) -> None:
        self.assertEqual(xnu_psets.patch_psets(self.kc, 126, tickets=True), xnu_psets.patch_psets(self.kc, 128))
        with self.assertRaisesRegex(ValueError, "second processor set"):
            pa.patch_kernel(self.kc, 64, tickets=True)

    def test_ticket_patch_changes_nothing_else(self) -> None:
        out = bytearray(xnu_psets.patch_psets(self.kc, 128))
        for va, old, _ in xnu_ticket.TICKET_PATCHES:
            struct.pack_into("<I", out, va - xnu_psets.BASE, old)
        self.assertEqual(out, xnu_psets.patch_psets(self.kc, 127))

    def test_rejects_changed_ticket_word_at_128(self) -> None:
        for va, old, _ in xnu_ticket.TICKET_PATCHES:
            kc = bytearray(self.kc)
            kc[va - xnu_psets.BASE] ^= 0x20
            with self.assertRaises(ValueError, msg=hex(va)):
                xnu_psets.patch_psets(bytes(kc), 128)
            self.assertEqual(xnu_psets.patch_psets(bytes(kc), 126)[va - xnu_psets.BASE:va - xnu_psets.BASE + 4],
                             struct.pack("<I", old ^ 0x20))

    def test_rejects_a_changed_site(self) -> None:
        sites = [va for va, *_ in xnu_psets.PATCHES + xnu_psets.BASE_SITES + xnu_psets.LOAD_SITES]
        sites += [xnu_psets.PSETS_SITES[0], xnu_psets.PSET_ARRAY_SITES[0], xnu_psets.SIGNAL_IDLE[0], xnu_psets.PICK_PSET[0],
                  xnu_psets.SCHED_INIT[0], xnu_psets.CHOOSE_NEXT_PSET[0], xnu_psets.DEADLINE_RECOMMENDED[0],
                  xnu_psets.DEADLINE_ARRAY[0], xnu_psets.CODE, xnu_psets.MSGBUF, xnu_psets.MSG_DATA, xnu_psets.PSETS_OLD]
        for va in sites:
            kc = bytearray(self.kc)
            kc[va - xnu_psets.BASE] ^= 0x20
            with self.assertRaises(ValueError, msg=hex(va)):
                xnu_psets.patch_psets(bytes(kc), 128)

    def test_copy_windows_do_not_overlap(self) -> None:
        at = {0xFFFFFECFFF600000 + (index << 21 | cpu << 14) for index in range(3) for cpu in range(xnu_psets.CAPACITY)}
        self.assertEqual(len(at), 3 * xnu_psets.CAPACITY)
        self.assertLessEqual(max(at) + 0x4000, 0xFFFFFECFFFD00000)

    def test_stub_slots_and_watch(self) -> None:
        with tempfile.TemporaryDirectory() as td, mock.patch.object(pa.subprocess, "run", wraps=subprocess.run) as run:
            for args, slots in (((64,), False), ((64, 32), True), ((96,), True), ((128,), True)):
                run.reset_mock()
                pa.build_stub(Path(td), False, *args)
                self.assertEqual("-DXNU_CPU_SLOTS=128u" in run.call_args_list[0].args[0], slots)
            for cpus in (92, 126, 127):
                run.reset_mock()
                pa.build_stub(Path(td), True, cpus)
                self.assertIn("-DMALUM_EL2_WATCH", run.call_args_list[0].args[0])
                self.assertIn("-DMALUM_EL2_WATCHDOG", run.call_args_list[0].args[0])
            with self.assertRaises(ValueError):
                pa.build_stub(Path(td), True, 128)


class TestLayout(unittest.TestCase):
    def test_block_mapping_congruence(self) -> None:
        self.assertEqual((pa.PHYS_BASE - pa.VIRT_BASE) % 0x2000000, 0)

    def test_payload_round_trip(self) -> None:
        segments = [(pa.HANDOFF_PA, pa.build_handoff()), (pa.EL2_PA, b"stub" * 100)]
        blob = pa.pack_payload(segments)
        fields = pa.HEADER.unpack_from(blob)
        self.assertEqual(fields[:3], (pa.PAYLOAD_MAGIC, pa.FORMAT_VERSION, 2))
        for i, (addr, data) in enumerate(segments):
            off, seg_pa, size = pa.SEGMENT.unpack_from(blob, pa.HEADER.size + i * pa.SEGMENT.size)
            self.assertEqual((seg_pa, blob[off:off + size]), (addr, data))

    def test_rejects_bad_segments(self) -> None:
        for segments in ([], [(pa.EL2_PA, b"x")] * 2, [(pa.REGION_PA - 1, b"x")], [(pa.RD_PA, b"x")],
                         [(pa.EL2_PA + i * 16, b"x") for i in range(pa.MAX_SEGMENTS + 1)]):
            with self.assertRaises(ValueError):
                pa.pack_payload(segments)

    def test_ramdisk(self) -> None:
        rd = bytes(0x400001)
        fields = pa.HEADER.unpack_from(pa.pack_payload([(pa.RD_PA, rd)], len(rd)))
        args = pa.build_boot_args(1, "x=1", len(rd), pa.RD_VOLUME_UUID)
        top_kd = struct.unpack_from("<Q", args, 32)[0]
        self.assertEqual(top_kd, pa.RD_PA + 0x800000)
        self.assertGreater(pa.REGION_PA + fields[5], top_kd)
        self.assertIn(b" cpus=1 -s x=1\0", args)
        self.assertIn(b" serial=3 ", args)
        self.assertIn(b" serial=2 ", pa.build_boot_args(1, "", screen=True))
        self.assertNotIn(b" -s", pa.build_boot_args(1, ""))
        self.assertIn(b" malum_nvme_pollers=63 ", pa.build_boot_args(1, ""))
        once = pa.build_boot_args(1, "malum_nvme_pollers=1")
        self.assertEqual(once.count(b"malum_nvme_pollers="), 1)
        self.assertIn(b"malum_nvme_pollers=1", once)
        self.assertIn(b"<string>X</string></dict></dict>\0", pa.root_match("X"))

    def test_opengl_needs_the_plugin(self) -> None:
        old, new = b"..RavynV3DMTLDevice..", b"..RavynV3DMTLDevice..newGLDrawable.."
        self.assertEqual(pa.opengl_args([b"other", new], ""), " malum_opengl=1")
        for binaries, extra in (([], ""), ([b"newGLDrawable"], ""), ([old], ""), ([new, old], ""),
                                ([new], "malum_opengl=0 altra_desktop=1")):
            self.assertEqual(pa.opengl_args(binaries, extra), "")

    def test_cpu_ids(self) -> None:
        self.assertEqual(pa.cpu_ids(1), [pa.BOOT_FRAME])
        ids = pa.cpu_ids(pa.XNU_MAX_CPUS)
        self.assertEqual(len(set(ids)), pa.XNU_MAX_CPUS)
        self.assertEqual(len(ids), 128)
        self.assertLess(max(ids), pa.BOARD_CPUS)
        self.assertEqual(len(set(pa.cpu_ids(126))), 126)
        for bad in (0, 129):
            with self.assertRaises(ValueError):
                pa.cpu_ids(bad)
        self.assertTrue(b" cpus=4\0" in pa.build_boot_args(1, "", cpus=4))

    # Made up: which cores a 96-core Altra Max lacks is not known.
    GAPS = {"CPUS": "96", "CPU_FRAMES": "2-15,20-101", "GICR_SIZE": hex(128 * 0x20000), "BOOT_FRAME": "36"}

    def test_cpu_frames(self) -> None:
        frames = pa.cpu_frames(self.GAPS)
        self.assertEqual(frames, [*range(2, 16), *range(20, 102)])
        self.assertEqual(pa.cpu_frames(pa.MACHINE), list(range(128)))
        old = {k: v for k, v in pa.MACHINE.items() if k != "CPU_FRAMES"}  # written before CPU_FRAMES existed
        self.assertEqual(pa.cpu_frames(old), list(range(128)))
        # An 80-core Altra: firmware gives the same 128-frame range (edk2-platforms' AcpiMadt.c).
        self.assertEqual(len(pa.cpu_frames(self.GAPS | {"CPUS": "80", "CPU_FRAMES": "0-79"})), 80)
        self.assertEqual(pa.cpu_frames(self.GAPS | {"CPUS": "3", "CPU_FRAMES": "1,36-37"}), [1, 36, 37])
        for bad, why in (({"CPUS": "95"}, "do not agree"), ({"BOOT_FRAME": "16"}, "do not agree"),
                         ({"CPUS": "97", "CPU_FRAMES": "2-15,20-101,20"}, "do not agree"),
                         ({"CPUS": "2", "CPU_FRAMES": "36,128", "GICR_SIZE": "0x2000000"}, "past the first 128"),
                         ({"CPUS": "2", "CPU_FRAMES": "36,80", "GICR_SIZE": hex(80 * 0x20000)}, "outside the GICR")):
            with self.subTest(bad), self.assertRaisesRegex(SystemExit, why):
                pa.cpu_frames(self.GAPS | bad)
        with self.assertRaisesRegex(SystemExit, "run astra-machine again"):
            pa.cpu_frames({k: v for k, v in self.GAPS.items() if k != "CPU_FRAMES"})

    def test_cpu_ids_skip_missing_cores(self) -> None:
        with mock.patch.object(pa, "CPU_FRAMES", pa.cpu_frames(self.GAPS)), mock.patch.object(pa, "BOARD_CPUS", 96):
            self.assertEqual(pa.cpu_ids(96), [*range(36, 102), *range(2, 16), *range(20, 36)])
            self.assertEqual(pa.cpu_ids(64), list(range(36, 100)))
            with self.assertRaises(ValueError):
                pa.cpu_ids(97)
            with tempfile.TemporaryDirectory() as td, mock.patch.object(pa.subprocess, "run", wraps=subprocess.run) as run:
                pa.build_stub(Path(td), True, 95)
                self.assertIn("-DWATCHDOG_CPU=35u", run.call_args_list[0].args[0])
                with self.assertRaises(ValueError):
                    pa.build_stub(Path(td), True, 96)

    def test_trustcache_wrapping(self) -> None:
        tc = struct.pack("<I16sI", 2, bytes(16), 0)
        self.assertEqual(pa.external_trustcache([tc]), struct.pack("<II", 1, 8) + tc)
        with self.assertRaises(ValueError):
            pa.external_trustcache([b"\x09" * 32])

    def test_trustcache_merge(self) -> None:
        v1 = struct.pack("<I16sI", 1, b"u" * 16, 1) + b"b" * 20 + bytes([2, 1])
        v2 = struct.pack("<I16sI", 2, bytes(16), 1) + b"c" * 20 + bytes([2, 0, 7, 0])
        merged = pa.external_trustcache([v1, v2], [b"a" * 20])
        self.assertEqual(merged[:32], struct.pack("<III16sI", 1, 8, 2, b"u" * 16, 3))
        self.assertEqual(merged[32:], b"a" * 20 + bytes([2, 0, 0, 0]) + b"b" * 20 + bytes([2, 1, 0, 0]) +
                         b"c" * 20 + bytes([2, 0, 0, 0]))
        with self.assertRaises(ValueError):
            pa.external_trustcache([v1[:-1], v2])

    def test_cdhash(self) -> None:
        directory = struct.pack(">2I", 0xFADE0C02, 12) + b"abcd"
        signature = struct.pack(">5I", 0xFADE0CC0, 32, 1, 0, 20) + directory
        macho = struct.pack("<8I", 0xFEEDFACF, 0, 0, 2, 1, 16, 0, 0) + struct.pack("<4I", 0x1D, 16, 48, 32) + signature
        self.assertEqual(pa.cdhash(macho), hashlib.sha256(directory).digest()[:20])
        with self.assertRaises(ValueError):
            pa.cdhash(bytes(64))

    def test_slices(self) -> None:
        self.assertEqual(pa.slices(b"\xcf\xfa\xed\xfe thin"), [b"\xcf\xfa\xed\xfe thin"])
        fat = struct.pack(">2I", 0xCAFEBABE, 2) + struct.pack(">10I", 0, 0, 48, 3, 0, 0, 0, 51, 2, 0) + b"onetw"
        self.assertEqual(pa.slices(fat), [b"one", b"tw"])

    def test_boot_args_limit(self) -> None:
        self.assertEqual(len(pa.build_boot_args(1, "")), 0x1000)
        with self.assertRaises(ValueError):
            pa.build_boot_args(1, "x" * 1024)


class TestStub(unittest.TestCase):
    def test_header_matches_c_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src, obj = Path(td) / "t.c", Path(td) / "t.o"
            checks = [("struct malum_payload", "segments", pa.HEADER.size),
                      ("struct malum_payload", "board_cntfrq_hz", pa.HEADER.size - 48),
                      ("struct malum_payload", "video_pa", pa.HEADER.size - 40),
                      ("struct malum_payload", "gpu_dma_pa", pa.HEADER.size - 32),
                      ("struct malum_payload", "gpu_dma_size", pa.HEADER.size - 24),
                      ("struct malum_payload", "gpu_vram_pa", pa.HEADER.size - 16),
                      ("struct malum_payload", "gpu_vram_size", pa.HEADER.size - 8),
                      ("struct malum_handoff", "gicr_size", len(pa.build_handoff()) - 8)]
            src.write_text('#include "malum_handoff.h"\n' + "".join(
                f"_Static_assert(__builtin_offsetof({t}, {m}) == {o}, \"{m}\");\n" for t, m, o in checks)
                + f"_Static_assert(sizeof(struct malum_payload) == {pa.HEADER_SIZE}, \"size\");\n"
                + f"_Static_assert(MALUM_PAYLOAD_MAGIC == {pa.PAYLOAD_MAGIC}ULL, \"magic\");\n"
                + f"_Static_assert(MALUM_FORMAT_VERSION == {pa.FORMAT_VERSION}, \"version\");\n"
                + f"_Static_assert(MALUM_HANDOFF_MAGIC == {pa.HANDOFF_MAGIC}ULL, \"magic\");\n")
            subprocess.run(["aarch64-linux-gnu-gcc", "-ffreestanding", "-I", str(XLATE), "-c", str(src),
                            "-o", str(obj)], check=True)

    def test_ram_size(self) -> None:
        mem = pa.ram_size(250)
        fields = pa.HEADER.unpack_from(pa.pack_payload([(pa.RD_PA, b"x")], 1, mem))
        self.assertEqual(fields[4], pa.PHYS_BASE - pa.REGION_PA + mem)
        args = pa.build_boot_args(1, "", mem_size=mem)
        self.assertEqual((struct.unpack_from("<Q", args, 24)[0], struct.unpack_from("<Q", args, 0x478)[0]), (250 << 30,) * 2)
        self.assertEqual(pa.PHYS_BASE + pa.ram_size(pa.MAX_RAM_GIB), pa.REGION_PA + (pa.MAX_RAM_GIB << 30))
        for gib in (7, pa.MAX_RAM_GIB + 1):
            with self.assertRaises(ValueError):
                pa.ram_size(gib)

    def test_usb_bridge(self) -> None:
        class Tree(dict):
            def get(self, node, prop):
                return self[node, prop]

            def set(self, node, prop, value):
                self[node, prop] = value

            def set_u32(self, node, prop, value):
                self[node, prop] = struct.pack("<I", value)

        arm_io = "/device-tree/arm-io"
        dt = Tree({(arm_io, "ranges"): b"", (arm_io + "/gic", "reg"): bytes(32), (arm_io + "/gic", "AAPL,phandle"): b"gic!"})
        with self.assertRaises(ValueError):
            pa.add_usb_bridge(dt, 0x1000)
        pa.add_usb_bridge(dt, 4 * pa.MSI_SIZE)
        ranges = struct.unpack("<6Q", dt.get(arm_io, "ranges"))
        self.assertEqual(ranges[1], 4 * pa.MSI_SIZE)
        self.assertEqual(ranges[4], pa.bridge_window()[0])
        self.assertEqual(len(dt.get(arm_io + "/gic", "reg")), 48)  # the third entry is the MSI frame
        _, pci, cpu, size = struct.unpack("<I3Q", dt.get(arm_io + "/pcie", "ranges"))
        self.assertEqual((pci, cpu, size), (ranges[4], ranges[3], ranges[5]))
        self.assertEqual(dt.get(arm_io + "/pcie", "device-interrupt-parent"), b"gic!")

    def test_window_with_the_i210(self) -> None:
        with mock.patch.dict(pa.MACHINE, {k: v for k, v in pa.MACHINE.items() if k != "ETH"}, clear=True):
            self.assertEqual(pa.bridge_window(), (pa.USB_BAR_PA, 0x100000))
        below, above = pa.USB_BAR_PA - 0x100000, pa.USB_BAR_PA + 0x100000
        eth = {"ETH": "0003:05:00.0", "ETH_BAR_PA": hex(below), "ETH_INTID": "150"}
        for bar, base in ((below, below), (above, pa.USB_BAR_PA)):
            with mock.patch.dict(pa.MACHINE, eth | {"ETH_BAR_PA": hex(bar)}):
                self.assertEqual(pa.bridge_window(), (base, 0x200000))
        for bar in (below - 0x100000, below + 0x80000, pa.USB_BAR_PA):
            with mock.patch.dict(pa.MACHINE, eth | {"ETH_BAR_PA": hex(bar)}):
                self.assertRaises(SystemExit, pa.bridge_window)
        with mock.patch.dict(pa.MACHINE, eth | {"ETH_INTID": pa.MACHINE["USB_INTID"]}), \
                self.assertRaisesRegex(SystemExit, "share an interrupt"):
            pa.bridge_window()
        bare = {k: v for k, v in (pa.MACHINE | eth).items() if k != "ETH_INTID"}
        with mock.patch.dict(pa.MACHINE, bare, clear=True), self.assertRaisesRegex(SystemExit, "ETH_INTID"):
            pa.bridge_window()

    def test_watch_build(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            normal, watch = pa.build_stub(Path(td)), pa.build_stub(Path(td), watch=True)
            pa.build_stub(Path(td), watch=True, cpus=4)
        self.assertNotIn(b"watch: sample", normal)
        self.assertIn(b"watch: sample", watch)
        self.assertLess(len(watch), pa.PHYS_BASE - pa.EL2_PA)

    def test_stub_is_position_independent(self) -> None:
        """The stub is linked at the Pi's address but runs wherever the loader reserved memory."""
        ld = (XLATE / "malum_el2.ld").read_text()
        self.assertEqual(ld.count("0x40080000;"), 1)
        with tempfile.TemporaryDirectory() as td:
            blobs = [pa.build_stub(Path(td))]
            moved = Path(td) / "moved.ld"
            moved.write_text(ld.replace("0x40080000;", "0x52340000;"))
            elf, binf = Path(td) / "moved.elf", Path(td) / "moved.bin"
            subprocess.run(["aarch64-linux-gnu-gcc", "-ffreestanding", "-nostdlib", "-static", "-no-pie", "-Os",
                            "-mcpu=cortex-a76", "-DTARGET_ALTRA", "-Wl,--build-id=none", f"-Wl,-T,{moved}",
                            str(XLATE / "malum_el2.S"), str(XLATE / "malum_el2.c"), "-o", str(elf)], check=True)
            subprocess.run(["aarch64-linux-gnu-objcopy", "-O", "binary", str(elf), str(binf)], check=True)
            blobs.append(binf.read_bytes())
        self.assertEqual(blobs[0], blobs[1])


if __name__ == "__main__":
    unittest.main()
