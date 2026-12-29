# SPDX-License-Identifier: MIT
"""Let threads be real-time with times meant for a Mac's 24 MHz counter (docs/KERNEL.md, "Real-time threads").

The kernel refuses a real-time policy with less than 50 us of computation. coreaudiod asks for 1200 ticks, which is 50 us
on a Mac, but less with a faster counter. This makes the limit 1200 ticks.
"""
import struct
import sys

BASE = 0xFFFFFE0007004000  # VA of the image's first byte
MAC_HZ = 24_000_000
MOV_W9_1200 = 0x52809609
# sched_realtime_timebase_init, 0xfffffe0009f65988 in 26B131, with the counter's rate in w8: (instruction, mask)
CODE = (
    (0x5282EB29, ~0), (0x72BA36E9, ~0), (0x9BA97D09, ~0),  # x9 = w8 * 0xd1b71759
    (0xD36EFD29, ~0),  # lsr x9, x9, #46: w8 / 20000, 50 us
    (0x9000000A, 0x9F00001F), (0xB9000149, 0xFFC003FF),  # adrp x10; str w9, [x10, #min_rt_quantum]
    (0x529999A9, ~0), (0x72B99989, ~0), (0x9BA97D09, ~0),  # x9 = w8 * 0xcccccccd
    (0xD364FD29, ~0),  # lsr x9, x9, #36: w8 / 20, 50 ms, for max_rt_quantum
)
LIMIT = 3  # the instruction that makes the 50 us


def find_limit(kc: bytes) -> int:
    """Offset of the instruction that makes min_rt_quantum. Raises unless there is exactly one."""
    found, at, start = [], -1, struct.pack("<4I", *(insn for insn, _ in CODE[:4]))
    while (at := kc.find(start, at + 1)) >= 0:
        if at % 4 or at + 4 * len(CODE) > len(kc):
            continue
        code = struct.unpack_from(f"<{len(CODE)}I", kc, at)
        if all(got & mask == insn & mask for got, (insn, mask) in zip(code, CODE)):
            found.append(at + 4 * LIMIT)
    if len(found) != 1:
        raise ValueError(f"{len(found)} places set the shortest real-time computation, not 1")
    return found[0]


def patch_clock(kc: bytes, hz: int) -> bytes:
    """Return kc with a limit of 1200 ticks, or unchanged for a counter no faster than a Mac's."""
    if hz <= MAC_HZ:
        return kc
    out = bytearray(kc)
    struct.pack_into("<I", out, find_limit(kc), MOV_W9_1200)
    return bytes(out)


if __name__ == "__main__":  # KERNELCACHE: where the limit is, with the code around it. Changes nothing
    with open(sys.argv[1], "rb") as f:
        image = f.read()
    where = find_limit(image)
    for o in range(where - 24, where + 40, 4):
        print(f"{BASE + o:#x}: {struct.unpack_from('<I', image, o)[0]:08x}{'  <- the limit' if o == where else ''}")
