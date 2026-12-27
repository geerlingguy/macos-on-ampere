# SPDX-License-Identifier: MIT
"""The SFP28 network driver (malum-kext/eth_bnxt_altra.cpp and bnxt.hpp), whole, against bnxt_model.cpp's BCM57414.

The model is written from the same source as the driver, FreeBSD's, so it can't show where both misread it."""
import platform
import shutil
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TESTS = Path(__file__).resolve().parent
KEXT = TESTS.parent / "malum-kext"
NATIVE = platform.system() == "Linux" and platform.machine() == "aarch64" and shutil.which("g++")
QEMU = shutil.which("qemu-aarch64") or shutil.which("qemu-aarch64-static")
CROSS = shutil.which("aarch64-linux-gnu-g++") and QEMU
COMMANDS = {"version": 0x00, "reset": 0x11, "register": 0x1D, "capabilities": 0x15, "queues": 0x30, "statistics": 0xB0,
            "ring": 0x50, "group": 0x60, "vnic": 0x40, "vnic settings": 0x42, "filter": 0x90, "receive mask": 0x93}


@unittest.skipUnless(NATIVE or CROSS, "needs an arm64 Linux host's g++, or aarch64-linux-gnu-g++ and qemu-aarch64")
class TestBnxt(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(td.cleanup)
        cls.exe = f"{td.name}/model"
        gxx = "g++" if NATIVE else "aarch64-linux-gnu-g++"
        flags = ["-std=c++20", "-O2", "-Wall", "-Wextra", "-Werror", "-DTARGET_ALTRA", f"-I{td.name}", f"-I{KEXT}", "-c"]
        subprocess.run([sys.executable, str(KEXT / "gen_vma2_kpi.py"), "--out-dir", td.name, "--synthetic"], check=True,
                       stdout=subprocess.DEVNULL)  # vma2_kpi_slots.hpp, which vma2_kpi.hpp includes
        builds = [[gxx, *flags, "-include", str(TESTS / "bnxt_model_io.hpp"), str(KEXT / "eth_bnxt_altra.cpp"), "-o", f"{td.name}/driver.o"],
                  [gxx, *flags, str(TESTS / "bnxt_model.cpp"), "-o", f"{td.name}/model.o"]]
        with ThreadPoolExecutor() as pool:
            list(pool.map(lambda c: subprocess.run(c, check=True), builds))
        subprocess.run([gxx, "-static", "-pthread", f"{td.name}/driver.o", f"{td.name}/model.o", "-o", cls.exe], check=True)

    def run_model(self, *args: str) -> None:
        r = subprocess.run([*([] if NATIVE else [QEMU]), self.exe, *args], capture_output=True, text=True, timeout=120)
        self.assertEqual((r.returncode, r.stdout), (0, "PASS\n"), r.stderr)

    def test_traffic(self) -> None:
        """Both ports at once, frames up to MTU 9000 and large sends, checked byte for byte; then the cable is pulled"""
        self.run_model("traffic")

    def test_traffic_not_joined(self) -> None:
        self.run_model("single")  # altra_sfp_join=0 altra_sfp_send=0

    def test_traffic_short_commands(self) -> None:
        self.run_model("short")

    def test_lost_frames(self) -> None:
        """Bad frames, no mbufs, both rings full"""
        self.run_model("trouble")

    def test_firmware_dies(self) -> None:
        self.run_model("dies")

    def test_refused_command(self) -> None:
        for name, number in COMMANDS.items():
            with self.subTest(name):
                self.run_model("refuse", hex(number))
        self.run_model("refuse", "0x17")  # reserving rings, which the driver can do without

    def test_unanswered_command(self) -> None:
        self.run_model("silent", "0x11")

    def test_left_alone(self) -> None:
        self.run_model("missing")  # no ports in machines/NAME.conf
        self.run_model("smmu")     # an SMMU that is on


if __name__ == "__main__":
    unittest.main()
