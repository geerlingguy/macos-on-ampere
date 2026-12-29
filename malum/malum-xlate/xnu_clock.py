# SPDX-License-Identifier: MIT
"""Let threads be real-time with times meant for a Mac's 24 MHz counter (docs/KERNEL.md, "Real-time threads").

The kernel refuses a real-time policy with less than 50 us of computation. coreaudiod asks for 1200 ticks, which is 50 us
on a Mac, but less with a faster counter. This lowers the limit so that 1200 ticks are enough.
"""
import struct
import sys

BASE = 0xFFFFFE0007004000  # VA of the image's first byte
MAC_HZ = 24_000_000
LIMIT_US = 50
MOV_W0_50 = 0x52800640
MOV_W1_US = 0x52807D01  # mov w1, #1000: the interval is in microseconds
MS = (0x52884801, 0x72A001E1)  # mov w1, #0x4240; movk w1, #0xf, lsl #16: and here in milliseconds
CALL_ARGS, NEXT_CALL = 8, 32  # instructions before a call that may set its arguments; before the next one


def is_bl(insn: int) -> bool:
    return insn >> 26 == 0x25


def find_limit(kc: bytes) -> int:
    """Offset of the 50 in sched_realtime_timebase_init's first call: clock_interval_to_absolutetime_interval(50, 1000, &t),
    followed by the same function with (50, 1000000, &t). Raises unless there is exactly one such place."""
    found, at = [], -1
    needle = struct.pack("<I", MOV_W1_US)
    while (at := kc.find(needle, at + 1)) >= 0:
        first = at // 4 - CALL_ARGS
        if at % 4 or first < 0 or (first + 2 * CALL_ARGS + NEXT_CALL) * 4 > len(kc):
            continue
        code = struct.unpack_from(f"<{2 * CALL_ARGS + NEXT_CALL}I", kc, first * 4)
        call = next((i for i in range(CALL_ARGS, 2 * CALL_ARGS) if is_bl(code[i])), None)
        if call is None:
            continue
        start = next((i + 1 for i in range(CALL_ARGS, -1, -1) if is_bl(code[i])), 0)
        fifty = [i for i in range(start, call) if code[i] == MOV_W0_50]
        after = next((i for i in range(call + 1, len(code)) if is_bl(code[i])), None)
        if len(fifty) != 1 or after is None:
            continue
        args = code[call + 1:after]
        # Both calls must reach the same function
        same = (code[call] - code[after] - (after - call)) & 0x3FFFFFF == 0
        if same and MOV_W0_50 in args and all(m in args for m in MS):
            found.append((first + fifty[0]) * 4)
    if len(found) != 1:
        raise ValueError(f"{len(found)} places set the shortest real-time computation, not 1")
    return found[0]


def patch_clock(kc: bytes, hz: int) -> bytes:
    """Return kc with the limit at 1200 ticks of a counter with hz, or unchanged for one no faster than a Mac's."""
    us = LIMIT_US * MAC_HZ // hz
    if us >= LIMIT_US:
        return kc
    if us < 1:
        raise ValueError(f"a counter at {hz} Hz is too fast for a limit in microseconds")
    out = bytearray(kc)
    struct.pack_into("<I", out, find_limit(kc), 0x52800000 | us << 5)  # mov w0, #us
    return bytes(out)


if __name__ == "__main__":  # KERNELCACHE: where the limit is, with the code around it. Changes nothing
    with open(sys.argv[1], "rb") as f:
        image = f.read()
    where = find_limit(image)
    for o in range(where - 32, where + 128, 4):
        print(f"{BASE + o:#x}: {struct.unpack_from('<I', image, o)[0]:08x}{'  <- the limit' if o == where else ''}")
