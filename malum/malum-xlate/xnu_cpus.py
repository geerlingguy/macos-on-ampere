# SPDX-License-Identifier: MIT
"""Let the 26B131 vma2 kernel run more than 32 CPUs by moving its per-CPU arrays (docs/KERNEL.md, M11).

The kernel is built with MAX_CPUS = 32. Six global arrays are sized by it; this moves them into the top half of
internal_call_storage, a 96 KiB pool of thread calls of which the kernel then sets up only the bottom half, and
repoints every instruction and pointer that names them. Each site is checked against the original before it changes.
"""
import struct

BASE = 0xFFFFFE0007004000  # VA of the image's first byte
CAPACITY = 64  # one processor set / freed-pool capacity; xnu_psets.py handles 128 via the pool + message buffer

# Old VA, entry size, alignment. Found in the KDK's DWARF; every old entry is zero in the image.
ARRAYS = {
    "lck_mcs_array": (0xFFFFFE000ABB0000, 256, 0x1000),  # 4 MCS nodes of 64 bytes per CPU; 3 users index the page
    "topology_cpu_array": (0xFFFFFE00079301C8, 136, 0x100),
    "zone_bool_gen": (0xFFFFFE000AC58350, 48, 0x100),
    "CpuDataEntries": (0xFFFFFE000ABE5A58, 16, 0x100),
    "processor_array": (0xFFFFFE0007931628, 8, 0x100),
    "kind_track_by_cpu": (0xFFFFFE000789C054, 4, 0x100),
}
POOL = 0xFFFFFE000AC3E020  # internal_call_storage: 768 thread calls of 128 bytes
POOL_SIZE = 0x18000
FREE = POOL + POOL_SIZE // 2
TOPOLOGY_CPUS = 0xFFFFFE0007931340  # topology_info.cpus, a chained-fixup pointer to topology_cpu_array

MCS, TOPO, ZBG, CDE, PROC, KIND = ARRAYS
# (ADRP offset in the image, distance to the instruction that adds the low 12 bits or 0 if none does, array,
# offset into it). Found by following every ADRP to an array's page through the KDK disassembly.
SITES = (
    (0x2ed782c, 4, CDE, 0x8), (0x2ed782c, 16, CDE, 0x8), (0x2f26198, 4, PROC, 0x0), (0x2f26310, 4, CDE, 0x0),
    (0x2f26430, 4, CDE, 0x0), (0x2f26770, 4, PROC, 0x0), (0x2f26894, 4, PROC, 0x0), (0x2f27e20, 4, PROC, 0x0),
    (0x2f37bbc, 4, CDE, 0x0), (0x2f3baf8, 4, MCS, 0x0), (0x2f3bcb0, 4, MCS, 0x0), (0x2f3bd88, 4, MCS, 0x0),
    (0x2f3cd9c, 0, MCS, 0x0), (0x2f3cd9c, 4, MCS, 0x0), (0x2f40c78, 4, MCS, 0x0), (0x2f40cf4, 4, MCS, 0x0),
    (0x2f40e70, 4, MCS, 0x0), (0x2f40f84, 4, MCS, 0x0), (0x2f410a4, 0, MCS, 0x0), (0x2f410a4, 4, MCS, 0x0),
    (0x2f42db8, 4, CDE, 0x0), (0x2f430bc, 4, MCS, 0x0), (0x2f43388, 4, MCS, 0x0), (0x2f4e378, 4, PROC, 0x0),
    (0x2f4e5dc, 4, CDE, 0x0), (0x2f4ffb0, 4, KIND, 0x0), (0x2f569c4, 4, PROC, 0x0), (0x2f59d84, 4, PROC, 0x0),
    (0x2f5a99c, 4, PROC, 0x0), (0x2f5aa78, 4, PROC, 0x0), (0x2f5ac54, 4, PROC, 0x0), (0x2f5b044, 4, PROC, 0x0),
    (0x2f5c51c, 4, PROC, 0x0), (0x2f5e43c, 4, PROC, 0x0), (0x2f5ee68, 4, PROC, 0x0), (0x2f5f238, 4, PROC, 0x0),
    (0x2f60480, 4, PROC, 0x0), (0x2f61a8c, 4, PROC, 0x0), (0x2f61aec, 4, PROC, 0x0), (0x2f61b6c, 4, PROC, 0x0),
    (0x2f61c28, 4, PROC, 0x0), (0x2f61cd0, 4, PROC, 0x0), (0x2f6228c, 4, PROC, 0x0), (0x2f622ec, 4, PROC, 0x0),
    (0x2f6235c, 4, PROC, 0x0), (0x2f62ddc, 4, PROC, 0x0), (0x2f646c0, 4, CDE, 0x0), (0x2f92474, 4, CDE, 0x0),
    (0x2f92aac, 4, CDE, 0x0), (0x2f945d0, 4, CDE, 0x0), (0x2f94748, 4, CDE, 0x0), (0x2fa4468, 4, ZBG, 0x0),
    (0x306d1dc, 4, CDE, 0x0), (0x3086030, 4, CDE, 0x0), (0x309668c, 4, CDE, 0x0), (0x3096ad8, 4, CDE, 0x0),
    (0x3096bc4, 4, CDE, 0x0), (0x3096c94, 4, CDE, 0x0), (0x3096f94, 4, CDE, 0x0), (0x3097488, 4, CDE, 0x0),
    (0x309784c, 4, CDE, 0x0), (0x30978e4, 4, CDE, 0x0), (0x3097974, 4, CDE, 0x0), (0x3097a10, 4, CDE, 0x0),
    (0x3098998, 4, CDE, 0x0), (0x3098a94, 4, CDE, 0x0), (0x3098bfc, 4, CDE, 0x0), (0x30998a4, 4, CDE, 0x0),
    (0x30a5ba0, 4, CDE, 0x0), (0x30a73e4, 4, CDE, 0x0), (0x30a7720, 4, CDE, 0x0), (0x30a9bb8, 4, CDE, 0x0),
    (0x30aac44, 4, CDE, 0x0), (0x30aad38, 4, CDE, 0x0), (0x30aae68, 4, CDE, 0x0), (0x30aaed0, 4, PROC, 0x0),
    (0x30b3b00, 4, CDE, 0x0), (0x30b3ff8, 4, CDE, 0x0), (0x34fe964, 4, CDE, 0x0), (0x364fbac, 4, CDE, 0x0),
    (0x383a340, 0, MCS, 0x0), (0x383a340, 4, MCS, 0x0), (0x383a8a0, 4, KIND, 0x0), (0x383cd60, 4, ZBG, 0x0),
    (0x3842e04, 4, MCS, 0x0), (0x3843004, 4, MCS, 0x0), (0x3844744, 4, CDE, 0x0), (0x3845770, 4, PROC, 0x0),
    (0x38457e0, 4, CDE, 0x0),
)
# (VA, old instruction, new instruction)
CODE_PATCHES = (
    (0xFFFFFE0009ED041C, 0x91080023, 0x91100023),  # reset handler: add x3, x1, #32 * 16 -> #64 * 16, entries searched
    (0xFFFFFE000A8404F8, 0x110C016A, 0x1106016A),  # thread_call_initialize: add w10, w11, #0x300 -> #0x180 calls
    (0xFFFFFE000A84051C, 0x52805FCD, 0x52802FCD),  # and its loop: mov w13, #766 -> #382
    (0xFFFFFE000A847D80, 0x52800401, 0x52800801),  # register_and_init_prng: mov w1, #32 -> #64 generators
    # recount_startup reads each CPU's kind from a local array of 32, all zero on this machine; read 0 instead
    (0xFFFFFE000A83E824, 0xB86A796E, 0x5280000E),  # ldr w14, [x11, x10, lsl #2] -> mov w14, #0
    (0xFFFFFE000A83E8A8, 0xB869796D, 0x5280000D),  # ldr w13, [x11, x9, lsl #2] -> mov w13, #0
)

# pmap gives each CPU 4 copy windows of 16 KiB at (index << 14) | (cpu << 16) in a 3 MiB region: room for 48.
# Above 48, index the region by window first, (index << 20) | (cpu << 14), and give each CPU 3: room for 64.
# These are all the places that build a window's address or bound its index.
WINDOW_CPUS = 48
WINDOW_PATCHES = (
    (0xFFFFFE000A08F300, 0x53103D08, 0x53124508),  # pmap_map_cpu_windows_copy_internal: lsl w8, w8, #16 -> #14
    (0xFFFFFE000A08F528, 0x91401294, 0x91440294),  # next window: add x20, x20, #0x4000 -> #0x100000
    (0xFFFFFE000A08F52C, 0xF100127F, 0xF1000E7F),  # cmp x19, #4 -> #3
    (0xFFFFFE000A08F550, 0xF100127F, 0xF1000E7F),  # cmp x19, #4 -> #3
    (0xFFFFFE000A08F704, 0x7100101F, 0x71000C1F),  # pmap_unmap_cpu_windows_copy_internal: cmp w0, #4 -> #3
    (0xFFFFFE000A08F714, 0x53103D08, 0x53124508),  # lsl w8, w8, #16 -> #14
    (0xFFFFFE000A08F718, 0x2A133908, 0x2A135108),  # orr w8, w8, w19, lsl #14 -> #20
    (0xFFFFFE000A0A3044, 0x7100101F, 0x71000C1F),  # bcopy_phys_internal: cmp w0, #4 -> #3
    (0xFFFFFE000A0A3050, 0x53124408, 0x530C2C08),  # lsl w8, w0, #14 -> #20
    (0xFFFFFE000A0A3054, 0x2A194108, 0x2A193908),  # orr w8, w8, w25, lsl #16 -> #14
    (0xFFFFFE000A0A30AC, 0x7100101F, 0x71000C1F),  # cmp w0, #4 -> #3
    (0xFFFFFE000A0A30B4, 0x53124748, 0x530C2F48),  # lsl w8, w26, #14 -> #20
    (0xFFFFFE000A0A30B8, 0x2A194108, 0x2A193908),  # orr w8, w8, w25, lsl #16 -> #14
    (0xFFFFFE000A0A3350, 0x7100101F, 0x71000C1F),  # bzero_phys_internal: cmp w0, #4 -> #3
    (0xFFFFFE000A0A3358, 0x531246A8, 0x530C2EA8),  # lsl w8, w21, #14 -> #20
    (0xFFFFFE000A0A335C, 0x2A1B4108, 0x2A1B3908),  # orr w8, w8, w27, lsl #16 -> #14
    (0xFFFFFE000A0A3834, 0x7100101F, 0x71000C1F),  # ml_phys_read_data: cmp w0, #4 -> #3
    (0xFFFFFE000A0A3840, 0x53124409, 0x530C2C09),  # lsl w9, w0, #14 -> #20
    (0xFFFFFE000A0A3844, 0x2A084128, 0x2A083928),  # orr w8, w9, w8, lsl #16 -> #14
    (0xFFFFFE000A0A3CD8, 0x7100101F, 0x71000C1F),  # ml_phys_write_data: cmp w0, #4 -> #3
    (0xFFFFFE000A0A3CE4, 0x53124409, 0x530C2C09),  # lsl w9, w0, #14 -> #20
    (0xFFFFFE000A0A3CE8, 0x2A084128, 0x2A083928),  # orr w8, w9, w8, lsl #16 -> #14
)

# TPIDR_EL0 gives programs their CPU number. malloc stores it plus 1 in 6 bits (libmalloc's xca_alloc_idx), so what CPUs
# 63 and up free is never used again (docs/KERNEL.md, "The CPU number programs see"). Give programs the number modulo 32.
HINT_CPUS = 63
HINT_PATCHES = (
    (0xFFFFFE000A0AAA94, 0x12002D29, 0x12001129),  # ml_parse_cpu_topology: and w9, w9, #0xfff -> #0x1f
    (0xFFFFFE000A0AB55C, 0x12002D4B, 0x1200114B),  # ml_processor_register, cpu_tpidr_el0: and w11, w10, #0xfff -> #0x1f
)

# malloc keeps a list of free memory for each of 241 kinds of allocation and each CPU. Every program sets all of them up
# when it starts (1.5 MB with 128 CPUs), and fork() locks and unlocks each. With the boot argument
# malloc_xzone_slot_config=1 it has one per CPU cluster instead. We have no clusters, so tell programs of 16 made-up ones:
# the count in the commpage, and CPU number modulo 16 in TPIDR_EL0 bits 12 to 19. The kernel keeps its single cluster.
MALLOC_SLOTS = 16
SLOT_ARGS = " malloc_xzone_slot_config=1"
SLOT_PATCHES = (
    (0xFFFFFE000A0AAA9C, 0x33141D09, 0x33140D29),  # ml_parse_cpu_topology: bfi w9, w8, #12, #8 -> bfi w9, w9, #12, #4
    (0xFFFFFE000A0AB560, 0x33141D2B, 0x33140D6B),  # ml_processor_register: bfi w11, w9, #12, #8 -> bfi w11, w11, #12, #4
    (0xFFFFFE000A0B6FD4, 0xB9432D08, 0x52800008 | MALLOC_SLOTS << 5),  # commpage_populate: ldr w8, [x8, #0x32c] -> mov w8, #16
)


def layout() -> dict[str, int]:
    """New VA of each array, sized for CAPACITY CPUs."""
    out, at = {}, FREE
    for name, (_, size, align) in ARRAYS.items():
        at = -(-at // align) * align
        out[name] = at
        at += size * CAPACITY
    if at > POOL + POOL_SIZE:
        raise ValueError("per-CPU arrays do not fit in the freed pool")
    return out


def _word(out: bytearray, va: int) -> int:
    return struct.unpack_from("<I", out, va - BASE)[0]


def _put(out: bytearray, va: int, value: int) -> None:
    struct.pack_into("<I", out, va - BASE, value)


def _adrp(out: bytearray, va: int, old: int, new: int) -> None:
    x = _word(out, va)
    if x & 0x9F000000 != 0x90000000:
        raise ValueError(f"no adrp at {va:#x}")
    imm = ((x >> 29) & 3) | (((x >> 5) & 0x7FFFF) << 2)
    imm -= (1 << 21) if imm & (1 << 20) else 0
    if (va & ~0xFFF) + (imm << 12) != old & ~0xFFF:
        raise ValueError(f"adrp at {va:#x} does not name {old:#x}")
    imm = ((new & ~0xFFF) - (va & ~0xFFF)) >> 12
    _put(out, va, (x & 0x9F00001F) | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5))


def _low(out: bytearray, va: int, old: int, new: int) -> None:
    """Rewrite the low 12 bits of an add or an unsigned-offset load or store."""
    x = _word(out, va)
    if x & 0xFFC00000 == 0x91000000:  # add, 64-bit, unshifted
        scale = 0
    elif x & 0x3B000000 == 0x39000000:
        scale = x >> 30
        if (x >> 26) & 1 and scale == 0 and (x >> 23) & 1:
            scale = 4
    else:
        raise ValueError(f"no add, load or store at {va:#x}")
    if ((x >> 10) & 0xFFF) << scale != old & 0xFFF or new & ((1 << scale) - 1):
        raise ValueError(f"instruction at {va:#x} does not name {old:#x}")
    _put(out, va, (x & ~(0xFFF << 10)) | (((new & 0xFFF) >> scale) << 10))


def move_arrays(out: bytearray, new: dict[str, int], capacity: int) -> None:
    """Repoint every site in ARRAYS to new, where each array gets capacity entries."""
    for name, (old, size, _) in ARRAYS.items():
        if any(out[old - BASE:old - BASE + size * 32]) or any(out[new[name] - BASE:new[name] - BASE + size * capacity]):
            raise ValueError(f"{name} or its new place is not zero")
    for adrp, dist, name, off in SITES:
        old, moved = ARRAYS[name][0] + off, new[name] + off
        if dist:
            _low(out, BASE + adrp + dist, old, moved)
        elif moved & 0xFFF:
            raise ValueError(f"{name} must start a page")
    for adrp in sorted({(s[0], s[2], s[3]) for s in SITES}):
        _adrp(out, BASE + adrp[0], ARRAYS[adrp[1]][0] + adrp[2], new[adrp[1]] + adrp[2])
    ptr = struct.unpack_from("<Q", out, TOPOLOGY_CPUS - BASE)[0]
    if ptr & 0x3FFFFFFF != ARRAYS[TOPO][0] - BASE:
        raise ValueError("topology_info.cpus does not point at topology_cpu_array")
    struct.pack_into("<Q", out, TOPOLOGY_CPUS - BASE, (ptr & ~0x3FFFFFFF) | (new[TOPO] - BASE))


def replace(out: bytearray, patches: tuple[tuple[int, int, int], ...]) -> None:
    for va, old_insn, new_insn in patches:
        if _word(out, va) != old_insn:
            raise ValueError(f"unexpected instruction at {va:#x}")
        _put(out, va, new_insn)


def patch_cpus(kc: bytes, cpus: int = WINDOW_CPUS) -> bytes:
    """Return kc with room for cpus, up to CAPACITY. Raises without a partial result on a mismatch."""
    if cpus > CAPACITY:
        raise ValueError(f"at most {CAPACITY} CPUs")
    out = bytearray(kc)
    move_arrays(out, layout(), CAPACITY)
    replace(out, CODE_PATCHES + (WINDOW_PATCHES if cpus > WINDOW_CPUS else ()) +
            (HINT_PATCHES + SLOT_PATCHES if cpus > HINT_CPUS else ()))
    return bytes(out)
