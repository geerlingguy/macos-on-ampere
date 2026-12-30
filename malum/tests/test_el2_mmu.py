# SPDX-License-Identifier: MIT
"""The Altra's EL2 stub with its own page tables: every CPU starts, and SGIs between CPUs pass through it."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import source_tree

TESTS = Path(__file__).resolve().parent
SRC = TESTS.parent / "malum-xlate"
CC = "aarch64-linux-gnu-gcc"
QEMU = "qemu-system-aarch64"
CFLAGS = ["-ffreestanding", "-nostdlib", "-static", "-no-pie", "-Wall", "-Wextra", "-Werror", "-mcpu=cortex-a76",
          "-Wl,--build-id=none"]


@unittest.skipUnless(shutil.which(CC) and shutil.which(QEMU), f"needs {CC} and {QEMU}")
class TestEl2Mmu(unittest.TestCase):
    def test_sgis_between_cpus(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            stub, kernel = Path(td) / "stub.elf", Path(td) / "kernel.elf"
            # the flags of pack_altra.py's build_stub()
            subprocess.run([CC, *CFLAGS, "-Os", "-DTARGET_ALTRA", f"-Wl,-T,{SRC / 'malum_el2.ld'}",
                            str(SRC / "malum_el2.S"), str(SRC / "malum_el2.c"), "-o", str(stub)], check=True)
            # not where it is linked, as on the Altra
            subprocess.run(["aarch64-linux-gnu-objcopy", "-O", "binary", str(stub), str(stub) + ".bin"], check=True)
            subprocess.run([CC, *CFLAGS, "-O2", "-mgeneral-regs-only", "-mstrict-align", "-fno-pic",
                            "-fno-stack-protector", "-Wl,--no-warn-rwx-segments", "-Wl,-Ttext=0x50000000",
                            f"-I{SRC}", str(TESTS / "el2_mmu_qemu.c"), "-o", str(kernel)], check=True)
            res = subprocess.run(
                [QEMU, "-M", "virt,virtualization=on,gic-version=3", "-cpu", "neoverse-n1", "-smp", "4", "-m", "1024",
                 "-display", "none", "-serial", "stdio", "-monitor", "none", "-no-reboot", "-kernel", str(kernel),
                 "-device", f"loader,file={stub}.bin,addr=0x42080000,force-raw=on"],
                stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        self.assertIn("caches on", res.stdout, res.stdout + res.stderr)
        self.assertIn("el2_mmu: PASS", res.stdout, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
