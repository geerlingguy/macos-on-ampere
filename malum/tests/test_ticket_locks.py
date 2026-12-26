# SPDX-License-Identifier: MIT
"""xnu_ticket.py on the kernel's own lock functions, which ticket_locks.c runs in user space.

Needs arm64 Linux and the kernelcache that pack_altra.py takes (vma2_arm64_e.img): MALUM_KERNELCACHE=PATH.
"""
import os
import platform
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "malum-xlate"))

import xnu_psets  # noqa: E402
import xnu_ticket  # noqa: E402

KERNEL = Path(os.environ.get("MALUM_KERNELCACHE", TESTS.parent / "build" / "work" / "vma2_arm64_e.img"))


@unittest.skipUnless(platform.machine() == "aarch64" and KERNEL.is_file(), "needs arm64 and a kernelcache")
class TestTicketLocks(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dir = Path(tmp.name)
        (cls.dir / "image").write_bytes(xnu_psets.patch_psets(KERNEL.read_bytes(), 128))
        subprocess.run(["gcc", "-O2", "-Wall", "-Wextra", "-Werror", "-ffixed-x18", "-pthread", "-o", cls.dir / "run",
                        TESTS / "ticket_locks.c"], check=True)

    def passes(self, *args: object, undo: tuple = (), limit: int = 120) -> bool:
        """Run with the ticket patch, less the changes in undo."""
        cmd = [self.dir / "run", self.dir / "image", *map(str, args)]
        poke = " ".join(f"{va - xnu_psets.BASE:x}:{old:x}" for va, old, _ in undo)
        try:
            return subprocess.run(cmd, env=os.environ | {"POKE": poke}, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=limit).returncode == 0
        except subprocess.TimeoutExpired:
            return False

    def test_every_ticket_out(self) -> None:
        """Steps of 2 are right up to 127 tickets, steps of 1 up to 255."""
        self.assertTrue(self.passes("tickets", 127, undo=xnu_ticket.TICKET_PATCHES))
        self.assertFalse(self.passes("tickets", 128, undo=xnu_ticket.TICKET_PATCHES))
        for tickets in (1, 127, 128, 255):
            self.assertTrue(self.passes("tickets", tickets), tickets)
        self.assertTrue(self.passes("pairs"))

    def test_threads(self) -> None:
        for threads in (128, 200):
            self.assertTrue(self.passes("dying", threads), threads)
            self.assertTrue(self.passes("threads", threads, 10), threads)
        self.assertFalse(self.passes("threads", 200, 10, undo=xnu_ticket.TICKET_PATCHES, limit=30))

    def test_notices_a_missing_change(self) -> None:
        """Undo each change alone: something must fail."""
        for change in xnu_ticket.TICKET_PATCHES:
            runs = (("pairs",), ("tickets", 128), ("dying", 16), ("threads", 16, 2))
            self.assertFalse(all(self.passes(*args, undo=(change,), limit=8) for args in runs),
                             hex(change[0]))


if __name__ == "__main__":
    unittest.main()
