#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Unit tests and A64 instruction-level simulation for malum-xlate/xnu_ticket_locks.py."""
from __future__ import annotations

import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
XLATE = REPO_ROOT / "malum-xlate"
sys.path.insert(0, str(XLATE))
os.environ.setdefault("MALUM_MACHINE", str(REPO_ROOT.parent / "machines" / "astra.conf"))

import xnu_psets  # noqa: E402
import xnu_ticket_locks as xtl  # noqa: E402


# ---- Exact ARMv8-A A64 instruction encoders & DecodeBitMasks helpers ----


def decode_limm(sf: int, n_bit: int, immr: int, imms: int) -> int | None:
    """ARM DDI 0487 DecodeBitMasks(N, imms, immr, immediate=TRUE)."""
    val = (n_bit << 6) | (~imms & 0x3F)
    if val == 0:
        return None
    len_bit = val.bit_length() - 1
    if len_bit < 1:
        return None
    esize = 1 << len_bit
    if sf == 0 and esize > 32:
        return None
    levels = esize - 1
    s = imms & levels
    r = immr & levels
    if s == levels:
        return None
    welem = (1 << (s + 1)) - 1
    rol = ((welem >> r) | (welem << (esize - r))) & ((1 << esize) - 1)
    datasize = 64 if sf else 32
    out = 0
    for shift in range(0, datasize, esize):
        out |= rol << shift
    return out


def sext(v: int, bits: int) -> int:
    s = 1 << (bits - 1)
    return (v ^ s) - s


def enc_b(off_words: int, link: bool = False) -> int:
    return (0x94000000 if link else 0x14000000) | (off_words & 0x3FFFFFF)


def enc_b_cond(off_words: int, cond: int) -> int:
    return 0x54000000 | ((off_words & 0x7FFFF) << 5) | (cond & 0xF)


def enc_cbz(rt: int, off_words: int, nz: bool = False, sf: int = 0) -> int:
    return (sf << 31) | (0x35000000 if nz else 0x34000000) | ((off_words & 0x7FFFF) << 5) | rt


def enc_tbz(rt: int, bit: int, off_words: int, nz: bool = False) -> int:
    b5 = (bit >> 5) & 1
    b40 = bit & 0x1F
    return (b5 << 31) | (0x37000000 if nz else 0x36000000) | (b40 << 19) | ((off_words & 0x3FFF) << 5) | rt


def enc_adrp(pc: int, target: int, rd: int) -> int:
    imm = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def enc_movz(rd: int, imm16: int, lsl: int = 0, sf: int = 0) -> int:
    return (sf << 31) | 0x52800000 | ((lsl // 16) << 21) | ((imm16 & 0xFFFF) << 5) | rd


def enc_movk(rd: int, imm16: int, lsl: int = 0, sf: int = 0) -> int:
    return (sf << 31) | 0x72800000 | ((lsl // 16) << 21) | ((imm16 & 0xFFFF) << 5) | rd


def enc_add_imm(rd: int, rn: int, imm12: int, sf: int = 0) -> int:
    return (sf << 31) | 0x11000000 | ((imm12 & 0xFFF) << 10) | (rn << 5) | rd


def enc_add_reg(rd: int, rn: int, rm: int, lsl: int = 0, sf: int = 0) -> int:
    return (sf << 31) | 0x0B000000 | (rm << 16) | ((lsl & 0x3F) << 10) | (rn << 5) | rd


def enc_eor_lsr(rd: int, rn: int, rm: int, lsr: int, sf: int = 0) -> int:
    return (sf << 31) | 0x4A400000 | (rm << 16) | ((lsr & 0x3F) << 10) | (rn << 5) | rd


def enc_orr_lsl(rd: int, rn: int, rm: int, lsl: int, sf: int = 0) -> int:
    return (sf << 31) | 0x2A000000 | (rm << 16) | ((lsl & 0x3F) << 10) | (rn << 5) | rd


def enc_cmp_reg(rn: int, rm: int, sf: int = 0) -> int:
    return (sf << 31) | 0x6B00001F | (rm << 16) | (rn << 5)


def enc_cset(rd: int, cond: int, sf: int = 0) -> int:
    # CSINC Rd, WZR, WZR, invert(cond)
    return (sf << 31) | 0x1A9F07E0 | ((cond ^ 1) << 12) | rd


def enc_ubfm(rd: int, rn: int, immr: int, imms: int, sf: int = 0) -> int:
    return (sf << 31) | 0x53000000 | (sf << 22) | ((immr & 0x3F) << 16) | ((imms & 0x3F) << 10) | (rn << 5) | rd


def enc_ldrb(rt: int, rn: int, off: int = 0) -> int:
    return 0x39400000 | ((off & 0xFFF) << 10) | (rn << 5) | rt


def enc_strb(rt: int, rn: int, off: int = 0) -> int:
    return 0x39000000 | ((off & 0xFFF) << 10) | (rn << 5) | rt


def enc_ldrh(rt: int, rn: int, off: int = 0) -> int:
    return 0x79400000 | (((off // 2) & 0xFFF) << 10) | (rn << 5) | rt


def enc_ldr32(rt: int, rn: int, off: int = 0) -> int:
    return 0xB9400000 | (((off // 4) & 0xFFF) << 10) | (rn << 5) | rt


def enc_str32(rt: int, rn: int, off: int = 0) -> int:
    return 0xB9000000 | (((off // 4) & 0xFFF) << 10) | (rn << 5) | rt


def enc_stlrb(rt: int, rn: int) -> int:
    return 0x089FFC00 | (rn << 5) | rt


def enc_ldadda32(rs: int, rt: int, rn: int, acquire: bool = True, release: bool = False) -> int:
    return 0xB8200000 | (int(acquire) << 23) | (int(release) << 22) | (rs << 16) | (rn << 5) | rt


def enc_ldaddb(rs: int, rt: int, rn: int, acquire: bool = True, release: bool = True) -> int:
    return 0x38200000 | (int(acquire) << 23) | (int(release) << 22) | (rs << 16) | (rn << 5) | rt


def enc_casa32(rs: int, rt: int, rn: int) -> int:
    return 0x88E07C00 | (rs << 16) | (rn << 5) | rt


def enc_casah16(rs: int, rt: int, rn: int) -> int:
    return 0x48E07C00 | (rs << 16) | (rn << 5) | rt


def enc_ldaxrh(rt: int, rn: int) -> int:
    return 0x485FFC00 | (rn << 5) | rt


def enc_stlxrh(rs: int, rt: int, rn: int) -> int:
    return 0x4800FC00 | (rs << 16) | (rn << 5) | rt


def _uleb(val: int) -> bytes:
    out = bytearray()
    while True:
        b = val & 0x7F
        val >>= 7
        if val:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


# ---- Synthetic Mach-O (MH_FILESET and MH_EXECUTE) Builder ----


BASE_VA = 0xFFFFFE0007004000
KERNEL_HDR_OFF = 0x1000
KEXT_HDR_OFF = 0x2000
FAIRPLAY_HDR_OFF = 0x2800
DATA_OFF = 0x4000
TEXT_EXEC_OFF = 0x8000
KEXT_EXEC_OFF = 0xC000
FAIRPLAY_EXEC_OFF = xtl.FAIRPLAY_INJECT_LO - BASE_VA  # inside ignored FairPlayIOKit injection window
BOOT_EXEC_OFF = xtl.VMA2_HAS_LOCK_PV_STORE_VA - BASE_VA - 0x100  # covers 0xFFFFFE000A849298
LINKEDIT_OFF = BOOT_EXEC_OFF + 0x2000

HAS_LOCK_PV_VA = BASE_VA + DATA_OFF + 0x148


class _Asm:
    """Emit functions into an executable buffer and record symbols and function starts."""

    def __init__(self, base_va: int) -> None:
        self.base_va = base_va
        self.words: list[int] = []
        self.syms: dict[str, int] = {}
        self.starts: list[int] = []
        self.fn_addrs: dict[str, int] = {}

    @property
    def pc(self) -> int:
        return self.base_va + len(self.words) * 4

    def start_fn(self, name: str, *, export: bool = True, bti: bool = False) -> int:
        va = self.pc
        self.starts.append(va)
        self.fn_addrs[name] = va
        if export:
            self.syms[name] = va
        if bti:
            self.words.append(xtl.BTI_C)
        self.words.append(xtl.PACIBSP)
        return va

    def emit(self, *insns: int) -> None:
        self.words.extend(insns)

    def bl_to(self, target_va: int) -> None:
        self.words.append(enc_b((target_va - self.pc) // 4, link=True))

    def b_to(self, target_va: int) -> None:
        self.words.append(enc_b((target_va - self.pc) // 4, link=False))


def build_synthetic_kernel(
    *,
    fileset: bool = True,
    contended_a6_mode: str = "tbz",
    inject_unclassified_a1: bool = False,
    inject_kext_a1: bool = False,
    inject_fairplay_a1: bool = True,
    omit_caller_a1: bool = False,
    omit_caller_a3: bool = False,
    omit_contended_a6_guard: bool = False,
) -> tuple[bytearray, dict[str, int]]:
    """Build a flat-mapped arm64 Mach-O (MH_FILESET or MH_EXECUTE) exercising all A1..A6 patterns."""
    asm = _Asm(BASE_VA + TEXT_EXEC_OFF)

    # 1. hw_lck_ticket_unlock_kick_pv(hw_lck_ticket_t *lck, uint8_t ticket): stub returning cleanly.
    kick_pv_va = asm.start_fn("_hw_lck_ticket_unlock_kick_pv", export=False)
    asm.emit(0xD65F03C0)

    # 2. hw_lck_ticket_contended(hw_lck_ticket_t *lck, uint8_t mt):
    #    Spins with WFE until equal_tickets(lck->cticket, mt), then checks (cticket & 1) to CASAH-clear bit 0.
    hw_contended_va = asm.start_fn("_hw_lck_ticket_contended", export=False, bti=True)
    loop_pc = asm.pc
    asm.emit(
        enc_ldr32(2, 0, 0),              # ldr w2, [x0]
        enc_ubfm(3, 2, 16, 23),          # ubfx w3, w2, #16, #8 (value.cticket)
        0x4A010064,                      # eor w4, w3, w1
        0x721F189F,                      # tst w4, #0xfe          [A5 -> tst w4, #0xff]
        enc_b_cond(+3, 0x0),             # b.eq +12 (exit spin)
        xtl.WFE,                         # wfe
    )
    asm.b_to(loop_pc)

    if contended_a6_mode == "tbz":
        # Inline CASAH guarded by TBZ w3, #0, done (or unguarded if omit_contended_a6_guard)
        if not omit_contended_a6_guard:
            asm.emit(enc_tbz(3, 0, +7, nz=False))  # tbz w3, #0, done  [A6 -> b done]
        asm.emit(
            enc_add_imm(8, 0, 2, sf=1),  # add x8, x0, #2 (&lck->tcurnext)
            0x121F1865,                  # and w5, w3, #0xfe (ticket_count)
            enc_add_imm(6, 5, 2),        # add w6, w5, #2 (olck.nticket)
            enc_orr_lsl(7, 3, 6, 8),     # orr w7, w3, w6, lsl #8 (olck.tcurnext)
            enc_orr_lsl(9, 5, 6, 8),     # orr w9, w5, w6, lsl #8 (nlck.tcurnext)
            enc_casah16(7, 9, 8),        # casah w7, w9, [x8]
            enc_movz(0, 1),              # done: mov w0, #1 (HW_LOCK_ACQUIRED)
            0xD65F03C0,                  # ret
        )
    elif contended_a6_mode == "tbnz":
        # Out-of-line cold CASAH block reached via TBNZ w3, #0, cold
        if not omit_contended_a6_guard:
            asm.emit(enc_tbz(3, 0, +3, nz=True))   # tbnz w3, #0, cold [A6 -> nop]
        asm.emit(
            enc_movz(0, 1),              # mov w0, #1
            0xD65F03C0,                  # ret
            enc_add_imm(8, 0, 2, sf=1),  # cold: add x8, x0, #2
            0x121F1865,                  # and w5, w3, #0xfe
            enc_add_imm(6, 5, 2),        # add w6, w5, #2
            enc_orr_lsl(7, 3, 6, 8),     # orr w7, w3, w6, lsl #8
            enc_orr_lsl(9, 5, 6, 8),     # orr w9, w5, w6, lsl #8
            enc_casah16(7, 9, 8),        # casah w7, w9, [x8]
            enc_movz(0, 1),              # mov w0, #1
            0xD65F03C0,                  # ret
        )
    else:
        raise ValueError(contended_a6_mode)

    # 3. lck_ticket_contended(lck_ticket_t *tlock, uint8_t mt, thread_t cthread):
    #    Delegates &tlock->tu (x0 + 8) and mt (w1) to hw_lck_ticket_contended, then sets lck_ticket_owner.
    lck_contended_va = asm.start_fn("_lck_ticket_contended", export=False)
    asm.emit(
        0xA9BF7BFD,                      # stp x29, x30, [sp, #-16]!
        0xA9BF53F3,                      # stp x19, x20, [sp, #-16]!
        enc_add_imm(19, 0, 0, sf=1),     # mov x19, x0
        enc_add_imm(20, 2, 0, sf=1),     # mov x20, x2 (ctid)
        enc_add_imm(0, 19, 8, sf=1),     # add x0, x19, #8 (&tlock->tu)
    )
    asm.bl_to(hw_contended_va)
    asm.emit(
        enc_str32(20, 19, 12),           # str w20, [x19, #12] (lck_ticket_owner = ctid)
        0xA8C153F3,                      # ldp x19, x20, [sp], #16
        0xA8C17BFD,                      # ldp x29, x30, [sp], #16
        0xD65F03C0,                      # ret
    )

    # 4. _lck_ticket_lock(lck_ticket_t *tlock, uint32_t ctid_in_w1_for_sim):
    #    Uses MOVZ w8, #0x200, LSL #16 + LDADDA on &tlock->tu; exact 8-bit fast-path check; contended slow path.
    asm.start_fn("_lck_ticket_lock", export=True, bti=True)
    asm.emit(
        enc_add_imm(9, 0, 8, sf=1),      # add x9, x0, #8 (&tlock->tu)
        enc_movz(8, 0x200, lsl=16),      # movz w8, #0x200, lsl #16 [A1 -> #0x100, lsl #16]
        enc_ldadda32(8, 10, 9),          # ldadda w8, w10, [x9]
        enc_ubfm(11, 10, 16, 23),        # ubfx w11, w10, #16, #8 (cticket)
        enc_ubfm(12, 10, 24, 31),        # lsr w12, w10, #24 (nticket)
        enc_cmp_reg(11, 12),             # cmp w11, w12
        enc_b_cond(+3, 0x1),             # b.ne +12 (contended)
        enc_str32(1, 0, 12),             # str w1, [x0, #12] (lck_ticket_owner)
        0xD65F03C0,                      # ret
        enc_add_imm(2, 1, 0, sf=1),      # contended: mov x2, x1 (ctid)
        enc_add_imm(1, 12, 0),           # mov w1, w12 (mt)
    )
    asm.b_to(lck_contended_va)           # tail-B to lck_ticket_contended

    # 5. _lck_ticket_lock_nopreempt: uses ORR w8, wzr, #0x02000000 + LDADD + UBFX #17,#7 / LSR #25 [A1 + A5].
    asm.start_fn("_lck_ticket_lock_nopreempt", export=True)
    asm.emit(
        enc_add_imm(9, 0, 8, sf=1),
        0x320703E8,                      # orr w8, wzr, #0x02000000 [A1 -> 0x320803E8]
        enc_ldadda32(8, 10, 9, acquire=False),  # ldadd w8, w10, [x9] (tests A=0 mask wildcard!)
        enc_ubfm(11, 10, 17, 23),        # ubfx w11, w10, #17, #7   [A5 -> ubfx #16, #8]
        enc_ubfm(12, 10, 25, 31),        # lsr w12, w10, #25        [A5 -> lsr #24]
        enc_cmp_reg(11, 12),
        enc_b_cond(+3, 0x1),
        enc_str32(1, 0, 12),
        0xD65F03C0,
        enc_add_imm(2, 1, 0, sf=1),
        enc_ubfm(1, 10, 24, 31),
    )
    asm.b_to(lck_contended_va)

    # 6. Unexported LTO-inlined caller (e.g. zalloc_fast_lock): uses 64-bit ORR x8, xzr, #0x02000000 + TST #0xfe0000,
    #    PLUS an unrelated pointer-tag clear `AND w15, w15, #0xfffffffe` 30 words away that must NOT be altered!
    asm.start_fn("_lto_inlined_caller", export=False)
    asm.emit(0xA9BF7BFD)                 # stp x29, x30, [sp, #-16]!
    if omit_caller_a1:
        asm.emit(enc_movz(8, 0x400, lsl=16))  # broken stride #0x04000000 -> must fail closed!
    else:
        asm.emit(0xB26703E8)             # orr x8, xzr, #0x02000000 [A1 -> 0xB26803E8]
    asm.emit(
        enc_ldadda32(8, 10, 0),          # ldadda w8, w10, [x0]
        enc_eor_lsr(11, 10, 10, 8),      # eor w11, w10, w10, lsr #8
        0x720F197F,                      # tst w11, #0xfe0000       [A5 -> tst w11, #0xff0000]
        enc_b_cond(+3, 0x0),             # b.eq acquired
        enc_ubfm(1, 10, 24, 31),         # lsr w1, w10, #24
    )
    asm.bl_to(hw_contended_va)
    # 25 NOPs separating the inlined lock from unrelated caller logic
    asm.emit(*([xtl.NOP] * 25))
    unrelated_and_va = asm.pc
    asm.emit(
        0x121F79EF,                      # and w15, w15, #0xfffffffe (unrelated flag clear, must stay untouched)
        0xA8C17BFD,
        0xD65F03C0,
    )

    # 7. hw_lck_ticket_reserve_orig_allow_invalid(hw_lck_ticket_t *lck):
    #    Tests MOVZ w9, #2 + ADD w11, w0, w9, LSL #24 + TBZ w0, #8 + CASA [A1].
    asm.start_fn("_hw_lck_ticket_reserve_orig_allow_invalid", export=False)
    asm.emit(
        enc_add_imm(8, 0, 0, sf=1),      # mov x8, x0
        enc_movz(9, 2),                  # movz w9, #2              [A1 -> movz w9, #1]
        enc_ldr32(0, 8, 0),              # ldr w0, [x8]
        enc_tbz(0, 8, +7, nz=False),     # 2: tbz w0, #8, invalid
        enc_add_reg(11, 0, 9, lsl=24),   # add w11, w0, w9, lsl #24
        enc_add_imm(12, 0, 0),           # mov w12, w0
        enc_casa32(0, 11, 8),            # casa w0, w11, [x8]
        enc_cmp_reg(12, 0),              # cmp w12, w0
        enc_b_cond(-5, 0x1),             # b.ne 2b
        0xD65F03C0,                      # ret (w0 = old lck_value)
        enc_movz(0, 0),                  # invalid: mov w0, #0
        0xD65F03C0,                      # ret
    )

    # 8. hw_lck_ticket_lock_allow_invalid: delegates reservation via BL to #7, then calls hw_lck_ticket_contended.
    asm.start_fn("_hw_lck_ticket_lock_allow_invalid", export=False)
    asm.emit(
        0xA9BF7BFD,
        0xA9BF53F3,
        enc_add_imm(19, 0, 0, sf=1),
    )
    asm.bl_to(asm.fn_addrs["_hw_lck_ticket_reserve_orig_allow_invalid"])
    asm.emit(
        enc_cbz(0, +7, nz=False),        # cbz w0, invalid_out
        enc_eor_lsr(11, 0, 0, 8),        # eor w11, w0, w0, lsr #8
        0x720F197F,                      # tst w11, #0xfe0000       [A5 -> #0xff0000]
        enc_b_cond(+4, 0x0),             # b.eq out_ok
        enc_ubfm(1, 0, 24, 31),          # lsr w1, w0, #24
        enc_add_imm(0, 19, 0, sf=1),     # mov x0, x19
    )
    asm.bl_to(hw_contended_va)
    asm.emit(
        enc_movz(0, 1),                  # out_ok / invalid_out
        0xA8C153F3,
        0xA8C17BFD,
        0xD65F03C0,
    )

    # 9. hw_lck_ticket_wait(hw_lck_ticket_t *lck, uint32_t ticket): no atomics, extracts w1 >> 24, calls contended.
    asm.start_fn("_hw_lck_ticket_wait", export=False)
    asm.emit(
        enc_ubfm(1, 1, 24, 31),          # lsr w1, w1, #24
        0x121F7821,                      # and w1, w1, #0xfffffffe  [A5 -> mov w1, w1]
    )
    asm.b_to(hw_contended_va)

    # 10. _lck_ticket_lock_try(lck_ticket_t *tlock, uint32_t ctid_in_w1):
    #     16-bit tcurnext loop with TST #0xfe00 [A5] and ADD #0x200 + CASAH [A2].
    asm.start_fn("_lck_ticket_lock_try", export=True)
    asm.emit(
        enc_add_imm(8, 0, 10, sf=1),     # add x8, x0, #10 (&tlock->tu.tcurnext)
        enc_ldrh(9, 8, 0),               # ldrh w9, [x8]
        0x4A09212A,                      # 1: eor w10, w9, w9, lsl #8
        0x7217195F,                      # tst w10, #0xfe00         [A5 -> tst w10, #0xff00]
        enc_b_cond(+10, 0x1),            # b.ne fail
        enc_add_imm(11, 9, 0x200),       # add w11, w9, #0x200      [A2 -> add w11, w9, #0x100]
        enc_ubfm(11, 11, 0, 15),         # uxth w11, w11
        enc_add_imm(12, 9, 0),           # mov w12, w9
        enc_casah16(9, 11, 8),           # casah w9, w11, [x8]
        enc_cmp_reg(12, 9),              # cmp w12, w9
        enc_b_cond(-8, 0x1),             # b.ne 1b
        enc_str32(1, 0, 12),             # str w1, [x0, #12]
        enc_movz(0, 1),                  # mov w0, #1
        0xD65F03C0,                      # ret
        enc_movz(0, 0),                  # fail: mov w0, #0
        0xD65F03C0,                      # ret
    )

    # 11. Unexported hw_lck_ticket_lock_try(hw_lck_ticket_t *lck):
    #     Exercises LDAXRH + UBFX #1,#7 / UBFX #9,#7 [A5] + byte ADD #2 + ORR LSL #8 + STLXRH [A2].
    asm.start_fn("_hw_lck_ticket_lock_try", export=False)
    asm.emit(
        enc_add_imm(8, 0, 2, sf=1),      # add x8, x0, #2
        enc_ldaxrh(9, 8),                # 1: ldaxrh w9, [x8]
        enc_ubfm(10, 9, 1, 7),           # ubfx w10, w9, #1, #7     [A5 -> uxtb w10, w9]
        enc_ubfm(11, 9, 9, 15),          # ubfx w11, w9, #9, #7     [A5 -> ubfx w11, w9, #8, #8]
        enc_cmp_reg(10, 11),             # cmp w10, w11
        enc_b_cond(+10, 0x1),            # b.ne fail
        enc_ubfm(12, 9, 8, 15),          # ubfx w12, w9, #8, #8 (olck.nticket)
        enc_add_imm(12, 12, 2),          # add w12, w12, #2         [A2 -> add w12, w12, #1]
        enc_ubfm(12, 12, 0, 7),          # uxtb w12, w12
        enc_ubfm(13, 9, 0, 7),           # uxtb w13, w9 (olck.cticket)
        enc_orr_lsl(13, 13, 12, 8),      # orr w13, w13, w12, lsl #8
        enc_stlxrh(14, 13, 8),           # stlxrh w14, w13, [x8]
        enc_cbz(14, -11, nz=True),       # cbnz w14, 1b
        enc_movz(0, 1),
        0xD65F03C0,
        enc_movz(0, 0),                  # fail:
        0xD65F03C0,
    )

    # 12. _lck_ticket_unlock(lck_ticket_t *tlock):
    #     Clears owner, checks lck_is_pv (bit 9 of tu), fast-path LDRB + ADD #2 + STLRB [A3],
    #     PV-path MOVZ #2 + LDADDALB [A3] + AND #0xfe [A5] + BL kick_pv.
    asm.start_fn("_lck_ticket_unlock", export=True, bti=True)
    asm.emit(
        enc_str32(31, 0, 12),            # str wzr, [x0, #12] (lck_ticket_owner = 0)
        enc_ldr32(8, 0, 8),              # ldr w8, [x0, #8] (tlock->tu.lck_value)
        enc_tbz(8, 9, +6, nz=True),      # tbnz w8, #9, pv_path
        enc_add_imm(9, 0, 10, sf=1),     # add x9, x0, #10 (&tlock->tu.cticket)
        enc_ldrb(10, 9, 0),              # ldrb w10, [x9]
        enc_add_imm(10, 10, 4 if omit_caller_a3 else 2),  # add w10, w10, #2 [A3 -> #1]
        enc_stlrb(10, 9),                # stlrb w10, [x9]
        0xD65F03C0,                      # ret
        # pv_path:
        enc_add_imm(9, 0, 10, sf=1),     # add x9, x0, #10
        enc_movz(11, 2),                 # movz w11, #2             [A3 -> movz w11, #1]
        enc_ldaddb(11, 10, 9),           # ldaddalb w11, w10, [x9]
        enc_tbz(10, 0, +5, nz=False),    # tbz w10, #0, pv_done
        enc_add_imm(0, 0, 8, sf=1),      # add x0, x0, #8
        enc_add_imm(10, 10, 2),          # add w10, w10, #2
        0x121F1941,                      # and w1, w10, #0xfe       [A5 -> and w1, w10, #0xff]
    )
    asm.b_to(kick_pv_va)
    asm.emit(0xD65F03C0)                 # pv_done: ret

    # 13. Unexported hw_lck_ticket_init_locked(hw_lck_ticket_t *lck):
    #     Loads has_lock_pv via ADRP+LDRB, builds 0x02000144 via MOVZ #0x144 + MOVK #0x200, LSL #16 [A4].
    asm.start_fn("_hw_lck_ticket_init_locked", export=False)
    adrp_pc = asm.pc
    asm.emit(
        enc_adrp(adrp_pc, HAS_LOCK_PV_VA, 8),
        enc_ldrb(9, 8, HAS_LOCK_PV_VA & 0xFFF),
        enc_movz(10, 0x144),             # movz w10, #0x144 (LCK_TYPE_TICKET | lck_valid)
        enc_orr_lsl(10, 10, 9, 9),       # orr w10, w10, w9, lsl #9 (lck_is_pv)
        enc_movk(10, 0x200, lsl=16),     # movk w10, #0x200, lsl #16 [A4 -> #0x100, lsl #16]
        enc_str32(10, 0, 0),             # str w10, [x0]
        0xD65F03C0,
    )

    # 14. Exported _lck_ticket_init_locked: tests ORR w10, w10, #0x02000000 variant of A4.
    asm.start_fn("_lck_ticket_init_locked", export=True)
    asm.emit(
        enc_movz(9, 0x44, lsl=16),
        enc_movz(9, 0x44),
        enc_ubfm(9, 9, 8, 7),            # lsl w9, w9, #24 (lck_ticket_type = 0x44 << 24)
        enc_str32(9, 0, 0),
        enc_str32(31, 0, 4),
        enc_movz(10, 0x144),
        0x3207014A,                      # orr w10, w10, #0x02000000 [A4 -> 0x3208014A]
        enc_str32(10, 0, 8),
        enc_str32(31, 0, 12),
        0xD65F03C0,
    )

    # 15. Unexported hw_lck_ticket_held(hw_lck_ticket_t *lck):
    #     Loads 16-bit tcurnext, EOR w9, w8, w8, LSR #8, TST w9, #0xfe [A5], CSET w0, ne.
    asm.start_fn("_hw_lck_ticket_held", export=False)
    asm.emit(
        enc_ldrh(8, 0, 2),               # ldrh w8, [x0, #2]
        enc_eor_lsr(9, 8, 8, 8),         # eor w9, w8, w8, lsr #8
        0x721F193F,                      # tst w9, #0xfe            [A5 -> tst w9, #0xff]
        enc_cset(0, 0x1),                # cset w0, ne
        0xD65F03C0,
    )

    # 16. Optional negative-test unclassified +0x02000000 LDADDA in unrelated kernel counter function.
    if inject_unclassified_a1:
        asm.start_fn("_unrelated_atomic_counter", export=False)
        asm.emit(
            enc_movz(8, 0x200, lsl=16),
            enc_ldadda32(8, 0, 0),
            0xD65F03C0,
        )

    # Boot exec segment holding lck_init_pv at VMA2_HAS_LOCK_PV_STORE_VA (0xFFFFFE000A849298).
    boot_va = BASE_VA + BOOT_EXEC_OFF
    boot_words = [xtl.NOP] * 0x80
    store_idx = (xtl.VMA2_HAS_LOCK_PV_STORE_VA - boot_va) // 4
    boot_words[store_idx - 2] = xtl.PACIBSP
    boot_words[store_idx - 1] = enc_adrp(xtl.VMA2_HAS_LOCK_PV_STORE_VA - 4, HAS_LOCK_PV_VA, 8)
    boot_words[store_idx] = enc_strb(31, 8, HAS_LOCK_PV_VA & 0xFFF)  # strb wzr, [x8, #0x148]
    boot_words[store_idx + 1] = 0xD65F03C0

    # Assemble flat Mach-O image buffer.
    total_size = LINKEDIT_OFF + 0x4000
    img = bytearray(total_size)

    # Write kernel __TEXT_EXEC and __TEXT_BOOT_EXEC words.
    struct.pack_into(f"<{len(asm.words)}I", img, TEXT_EXEC_OFF, *asm.words)
    struct.pack_into(f"<{len(boot_words)}I", img, BOOT_EXEC_OFF, *boot_words)

    # Write diagnostic string in __DATA and an ADRP+ADD referencer so string cross-check is exercised.
    diag = b"cticket: 0x%x, nticket: 0x%x\0"
    img[DATA_OFF + 0x200 : DATA_OFF + 0x200 + len(diag)] = diag
    diag_va = BASE_VA + DATA_OFF + 0x200
    ref_off = TEXT_EXEC_OFF + len(asm.words) * 4
    ref_va = BASE_VA + ref_off
    ref_words = (
        xtl.PACIBSP,
        enc_adrp(ref_va + 4, diag_va, 0),
        enc_add_imm(0, 0, diag_va & 0xFFF, sf=1),
        0xD65F03C0,
    )
    struct.pack_into("<4I", img, ref_off, *ref_words)
    text_exec_bytes = (len(asm.words) + len(ref_words)) * 4

    # Build LC_SYMTAB and LC_FUNCTION_STARTS in __LINKEDIT.
    strtab = bytearray(b"\0")
    symtab = bytearray()
    for name, sva in sorted(asm.syms.items()):
        strx = len(strtab)
        strtab.extend(name.encode("ascii") + b"\0")
        symtab.extend(struct.pack("<IBBHQ", strx, 0x0F, 1, 0, sva))
    sym_off = LINKEDIT_OFF
    img[sym_off : sym_off + len(symtab)] = symtab
    str_off = (sym_off + len(symtab) + 7) & ~7
    img[str_off : str_off + len(strtab)] = strtab

    kernel_hdr_va = BASE_VA + (KERNEL_HDR_OFF if fileset else 0)
    fstarts_blob = bytearray()
    prev_va = kernel_hdr_va
    for sva in sorted(asm.starts + [boot_va + (store_idx - 2) * 4, ref_va]):
        fstarts_blob.extend(_uleb(sva - prev_va))
        prev_va = sva
    fstarts_off = (str_off + len(strtab) + 7) & ~7
    img[fstarts_off : fstarts_off + len(fstarts_blob)] = fstarts_blob

    def pack_seg64(name: bytes, vmaddr: int, vmsize: int, fileoff: int, filesize: int, prot: int) -> bytes:
        return struct.pack(
            "<2I16s4Q2i2I",
            xtl.LC_SEGMENT_64,
            72,
            name.ljust(16, b"\0"),
            vmaddr,
            vmsize,
            fileoff,
            filesize,
            prot,
            prot,
            0,
            0,
        )

    kernel_cmds = b"".join(
        [
            pack_seg64(b"__TEXT", kernel_hdr_va, 0x1000, KERNEL_HDR_OFF if fileset else 0, 0x1000, 5),
            pack_seg64(b"__DATA", BASE_VA + DATA_OFF, 0x1000, DATA_OFF, 0x1000, 3),
            pack_seg64(b"__TEXT_EXEC", BASE_VA + TEXT_EXEC_OFF, 0x4000, TEXT_EXEC_OFF, text_exec_bytes, 5),
            pack_seg64(b"__TEXT_BOOT_EXEC", boot_va, 0x1000, BOOT_EXEC_OFF, len(boot_words) * 4, 5),
            pack_seg64(b"__LINKEDIT", BASE_VA + LINKEDIT_OFF, 0x4000, LINKEDIT_OFF, 0x4000, 1),
            struct.pack("<6I", xtl.LC_SYMTAB, 24, sym_off, len(asm.syms), str_off, len(strtab)),
            struct.pack("<4I", xtl.LC_FUNCTION_STARTS, 16, fstarts_off, len(fstarts_blob)),
        ]
    )

    def write_macho_hdr(off: int, filetype: int, ncmds: int, cmds: bytes) -> None:
        struct.pack_into("<8I", img, off, xtl.MH_MAGIC_64, xtl.CPU_TYPE_ARM64, 2, filetype, ncmds, len(cmds), 0, 0)
        img[off + 32 : off + 32 + len(cmds)] = cmds

    if not fileset:
        write_macho_hdr(0, xtl.MH_EXECUTE, 7, kernel_cmds)
    else:
        write_macho_hdr(KERNEL_HDR_OFF, xtl.MH_EXECUTE, 7, kernel_cmds)

        # Dummy kext 1: normal kext outside FairPlayIOKit injection range.
        kext_words = (
            (enc_movz(8, 0x200, lsl=16), enc_ldadda32(8, 0, 0), 0xD65F03C0)
            if inject_kext_a1
            else (xtl.PACIBSP, enc_movz(0, 0), 0xD65F03C0)
        )
        struct.pack_into(f"<{len(kext_words)}I", img, KEXT_EXEC_OFF, *kext_words)
        kext_cmds = pack_seg64(
            b"__TEXT_EXEC", BASE_VA + KEXT_EXEC_OFF, 0x1000, KEXT_EXEC_OFF, len(kext_words) * 4, 5
        )
        write_macho_hdr(KEXT_HDR_OFF, 0xB, 1, kext_cmds)

        # Dummy kext 2: FairPlayIOKit inside [FAIRPLAY_INJECT_LO, FAIRPLAY_INJECT_HI), must be ignored even with A1 bytes.
        fp_words = (
            (enc_movz(8, 0x200, lsl=16), enc_ldadda32(8, 0, 0), 0xD65F03C0)
            if inject_fairplay_a1
            else (0xD65F03C0,)
        )
        struct.pack_into(f"<{len(fp_words)}I", img, FAIRPLAY_EXEC_OFF, *fp_words)
        fp_cmds = pack_seg64(
            b"__TEXT_EXEC", xtl.FAIRPLAY_INJECT_LO, 0x1000, FAIRPLAY_EXEC_OFF, len(fp_words) * 4, 5
        )
        write_macho_hdr(FAIRPLAY_HDR_OFF, 0xB, 1, fp_cmds)

        def pack_fileset_entry(bundle: bytes, hdr_off: int) -> bytes:
            raw_name = bundle + b"\0"
            pad = (-len(raw_name)) & 7
            size = 32 + len(raw_name) + pad
            return struct.pack("<2I2Q2I", xtl.LC_FILESET_ENTRY, size, BASE_VA + hdr_off, hdr_off, 32, 0) + raw_name + (
                b"\0" * pad
            )

        top_cmds = b"".join(
            [
                pack_seg64(b"__TEXT", BASE_VA, total_size, 0, total_size, 5),
                pack_fileset_entry(b"com.apple.kernel", KERNEL_HDR_OFF),
                pack_fileset_entry(b"com.apple.driver.DummyKext", KEXT_HDR_OFF),
                pack_fileset_entry(b"com.apple.driver.FairPlayIOKit", FAIRPLAY_HDR_OFF),
            ]
        )
        write_macho_hdr(0, xtl.MH_FILESET, 4, top_cmds)

    addrs = dict(asm.fn_addrs)
    addrs["unrelated_and_va"] = unrelated_and_va
    return img, addrs


# ---- Pure-Python A64 Machine-Code Interpreter for Ticket-Lock Verification ----


class _A64Memory:
    """Flat virtual memory combining the Mach-O image with a writable data/stack arena."""

    def __init__(self, kc: bytes | bytearray, arena_va: int = 0xFFFFFE0020000000, arena_size: int = 0x40000) -> None:
        self.kc = kc
        self.arena_va = arena_va
        self.arena = bytearray(arena_size)

    def _slice(self, va: int, size: int) -> tuple[bytearray | bytes, int]:
        if BASE_VA <= va and va + size <= BASE_VA + len(self.kc):
            return self.kc, va - BASE_VA
        if self.arena_va <= va and va + size <= self.arena_va + len(self.arena):
            return self.arena, va - self.arena_va
        raise RuntimeError(f"unmapped A64 memory access at {va:#x} ({size} B)")

    def read(self, va: int, size: int) -> int:
        buf, off = self._slice(va, size)
        fmt = {1: "<B", 2: "<H", 4: "<I", 8: "<Q"}[size]
        return struct.unpack_from(fmt, buf, off)[0]

    def write(self, va: int, size: int, val: int) -> None:
        buf, off = self._slice(va, size)
        if not isinstance(buf, bytearray):
            raise RuntimeError("write to read-only memory")
        fmt = {1: "<B", 2: "<H", 4: "<I", 8: "<Q"}[size]
        struct.pack_into(fmt, buf, off, val & ((1 << (8 * size)) - 1))


class _A64Fiber:
    """Single virtual CPU executing 32-bit A64 machine words against shared _A64Memory."""

    RETURN_SENTINEL = 0xFFFFFE00DEAD0000

    def __init__(self, mem: _A64Memory, sp: int) -> None:
        self.mem = mem
        self.regs = [0] * 31
        self.sp = sp
        self.pc = 0
        self.n = 0
        self.z = 0
        self.c = 0
        self.v = 0
        self.excl_addr: int | None = None
        self.excl_val: int = 0
        self.done = True

    def start_call(self, fn_va: int, x0: int = 0, x1: int = 0, x2: int = 0) -> None:
        self.regs[0] = x0 & 0xFFFFFFFFFFFFFFFF
        self.regs[1] = x1 & 0xFFFFFFFFFFFFFFFF
        self.regs[2] = x2 & 0xFFFFFFFFFFFFFFFF
        self.regs[30] = self.RETURN_SENTINEL
        self.pc = fn_va
        self.done = False

    def _r(self, idx: int, sf: int = 1, sp_ok: bool = False) -> int:
        if idx == 31:
            val = self.sp if sp_ok else 0
        else:
            val = self.regs[idx]
        return val & (0xFFFFFFFFFFFFFFFF if sf else 0xFFFFFFFF)

    def _w(self, idx: int, val: int, sf: int = 1, sp_ok: bool = False) -> None:
        mask = 0xFFFFFFFFFFFFFFFF if sf else 0xFFFFFFFF
        val &= mask
        if idx == 31:
            if sp_ok:
                self.sp = val
        else:
            self.regs[idx] = val

    def _set_nzcv_sub(self, a: int, b: int, sf: int) -> int:
        bits = 64 if sf else 32
        mask = (1 << bits) - 1
        sign = 1 << (bits - 1)
        a &= mask
        b &= mask
        res = (a - b) & mask
        self.n = 1 if (res & sign) else 0
        self.z = 1 if res == 0 else 0
        self.c = 1 if a >= b else 0
        self.v = 1 if (((a ^ b) & (a ^ res)) & sign) else 0
        return res

    def _cond(self, cond: int) -> bool:
        base = (cond >> 1) & 7
        if base == 0:
            ok = self.z == 1
        elif base == 1:
            ok = self.c == 1
        elif base == 2:
            ok = self.n == 1
        elif base == 3:
            ok = self.v == 1
        elif base == 4:
            ok = self.c == 1 and self.z == 0
        elif base == 5:
            ok = self.n == self.v
        elif base == 6:
            ok = self.z == 0 and self.n == self.v
        else:
            ok = True
        return (not ok) if (cond & 1) and base != 7 else ok

    def step(self) -> str:
        """Execute one A64 instruction; returns 'run', 'wfe', or 'done'."""
        if self.done:
            return "done"
        pc = self.pc
        w = self.mem.read(pc, 4)
        self.pc = pc + 4
        sf = (w >> 31) & 1

        # Hints & RET
        if w in (xtl.NOP, xtl.PACIBSP, xtl.BTI_C, xtl.BTI_JC, 0xD50320BF):
            return "run"
        if w == xtl.WFE:
            return "wfe"
        if w in xtl.RET_WORDS:
            rn = (w >> 5) & 0x1F
            tgt = self._r(rn, 1)
            if tgt == self.RETURN_SENTINEL:
                self.done = True
                return "done"
            self.pc = tgt
            return "run"

        # Unconditional B / BL
        if (w & 0x7C000000) == 0x14000000:
            if (w >> 31) & 1:
                self._w(30, pc + 4, 1)
            self.pc = pc + sext(w & 0x3FFFFFF, 26) * 4
            return "run"

        # B.cond
        if (w & 0xFF000010) == 0x54000000:
            if self._cond(w & 0xF):
                self.pc = pc + sext((w >> 5) & 0x7FFFF, 19) * 4
            return "run"

        # CBZ / CBNZ
        if (w & 0x7E000000) == 0x34000000:
            val = self._r(w & 0x1F, sf)
            nz = bool((w >> 24) & 1)
            if (val != 0) == nz:
                self.pc = pc + sext((w >> 5) & 0x7FFFF, 19) * 4
            return "run"

        # TBZ / TBNZ
        if (w & 0x7E000000) == 0x36000000:
            bit = ((w >> 31) << 5) | ((w >> 19) & 0x1F)
            val = self._r(w & 0x1F, 1)
            nz = bool((w >> 24) & 1)
            if bool((val >> bit) & 1) == nz:
                self.pc = pc + sext((w >> 5) & 0x3FFF, 14) * 4
            return "run"

        # ADRP
        if (w & 0x9F000000) == 0x90000000:
            imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
            self._w(w & 0x1F, (pc & ~0xFFF) + (sext(imm, 21) << 12), 1)
            return "run"

        # MOVZ / MOVK
        if (w & 0x7F800000) == 0x52800000:
            hw = ((w >> 21) & 3) * 16
            imm16 = (w >> 5) & 0xFFFF
            self._w(w & 0x1F, imm16 << hw, sf)
            return "run"
        if (w & 0x7F800000) == 0x72800000:
            hw = ((w >> 21) & 3) * 16
            imm16 = (w >> 5) & 0xFFFF
            cur = self._r(w & 0x1F, sf) & ~(0xFFFF << hw)
            self._w(w & 0x1F, cur | (imm16 << hw), sf)
            return "run"

        # ADD / SUB (immediate)
        if (w & 0x1F800000) == 0x11000000:
            is_sub = bool((w >> 30) & 1)
            set_flags = bool((w >> 29) & 1)
            sh = 12 if ((w >> 22) & 1) else 0
            imm = ((w >> 10) & 0xFFF) << sh
            rn_val = self._r((w >> 5) & 0x1F, sf, sp_ok=True)
            rd = w & 0x1F
            if is_sub and set_flags:
                res = self._set_nzcv_sub(rn_val, imm, sf)
                self._w(rd, res, sf, sp_ok=False)
            else:
                res = (rn_val - imm) if is_sub else (rn_val + imm)
                self._w(rd, res, sf, sp_ok=not set_flags)
            return "run"

        # Logical (immediate): AND / ORR / EOR / ANDS
        if (w & 0x1F800000) == 0x12000000:
            opc = (w >> 29) & 3
            n_bit = (w >> 22) & 1
            immr = (w >> 16) & 0x3F
            imms = (w >> 10) & 0x3F
            imm = decode_limm(sf, n_bit, immr, imms)
            assert imm is not None, f"bad logical imm in {w:#x}"
            rn_val = self._r((w >> 5) & 0x1F, sf)
            rd = w & 0x1F
            if opc == 0:
                self._w(rd, rn_val & imm, sf, sp_ok=True)
            elif opc == 1:
                self._w(rd, rn_val | imm, sf, sp_ok=True)
            elif opc == 2:
                self._w(rd, rn_val ^ imm, sf, sp_ok=True)
            else:
                res = rn_val & imm
                bits = 64 if sf else 32
                self.n = (res >> (bits - 1)) & 1
                self.z = 1 if res == 0 else 0
                self.c = 0
                self.v = 0
                self._w(rd, res, sf, sp_ok=False)
            return "run"

        # UBFM / BFM
        if (w & 0x7F800000) == 0x53000000:
            bits = 64 if sf else 32
            immr = (w >> 16) & 0x3F
            imms = (w >> 10) & 0x3F
            src = self._r((w >> 5) & 0x1F, sf)
            if imms >= immr:
                width = imms - immr + 1
                res = (src >> immr) & ((1 << width) - 1)
            else:
                lsl = (bits - immr) % bits
                width = imms + 1
                res = (src & ((1 << width) - 1)) << lsl
            self._w(w & 0x1F, res, sf)
            return "run"
        if (w & 0x7F800000) == 0x33000000:
            bits = 64 if sf else 32
            immr = (w >> 16) & 0x3F
            imms = (w >> 10) & 0x3F
            src = self._r((w >> 5) & 0x1F, sf)
            dst = self._r(w & 0x1F, sf)
            lsl = (bits - immr) % bits
            width = imms + 1
            mask = ((1 << width) - 1) << lsl
            self._w(w & 0x1F, (dst & ~mask) | ((src << lsl) & mask), sf)
            return "run"

        # CSINC (CSET)
        if (w & 0x7FE00C00) == 0x1A800400:
            cond = (w >> 12) & 0xF
            rn = (w >> 5) & 0x1F
            rm = (w >> 16) & 0x1F
            res = self._r(rn, sf) if self._cond(cond) else (self._r(rm, sf) + 1)
            self._w(w & 0x1F, res, sf)
            return "run"

        # Logical (shifted register): AND / ORR / EOR / ANDS
        if (w & 0x1F000000) == 0x0A000000:
            opc = (w >> 29) & 3
            shift_kind = (w >> 22) & 3
            inv = bool((w >> 21) & 1)
            rm_val = self._r((w >> 16) & 0x1F, sf)
            amt = (w >> 10) & 0x3F
            bits = 64 if sf else 32
            mask = (1 << bits) - 1
            if shift_kind == 0:
                rm_val = (rm_val << amt) & mask
            elif shift_kind == 1:
                rm_val = rm_val >> amt
            if inv:
                rm_val = (~rm_val) & mask
            rn_val = self._r((w >> 5) & 0x1F, sf)
            if opc == 0:
                res = rn_val & rm_val
            elif opc == 1:
                res = rn_val | rm_val
            elif opc == 2:
                res = rn_val ^ rm_val
            else:
                res = rn_val & rm_val
                self.n = (res >> (bits - 1)) & 1
                self.z = 1 if res == 0 else 0
                self.c = 0
                self.v = 0
            self._w(w & 0x1F, res, sf)
            return "run"

        # ADD / SUB / SUBS (shifted register)
        if (w & 0x1F200000) == 0x0B000000:
            is_sub = bool((w >> 30) & 1)
            set_flags = bool((w >> 29) & 1)
            shift_kind = (w >> 22) & 3
            rm_val = self._r((w >> 16) & 0x1F, sf)
            amt = (w >> 10) & 0x3F
            bits = 64 if sf else 32
            mask = (1 << bits) - 1
            if shift_kind == 0:
                rm_val = (rm_val << amt) & mask
            elif shift_kind == 1:
                rm_val = rm_val >> amt
            rn_val = self._r((w >> 5) & 0x1F, sf)
            if is_sub and set_flags:
                res = self._set_nzcv_sub(rn_val, rm_val, sf)
            else:
                res = (rn_val - rm_val) if is_sub else (rn_val + rm_val)
            self._w(w & 0x1F, res, sf)
            return "run"

        # STP / LDP pre-index & post-index (64-bit pairs on stack)
        if (w & 0xFFC00000) == 0xA9BF0000 or (w & 0xFFC00000) == 0xA9800000:
            imm7 = sext((w >> 15) & 0x7F, 7) * 8
            rn = (w >> 5) & 0x1F
            addr = self._r(rn, 1, sp_ok=True) + imm7
            self._w(rn, addr, 1, sp_ok=True)
            self.mem.write(addr, 8, self._r(w & 0x1F, 1))
            self.mem.write(addr + 8, 8, self._r((w >> 10) & 0x1F, 1))
            return "run"
        if (w & 0xFFC00000) == 0xA8C00000:
            imm7 = sext((w >> 15) & 0x7F, 7) * 8
            rn = (w >> 5) & 0x1F
            addr = self._r(rn, 1, sp_ok=True)
            self._w(w & 0x1F, self.mem.read(addr, 8), 1)
            self._w((w >> 10) & 0x1F, self.mem.read(addr + 8, 8), 1)
            self._w(rn, addr + imm7, 1, sp_ok=True)
            return "run"

        # Unsigned-offset LDR / STR (1, 2, 4, 8 bytes)
        if (w & 0x3B800000) == 0x39000000:
            size = 1 << (w >> 30)
            is_load = bool((w >> 22) & 1)
            off = ((w >> 10) & 0xFFF) * size
            addr = self._r((w >> 5) & 0x1F, 1, sp_ok=True) + off
            rt = w & 0x1F
            if is_load:
                self._w(rt, self.mem.read(addr, size), 1 if size == 8 else 0)
            else:
                self.mem.write(addr, size, self._r(rt, 1 if size == 8 else 0))
            return "run"

        # LDADD* (32-bit and 8-bit)
        if xtl._is_ldadd32(w) or xtl._is_ldadd8(w):
            size = 4 if xtl._is_ldadd32(w) else 1
            addr = self._r((w >> 5) & 0x1F, 1, sp_ok=True)
            old = self.mem.read(addr, size)
            addend = self._r((w >> 16) & 0x1F, 0)
            self.mem.write(addr, size, old + addend)
            self._w(w & 0x1F, old, 0)
            return "run"

        # CAS* (32-bit and 16-bit)
        if xtl._is_cas32(w) or xtl._is_cas16(w):
            size = 4 if xtl._is_cas32(w) else 2
            mask = (1 << (8 * size)) - 1
            addr = self._r((w >> 5) & 0x1F, 1, sp_ok=True)
            rs = (w >> 16) & 0x1F
            expected = self._r(rs, 0) & mask
            cur = self.mem.read(addr, size)
            if cur == expected:
                self.mem.write(addr, size, self._r(w & 0x1F, 0) & mask)
            self._w(rs, cur, 0)
            return "run"

        # STLRB / LDARB / LDAXRH / STLXRH
        if (w & 0xFFFFFC00) == 0x089FFC00:  # STLRB
            addr = self._r((w >> 5) & 0x1F, 1, sp_ok=True)
            self.mem.write(addr, 1, self._r(w & 0x1F, 0))
            return "run"
        if (w & 0xFFFF7C00) == 0x485F7C00:  # LDXRH / LDAXRH
            addr = self._r((w >> 5) & 0x1F, 1, sp_ok=True)
            val = self.mem.read(addr, 2)
            self.excl_addr = addr
            self.excl_val = val
            self._w(w & 0x1F, val, 0)
            return "run"
        if (w & 0xFFE07C00) == 0x48007C00:  # STXRH / STLXRH
            addr = self._r((w >> 5) & 0x1F, 1, sp_ok=True)
            rs = (w >> 16) & 0x1F
            if self.excl_addr == addr and self.mem.read(addr, 2) == self.excl_val:
                self.mem.write(addr, 2, self._r(w & 0x1F, 0))
                self._w(rs, 0, 0)
            else:
                self._w(rs, 1, 0)
            self.excl_addr = None
            return "run"

        raise RuntimeError(f"unhandled A64 instruction {w:#010x} at {pc:#x}")

    def run_to_return(self, max_steps: int = 2000) -> int:
        for _ in range(max_steps):
            st = self.step()
            if st == "done":
                return self._r(0, 0)
            if st == "wfe":
                raise RuntimeError("unexpected WFE stall during single-actor call")
        raise RuntimeError("exceeded instruction budget")


# ---- Unit Test Cases ----


class TestTicketLockEncodings(unittest.TestCase):
    def test_logical_immediate_constants_match_armv8_spec(self) -> None:
        """Verify every logical-immediate opcode in xnu_ticket_locks.py against DecodeBitMasks."""
        cases = (
            (0x320703E0, 0, 0x02000000),  # ORR w0, wzr, #0x02000000
            (0x320803E0, 0, 0x01000000),  # ORR w0, wzr, #0x01000000
            (0xB26703E0, 1, 0x02000000),  # ORR x0, xzr, #0x02000000
            (0xB26803E0, 1, 0x01000000),  # ORR x0, xzr, #0x01000000
            (0x721F181F, 0, 0x000000FE),  # TST w0, #0xfe
            (0x72001C1F, 0, 0x000000FF),  # TST w0, #0xff
            (0x7217181F, 0, 0x0000FE00),  # TST w0, #0xfe00
            (0x72181C1F, 0, 0x0000FF00),  # TST w0, #0xff00
            (0x720F181F, 0, 0x00FE0000),  # TST w0, #0xfe0000
            (0x72101C1F, 0, 0x00FF0000),  # TST w0, #0xff0000
            (0x121F1800, 0, 0x000000FE),  # AND w0, w0, #0xfe
            (0x12001C00, 0, 0x000000FF),  # AND w0, w0, #0xff
            (0x12171800, 0, 0x0000FE00),  # AND w0, w0, #0xfe00
            (0x12181C00, 0, 0x0000FF00),  # AND w0, w0, #0xff00
            (0x120F1800, 0, 0x00FE0000),  # AND w0, w0, #0xfe0000
            (0x12101C00, 0, 0x00FF0000),  # AND w0, w0, #0xff0000
            (0x121F7800, 0, 0xFFFFFFFE),  # AND w0, w0, #0xfffffffe
        )
        for insn, sf, expected in cases:
            got = decode_limm(sf, (insn >> 22) & 1, (insn >> 16) & 0x3F, (insn >> 10) & 0x3F)
            self.assertEqual(got, expected, f"{insn:#010x} decoded to {got:#x} != {expected:#x}")


class TestTicketLockPatcher(unittest.TestCase):
    def test_patches_fileset_and_standalone_macho_both_a6_modes(self) -> None:
        for fileset in (True, False):
            for a6_mode in ("tbz", "tbnz"):
                kc, addrs = build_synthetic_kernel(fileset=fileset, contended_a6_mode=a6_mode)
                unrelated_off = addrs["unrelated_and_va"] - BASE_VA
                orig_unrelated = struct.unpack_from("<I", kc, unrelated_off)[0]

                counts = xtl.patch_ticket_locks(kc)
                self.assertEqual(counts["A1"], 4)
                self.assertEqual(counts["A2"], 2)
                self.assertEqual(counts["A3"], 2)
                self.assertEqual(counts["A4"], 2)
                self.assertGreaterEqual(counts["A5"], 9)
                self.assertEqual(counts["A6"], 1)
                self.assertEqual(counts["total"], sum(counts[k] for k in ("A1", "A2", "A3", "A4", "A5", "A6")))
                # Unrelated AND w15, w15, #0xfffffffe inside the LTO caller must remain untouched.
                self.assertEqual(struct.unpack_from("<I", kc, unrelated_off)[0], orig_unrelated)

    def test_fail_closed_invariants_leave_buffer_unmodified(self) -> None:
        bad_configs = (
            {"inject_unclassified_a1": True},
            {"inject_kext_a1": True},
            {"omit_caller_a1": True},
            {"omit_caller_a3": True},
            {"omit_contended_a6_guard": True},
        )
        for kwargs in bad_configs:
            kc, _ = build_synthetic_kernel(**kwargs)
            snapshot = bytes(kc)
            with self.assertRaises(ValueError, msg=f"expected ValueError for {kwargs}"):
                xtl.patch_ticket_locks(kc)
            self.assertEqual(bytes(kc), snapshot, f"buffer mutated on failure for {kwargs}")

    def test_cli_verify_and_json(self) -> None:
        kc, _ = build_synthetic_kernel(fileset=True, contended_a6_mode="tbz")
        with tempfile.TemporaryDirectory() as td:
            in_path = Path(td) / "kc.macho"
            out_path = Path(td) / "kc_patched.macho"
            in_path.write_bytes(kc)

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = xtl.main(["--verify", "--json", str(in_path)])
            self.assertEqual(rc, 0)
            rep = json.loads(buf.getvalue())
            self.assertTrue(rep["verified_only"])
            self.assertEqual(rep["counts"]["A1"], 4)
            self.assertEqual(in_path.read_bytes(), bytes(kc))

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = xtl.main(["--in", str(in_path), "--out", str(out_path), "--json"])
            self.assertEqual(rc2, 0)
            rep2 = json.loads(buf2.getvalue())
            self.assertFalse(rep2["verified_only"])
            expected = bytearray(kc)
            xtl.patch_ticket_locks(expected)
            self.assertEqual(out_path.read_bytes(), bytes(expected))

    def test_xnu_psets_bounds_and_127_gate(self) -> None:
        self.assertEqual(xnu_psets.TICKET_LOCK_CPUS, 127)
        self.assertEqual(xnu_psets.MAX_CPUS, 128)

    def test_hardening_h2_h3_h4_h5(self) -> None:
        """Cover BTI-only leaf kick_pv (H2), cold TBNZ kick_pv vs inline _enable_preemption (H3),
        LSE LDCLRB/LDCLRH A6 clear (H4), and whole-function paired UBFX #1,#7 / LSR #1 (H5)."""
        asm = _Asm(BASE_VA + TEXT_EXEC_OFF)

        # Shared helper called by BOTH lock and unlock (like _enable_preemption).
        preempt_va = asm.pc
        asm.starts.append(preempt_va)
        asm.syms["_enable_preemption"] = preempt_va
        asm.emit(xtl.PACIBSP, enc_movz(0, 0), 0xD65F03C0)

        # H2: BTI c-only leaf hw_lck_ticket_unlock_kick_pv (no PACIBSP), reached via tail-call B.
        kick_pv_va = asm.pc
        asm.emit(xtl.BTI_C, enc_movz(0, 0), 0xD65F03C0)

        # H4 + H5: hw_lck_ticket_contended with distant UBFX #1,#7 / LSR #1 pair and LDCLRB clear.
        hw_contended_va = asm.start_fn("_hw_lck_ticket_contended", export=False, bti=True)
        ubfx_mt_va = asm.pc
        asm.emit(
            0x53011C25,                      # ubfx w5, w1, #1, #7  [A5 -> uxtb w5, w1]
            *([xtl.NOP] * 10),               # >6 instructions separating prologue from spin loop (H5)
        )
        loop_pc = asm.pc
        lsr_ct_va = asm.pc
        asm.emit(
            enc_ldr32(2, 0, 0),              # ldr w2, [x0]
            enc_ubfm(3, 2, 16, 23),          # ubfx w3, w2, #16, #8
            0x53017C64,                      # lsr w4, w3, #1       [A5 -> mov w4, w3]
            enc_cmp_reg(4, 5),               # cmp w4, w5
            enc_b_cond(+3, 0x0),             # b.eq exit_spin
            xtl.WFE,                         # wfe
        )
        asm.b_to(loop_pc)
        # exit_spin: TBZ w3, #0, done -> B done over LSE LDCLRB
        tbz_a6_va = asm.pc
        asm.emit(
            enc_tbz(3, 0, +4, nz=False),     # tbz w3, #0, done     [A6 -> b done]
            enc_add_imm(8, 0, 2, sf=1),      # add x8, x0, #2
            enc_movz(9, 1),                  # mov w9, #1
            0x3829110A,                      # ldclrb w9, w10, [x8]
            enc_movz(0, 1),                  # done: mov w0, #1
            0xD65F03C0,                      # ret
        )

        # _lck_ticket_lock calls _enable_preemption and hw_lck_ticket_contended.
        asm.start_fn("_lck_ticket_lock", export=True, bti=True)
        asm.emit(0xA9BF7BFD, enc_add_imm(9, 0, 8, sf=1), enc_movz(8, 0x200, lsl=16), enc_ldadda32(8, 10, 9))
        asm.bl_to(preempt_va)
        asm.emit(enc_ubfm(11, 10, 16, 23), enc_ubfm(12, 10, 24, 31), enc_cmp_reg(11, 12), enc_b_cond(+2, 0x1))
        asm.emit(0xA8C17BFD, 0xD65F03C0)
        asm.emit(enc_add_imm(1, 12, 0))
        asm.bl_to(hw_contended_va)
        asm.emit(0xA8C17BFD, 0xD65F03C0)

        # H3: _lck_ticket_unlock has LDADDALB -> TBNZ w10, #0, Lcold -> BL _enable_preemption at +2,
        # and Lcold (at +20 instructions) tail-branches to BTI-only leaf kick_pv_va.
        asm.start_fn("_lck_ticket_unlock", export=True, bti=True)
        asm.emit(
            0xA9BF7BFD,
            enc_ldr32(8, 0, 8),
            enc_tbz(8, 9, +6, nz=True),
            enc_add_imm(9, 0, 10, sf=1),
            enc_ldrb(10, 9, 0),
            enc_add_imm(10, 10, 2),          # A3 fast path -> #1
            enc_stlrb(10, 9),
            0xA8C17BFD,
            0xD65F03C0,
            enc_add_imm(9, 0, 10, sf=1),
            enc_movz(11, 2),                 # A3 PV path -> #1
            enc_ldaddb(11, 10, 9),           # LDADDALB w11, w10, [x9]
            enc_tbz(10, 0, +20, nz=True),    # tbnz w10, #0, Lcold (+20 insns)
        )
        asm.bl_to(preempt_va)                # inline +2: must NOT be mistaken for kick_pv!
        asm.emit(0xA8C17BFD, 0xD65F03C0, *([xtl.NOP] * 17))
        # Lcold:
        asm.emit(0xA8C17BFD)
        asm.b_to(kick_pv_va)                 # tail-B to BTI-only leaf kick_pv

        # Wrap into a minimal standalone MH_EXECUTE image.
        total_size = LINKEDIT_OFF + 0x2000
        img = bytearray(total_size)
        struct.pack_into(f"<{len(asm.words)}I", img, TEXT_EXEC_OFF, *asm.words)
        strtab = bytearray(b"\0")
        symtab = bytearray()
        for name, sva in sorted(asm.syms.items()):
            strx = len(strtab)
            strtab.extend(name.encode("ascii") + b"\0")
            symtab.extend(struct.pack("<IBBHQ", strx, 0x0F, 1, 0, sva))
        sym_off = LINKEDIT_OFF
        img[sym_off : sym_off + len(symtab)] = symtab
        str_off = (sym_off + len(symtab) + 7) & ~7
        img[str_off : str_off + len(strtab)] = strtab
        cmds = b"".join(
            [
                struct.pack(
                    "<2I16s4Q2i2I", xtl.LC_SEGMENT_64, 72, b"__TEXT".ljust(16, b"\0"),
                    BASE_VA, 0x1000, 0, 0x1000, 5, 5, 0, 0,
                ),
                struct.pack(
                    "<2I16s4Q2i2I", xtl.LC_SEGMENT_64, 72, b"__TEXT_EXEC".ljust(16, b"\0"),
                    BASE_VA + TEXT_EXEC_OFF, 0x4000, TEXT_EXEC_OFF, len(asm.words) * 4, 5, 5, 0, 0,
                ),
                struct.pack(
                    "<2I16s4Q2i2I", xtl.LC_SEGMENT_64, 72, b"__LINKEDIT".ljust(16, b"\0"),
                    BASE_VA + LINKEDIT_OFF, 0x2000, LINKEDIT_OFF, 0x2000, 1, 1, 0, 0,
                ),
                struct.pack("<6I", xtl.LC_SYMTAB, 24, sym_off, len(asm.syms), str_off, len(strtab)),
            ]
        )
        struct.pack_into("<8I", img, 0, xtl.MH_MAGIC_64, xtl.CPU_TYPE_ARM64, 2, xtl.MH_EXECUTE, 4, len(cmds), 0, 0)
        img[32 : 32 + len(cmds)] = cmds

        _, counts, anchors = xtl._analyze_ticket_locks(img)
        self.assertEqual(anchors["hw_lck_ticket_unlock_kick_pv"], kick_pv_va)
        self.assertEqual(anchors["hw_lck_ticket_contended"], hw_contended_va)
        self.assertEqual(counts["A1"], 1)
        self.assertEqual(counts["A3"], 2)
        self.assertEqual(counts["A5"], 2)
        self.assertEqual(counts["A6"], 1)
        xtl.patch_ticket_locks(img)
        self.assertEqual(struct.unpack_from("<I", img, ubfx_mt_va - BASE_VA)[0], 0x53001C25)  # uxtb w5, w1
        self.assertEqual(struct.unpack_from("<I", img, (lsr_ct_va + 8) - BASE_VA)[0], 0x2A0303E4)  # mov w4, w3
        self.assertEqual(struct.unpack_from("<I", img, tbz_a6_va - BASE_VA)[0], 0x14000004)  # b done


class TestTicketLockA64Execution(unittest.TestCase):
    """Execute actual unpatched vs. patched 32-bit A64 words against a shared lck_ticket_t in memory."""

    LOCK_VA = 0xFFFFFE0020000100
    STACK_BASE = 0xFFFFFE0020002000
    STACK_STRIDE = 0x200

    def _init_tlock(self, mem: _A64Memory) -> None:
        # lck_ticket_t: type=0x44<<24 at +0, pad=0 at +4, tu=0x00000144 at +8, owner=0 at +12
        mem.write(self.LOCK_VA + 0, 4, 0x44000000)
        mem.write(self.LOCK_VA + 4, 4, 0)
        mem.write(self.LOCK_VA + 8, 4, 0x00000144)
        mem.write(self.LOCK_VA + 12, 4, 0)

    @staticmethod
    def _advance_until_parked_or_done(fiber: _A64Fiber, max_steps: int = 500) -> str:
        for _ in range(max_steps):
            st = fiber.step()
            if st in ("done", "wfe"):
                return st
        raise RuntimeError("fiber did not park or finish within budget")

    def test_unpatched_breaks_at_128_cpus(self) -> None:
        kc, addrs = build_synthetic_kernel(fileset=True, contended_a6_mode="tbz")
        mem = _A64Memory(kc)
        self._init_tlock(mem)

        fibers = [_A64Fiber(mem, self.STACK_BASE + (i + 1) * self.STACK_STRIDE) for i in range(128)]
        # CPU 0 acquires immediately.
        fibers[0].start_call(addrs["_lck_ticket_lock"], self.LOCK_VA, 1000)
        self.assertEqual(self._advance_until_parked_or_done(fibers[0]), "done")
        self.assertEqual(mem.read(self.LOCK_VA + 12, 4), 1000)

        # CPUs 1..127 (127 waiters) all contend and spin at WFE.
        for cpu in range(1, 128):
            fibers[cpu].start_call(addrs["_lck_ticket_lock"], self.LOCK_VA, 1000 + cpu)
            self.assertEqual(self._advance_until_parked_or_done(fibers[cpu]), "wfe")

        # After 128 stride-2 increments, nticket wrapped from 254 + 2 -> 0 == cticket!
        tu_word = mem.read(self.LOCK_VA + 8, 4)
        self.assertEqual((tu_word >> 16) & 0xFF, 0)
        self.assertEqual((tu_word >> 24) & 0xFF, 0)

        # Unpatched hw_lck_ticket_held falsely reports unlocked (0), and _lck_ticket_lock_try double-acquires (1)!
        probe = _A64Fiber(mem, self.STACK_BASE + 300 * self.STACK_STRIDE)
        probe.start_call(addrs["_hw_lck_ticket_held"], self.LOCK_VA + 8)
        self.assertEqual(probe.run_to_return(), 0)

        probe.start_call(addrs["_lck_ticket_lock_try"], self.LOCK_VA, 9999)
        self.assertEqual(probe.run_to_return(), 1)
        self.assertEqual(mem.read(self.LOCK_VA + 12, 4), 9999)  # smashed CPU 0's ownership!

    def _verify_patched_n_cpus(self, n_cpus: int, a6_mode: str) -> None:
        kc, addrs = build_synthetic_kernel(fileset=True, contended_a6_mode=a6_mode)
        xtl.patch_ticket_locks(kc)
        mem = _A64Memory(kc)
        self._init_tlock(mem)

        fibers = [_A64Fiber(mem, self.STACK_BASE + (i + 1) * self.STACK_STRIDE) for i in range(n_cpus)]
        probe = _A64Fiber(mem, self.STACK_BASE + 300 * self.STACK_STRIDE)

        # Alternate between _lck_ticket_lock and _lck_ticket_lock_nopreempt across all n_cpus.
        fibers[0].start_call(addrs["_lck_ticket_lock"], self.LOCK_VA, 1000)
        self.assertEqual(self._advance_until_parked_or_done(fibers[0]), "done")

        for cpu in range(1, n_cpus):
            fn = addrs["_lck_ticket_lock"] if (cpu & 1) else addrs["_lck_ticket_lock_nopreempt"]
            fibers[cpu].start_call(fn, self.LOCK_VA, 1000 + cpu)
            self.assertEqual(self._advance_until_parked_or_done(fibers[cpu]), "wfe")

        # Held check MUST be 1, and both trylock variants MUST refuse double-acquisition (return 0).
        probe.start_call(addrs["_hw_lck_ticket_held"], self.LOCK_VA + 8)
        self.assertEqual(probe.run_to_return(), 1)
        probe.start_call(addrs["_lck_ticket_lock_try"], self.LOCK_VA, 9999)
        self.assertEqual(probe.run_to_return(), 0)
        probe.start_call(addrs["_hw_lck_ticket_lock_try"], self.LOCK_VA + 8)
        self.assertEqual(probe.run_to_return(), 0)
        self.assertEqual(mem.read(self.LOCK_VA + 12, 4), 1000)

        # Drain all n_cpus in strict FIFO order (verifies odd tickets 1, 3, ... never roll cticket back in A6!).
        for holder in range(n_cpus):
            self.assertEqual(mem.read(self.LOCK_VA + 12, 4), 1000 + holder)
            probe.start_call(addrs["_lck_ticket_unlock"], self.LOCK_VA)
            probe.run_to_return()

            if holder + 1 < n_cpus:
                nxt = holder + 1
                self.assertEqual(self._advance_until_parked_or_done(fibers[nxt]), "done")
                self.assertEqual(mem.read(self.LOCK_VA + 12, 4), 1000 + nxt)
                # Ensure a later waiter stays spinning on WFE (no double-wake on odd/even boundary).
                if nxt + 1 < n_cpus:
                    self.assertEqual(self._advance_until_parked_or_done(fibers[nxt + 1]), "wfe")

        # Lock is now completely free at cticket == nticket == (n_cpus & 0xff).
        probe.start_call(addrs["_hw_lck_ticket_held"], self.LOCK_VA + 8)
        self.assertEqual(probe.run_to_return(), 0)

        # Run 300 more lock/unlock cycles across 255 -> 0 wraparound, exercising try_lock as well.
        for step in range(300):
            if step % 3 == 0:
                probe.start_call(addrs["_lck_ticket_lock_try"], self.LOCK_VA, 5000 + step)
                self.assertEqual(probe.run_to_return(), 1)
            else:
                probe.start_call(addrs["_lck_ticket_lock"], self.LOCK_VA, 5000 + step)
                probe.run_to_return()
            self.assertEqual(mem.read(self.LOCK_VA + 12, 4), 5000 + step)
            probe.start_call(addrs["_lck_ticket_unlock"], self.LOCK_VA)
            probe.run_to_return()

        probe.start_call(addrs["_hw_lck_ticket_held"], self.LOCK_VA + 8)
        self.assertEqual(probe.run_to_return(), 0)

    def test_patched_passes_at_128_and_255_cpus_both_a6_modes(self) -> None:
        for a6_mode in ("tbz", "tbnz"):
            self._verify_patched_n_cpus(128, a6_mode)
        self._verify_patched_n_cpus(255, "tbz")

    def test_patched_init_locked_and_reserve_allow_invalid(self) -> None:
        kc, addrs = build_synthetic_kernel(fileset=True, contended_a6_mode="tbz")
        xtl.patch_ticket_locks(kc)
        mem = _A64Memory(kc)
        hw_va = self.LOCK_VA + 64

        f0 = _A64Fiber(mem, self.STACK_BASE + self.STACK_STRIDE)
        f1 = _A64Fiber(mem, self.STACK_BASE + 2 * self.STACK_STRIDE)

        # 1. hw_lck_ticket_init_locked writes 0x01000144 (cticket=0, nticket=1, valid=1, type=0x44).
        f0.start_call(addrs["_hw_lck_ticket_init_locked"], hw_va)
        f0.run_to_return()
        self.assertEqual(mem.read(hw_va, 4), 0x01000144)

        f0.start_call(addrs["_hw_lck_ticket_held"], hw_va)
        self.assertEqual(f0.run_to_return(), 1)

        # 2. Next acquirer via reserve_orig_allow_invalid draws ticket 1 (advancing nticket to 2) and waits.
        f1.start_call(addrs["_hw_lck_ticket_reserve_orig_allow_invalid"], hw_va)
        orig_ticket = f1.run_to_return()
        self.assertEqual(orig_ticket, 0x01000144)
        self.assertEqual(mem.read(hw_va, 4), 0x02000144)

        f1.start_call(addrs["_hw_lck_ticket_wait"], hw_va, orig_ticket)
        self.assertEqual(self._advance_until_parked_or_done(f1), "wfe")

        # Unlocking from init_locked advances cticket 0 -> 1, waking f1!
        mem.write(hw_va + 2, 1, 1)
        self.assertEqual(self._advance_until_parked_or_done(f1), "done")

        # 3. Clearing lck_valid (bit 8) makes reserve_orig_allow_invalid return 0 without incrementing nticket.
        mem.write(hw_va, 4, 0x01010044)  # valid = 0
        f0.start_call(addrs["_hw_lck_ticket_reserve_orig_allow_invalid"], hw_va)
        self.assertEqual(f0.run_to_return(), 0)
        self.assertEqual(mem.read(hw_va, 4), 0x01010044)


@unittest.skipUnless(
    shutil.which("aarch64-linux-gnu-gcc") and shutil.which("qemu-aarch64"),
    "needs aarch64-linux-gnu-gcc and qemu-aarch64",
)
class TestTicketLockQemuPthreads(unittest.TestCase):
    """Run 128 native A64 pthreads contending simultaneously on an 8-bit stride-1 ticket lock under qemu-aarch64."""

    def test_128_pthreads_stride1_under_qemu(self) -> None:
        c_src = r"""
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

enum { THREADS = 128, ITERS = 400 };
static volatile uint32_t g_lock = 0x00000144u;
static volatile uint32_t g_active = 0u;
static uint64_t g_counter = 0u;

static void tlock_acquire(volatile uint32_t *lck) {
    uint32_t old, add = 0x01000000u;
    __asm__ volatile("ldadda %w1, %w0, [%2]" : "=&r"(old) : "r"(add), "r"(lck) : "memory");
    uint8_t c = (uint8_t)(old >> 16), n = (uint8_t)(old >> 24);
    if (c == n) return;
    volatile const uint8_t *cp = (volatile const uint8_t *)lck + 2;
    while (__atomic_load_n(cp, __ATOMIC_ACQUIRE) != n) {
        __asm__ volatile("yield" ::: "memory");
    }
}

static void tlock_release(volatile uint32_t *lck) {
    volatile uint8_t *cp = (volatile uint8_t *)lck + 2;
    uint8_t c = __atomic_load_n(cp, __ATOMIC_RELAXED);
    __atomic_store_n(cp, (uint8_t)(c + 1u), __ATOMIC_RELEASE);
}

static void *worker(void *arg) {
    (void)arg;
    for (int i = 0; i < ITERS; ++i) {
        tlock_acquire(&g_lock);
        if (__atomic_fetch_add(&g_active, 1u, __ATOMIC_RELAXED) != 0u) abort();
        g_counter++;
        if (__atomic_fetch_sub(&g_active, 1u, __ATOMIC_RELAXED) != 1u) abort();
        tlock_release(&g_lock);
    }
    return NULL;
}

int main(void) {
    pthread_t th[THREADS];
    for (int i = 0; i < THREADS; ++i) {
        if (pthread_create(&th[i], NULL, worker, NULL) != 0) return 2;
    }
    for (int i = 0; i < THREADS; ++i) pthread_join(th[i], NULL);
    if (g_counter != (uint64_t)THREADS * ITERS) return 3;
    return 0;
}
"""
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / "t.c"
            exe = Path(td) / "t"
            src.write_text(c_src)
            subprocess.run(
                ["aarch64-linux-gnu-gcc", "-O2", "-march=armv8.2-a", "-static", "-pthread", str(src), "-o", str(exe)],
                check=True,
            )
            subprocess.run(["qemu-aarch64", str(exe)], check=True)


if __name__ == "__main__":
    unittest.main()
