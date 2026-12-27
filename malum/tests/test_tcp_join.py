# SPDX-License-Identifier: MIT
"""malum-kext/tcp_join.hpp, which joins received TCP frames, against random traffic."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
CXX = shutil.which("g++") or shutil.which("clang++")


@unittest.skipUnless(CXX, "needs a C++ compiler")
class TestTcpJoin(unittest.TestCase):
    def test_random_traffic(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            exe = f"{td}/tcp_join_test"
            subprocess.run([CXX, "-std=c++20", "-O2", "-g", "-Wall", "-Wextra", "-Werror", "-fsanitize=address,undefined",
                            f"-I{TESTS.parent / 'malum-kext'}", str(TESTS / "tcp_join_test.cpp"), "-o", exe], check=True)
            r = subprocess.run([exe], capture_output=True, text=True, timeout=120)
            self.assertEqual((r.returncode, r.stdout), (0, "PASS\n"), r.stderr)


if __name__ == "__main__":
    unittest.main()
