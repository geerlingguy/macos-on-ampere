#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Widen XNU's 7-bit stride-2 ticket locks in place to full 8-bit stride-1 (0..255) for >=128 CPUs.

With CONFIG_PV_TICKET enabled, vma2 reserves bit 0 of cticket for a paravirtualized wait flag and advances
cticket and nticket by 2, leaving 128 ticket slots (at most 127 CPUs before 1 holder + 127 waiters wraps
nticket onto cticket). xnu_psets.py already forces has_lock_pv = 0, so lck_is_pv is always 0. This module
locates every ticket-lock function and inlined fast path in the Mach-O image, validates all call-graph and
encoding invariants fail-closed, and rewrites the stride, 7-bit equality masks, and contended post-spin
bit-0 clear to match XNU's non-PV 8-bit stride-1 layout in place.
"""
from __future__ import annotations

import argparse
import bisect
import json
import struct
from dataclasses import dataclass
from pathlib import Path

MH_MAGIC_64 = 0xFEEDFACF
CPU_TYPE_ARM64 = 0x0100000C
MH_EXECUTE = 0x2
MH_FILESET = 0xC

LC_SYMTAB = 0x2
LC_SEGMENT_64 = 0x19
LC_FUNCTION_STARTS = 0x26
LC_FILESET_ENTRY = 0x80000035

VM_PROT_EXECUTE = 0x4
S_ATTR_PURE_INSTRUCTIONS = 0x80000000
S_ATTR_SOME_INSTRUCTIONS = 0x00000400
S_ATTR_INSTRUCTIONS = S_ATTR_PURE_INSTRUCTIONS | S_ATTR_SOME_INSTRUCTIONS

# FairPlayIOKit dead RX region reused by malum_xlate / inject_el1_shim / build_malum_kext.
FAIRPLAY_INJECT_LO = 0xFFFFFE0008C62A60
FAIRPLAY_INJECT_HI = 0xFFFFFE0008E00000

# Known 26B131 vma2 lck_init_pv store site (xnu_psets.py) used to recover has_lock_pv's VA when stripped.
VMA2_HAS_LOCK_PV_STORE_VA = 0xFFFFFE000A849298

NOP = 0xD503201F
WFE = 0xD503205F
PACIBSP = 0xD503237F
BTI_C = 0xD503245F
BTI_JC = 0xD50324DF
RET_WORDS = (0xD65F03C0, 0xD65F0BFF, 0xD65F0FFF)  # RET, RETAA, RETAB


@dataclass(frozen=True)
class ExecRange:
    va: int
    end: int
    fileoff: int


@dataclass(frozen=True)
class Function:
    start: int
    end: int
    fileoff: int


def _sext(val: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (val ^ sign) - sign


def _uleb128_stream(data: bytes | memoryview) -> list[int]:
    out: list[int] = []
    idx, n = 0, len(data)
    while idx < n:
        val = 0
        shift = 0
        while True:
            if idx >= n:
                raise ValueError("truncated ULEB128 in LC_FUNCTION_STARTS")
            b = data[idx]
            idx += 1
            val |= (b & 0x7F) << shift
            if not (b & 0x80):
                break
            shift += 7
        out.append(val)
    return out


def _clip_out(lo: int, hi: int, fileoff: int, cut_lo: int, cut_hi: int) -> list[ExecRange]:
    if hi <= cut_lo or lo >= cut_hi:
        return [ExecRange(lo, hi, fileoff)]
    out: list[ExecRange] = []
    if lo < cut_lo:
        out.append(ExecRange(lo, cut_lo, fileoff))
    if cut_hi < hi:
        out.append(ExecRange(cut_hi, hi, fileoff + (cut_hi - lo)))
    return out


def _load_commands(buf: bytes | bytearray, hdr_off: int) -> list[tuple[int, int, int]]:
    if hdr_off < 0 or hdr_off + 32 > len(buf):
        raise ValueError(f"Mach-O header at {hdr_off:#x} exceeds buffer")
    magic, cputype, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from("<8I", buf, hdr_off)
    if magic != MH_MAGIC_64 or cputype != CPU_TYPE_ARM64:
        raise ValueError(f"not a 64-bit arm64 Mach-O at {hdr_off:#x} (magic={magic:#x}, cpu={cputype:#x})")
    if hdr_off + 32 + sizeofcmds > len(buf):
        raise ValueError("Mach-O load commands exceed buffer")
    cmds: list[tuple[int, int, int]] = []
    pos = hdr_off + 32
    end = pos + sizeofcmds
    for _ in range(ncmds):
        if pos + 8 > end:
            raise ValueError("truncated Mach-O load command")
        cmd, size = struct.unpack_from("<2I", buf, pos)
        if size < 8 or pos + size > end:
            raise ValueError(f"invalid load command size {size} at {pos:#x}")
        cmds.append((cmd, pos, size))
        pos += size
    return cmds


class _MachOView:
    """Parsed executable segments, symbols, and VA mapping for kernel and fileset kexts."""

    def __init__(self, kc: bytes | bytearray) -> None:
        if len(kc) < 32:
            raise ValueError("image too small to be a 64-bit Mach-O")
        magic, cputype, _, filetype, *_ = struct.unpack_from("<8I", kc, 0)
        if magic != MH_MAGIC_64 or cputype != CPU_TYPE_ARM64:
            raise ValueError(f"not an arm64 Mach-O64 (magic={magic:#x}, cputype={cputype:#x})")

        self.kc = kc
        self.filetype = filetype
        self.all_maps: list[tuple[int, int, int]] = []  # (va, end, fileoff)
        self.kernel_exec: list[ExecRange] = []
        self.kext_exec: list[ExecRange] = []
        self.syms: dict[str, int] = {}
        self.addr_syms: dict[int, list[str]] = {}
        self.func_starts: set[int] = set()

        top_cmds = _load_commands(kc, 0)
        for cmd, pos, _ in top_cmds:
            if cmd == LC_SEGMENT_64:
                _, vmaddr, _, fileoff, filesize = struct.unpack_from("<16s4Q", kc, pos + 8)
                if filesize > 0:
                    if fileoff + filesize > len(kc):
                        raise ValueError("segment exceeds image size")
                    self.all_maps.append((vmaddr, vmaddr + filesize, fileoff))

        if filetype == MH_FILESET:
            found_kernel = False
            for cmd, pos, size in top_cmds:
                if cmd != LC_FILESET_ENTRY:
                    continue
                if size < 32:
                    raise ValueError("truncated LC_FILESET_ENTRY")
                entry_va, entry_off, name_off = struct.unpack_from("<2QI", kc, pos + 8)
                if name_off >= size:
                    raise ValueError("invalid LC_FILESET_ENTRY name offset")
                bundle = bytes(kc[pos + name_off : pos + size]).split(b"\0", 1)[0].decode("latin1")
                if bundle == "com.apple.kernel":
                    found_kernel = True
                    self._parse_subimage(entry_off, entry_va, is_kernel=True)
                else:
                    self._parse_subimage(entry_off, entry_va, is_kernel=False)
            if not found_kernel:
                raise ValueError("MH_FILESET has no com.apple.kernel entry")
            # H1: top-level LC_SYMTAB fallback for filesets carrying merged kernel symbols at the root header.
            self._parse_top_symtab_fallback(top_cmds)
        elif filetype == MH_EXECUTE:
            self._parse_subimage(0, None, is_kernel=True)
        else:
            raise ValueError(f"unsupported Mach-O filetype {filetype:#x}")

        if not self.kernel_exec:
            raise ValueError("no kernel executable ranges found")
        self.kernel_exec = self._merge_ranges(self.kernel_exec)
        self.kext_exec = self._merge_ranges(self.kext_exec)

    @staticmethod
    def _merge_ranges(ranges: list[ExecRange]) -> list[ExecRange]:
        ordered = sorted(ranges, key=lambda r: r.va)
        merged: list[ExecRange] = []
        for r in ordered:
            lo = (r.va + 3) & ~3
            hi = r.end & ~3
            if hi <= lo:
                continue
            fo = r.fileoff + (lo - r.va)
            if merged and merged[-1].end == lo and merged[-1].fileoff + (merged[-1].end - merged[-1].va) == fo:
                prev = merged[-1]
                merged[-1] = ExecRange(prev.va, hi, prev.fileoff)
            else:
                merged.append(ExecRange(lo, hi, fo))
        return merged

    def _parse_subimage(self, hdr_off: int, default_base_va: int | None, *, is_kernel: bool) -> None:
        kc = self.kc
        cmds = _load_commands(kc, hdr_off)
        text_base_va = default_base_va
        for cmd, pos, _ in cmds:
            if cmd == LC_SEGMENT_64:
                seg_raw, vmaddr, _, fileoff, filesize, _, initprot, nsects, _ = struct.unpack_from(
                    "<16s4Q2i2I", kc, pos + 8
                )
                segname = seg_raw.split(b"\0", 1)[0].decode("latin1")
                if filesize > 0:
                    if fileoff + filesize > len(kc):
                        raise ValueError(f"segment {segname} exceeds image size")
                    self.all_maps.append((vmaddr, vmaddr + filesize, fileoff))
                    if text_base_va is None and segname != "__PAGEZERO":
                        text_base_va = vmaddr

                insn_sects: list[ExecRange] = []
                for k in range(nsects):
                    sp = pos + 72 + 80 * k
                    addr, sz, soff, _, _, _, sflags = struct.unpack_from("<2Q5I", kc, sp + 32)
                    if sz > 0 and (sflags & S_ATTR_INSTRUCTIONS):
                        if soff + sz > len(kc):
                            raise ValueError("instruction section exceeds image size")
                        insn_sects.append(ExecRange(addr, addr + sz, soff))

                chosen: list[ExecRange] = []
                if insn_sects:
                    chosen = insn_sects
                elif (initprot & VM_PROT_EXECUTE) and filesize > 0:
                    chosen = [ExecRange(vmaddr, vmaddr + filesize, fileoff)]

                if is_kernel:
                    self.kernel_exec.extend(chosen)
                else:
                    for rng in chosen:
                        self.kext_exec.extend(
                            _clip_out(rng.va, rng.end, rng.fileoff, FAIRPLAY_INJECT_LO, FAIRPLAY_INJECT_HI)
                        )

        if not is_kernel:
            return

        for cmd, pos, _ in cmds:
            if cmd == LC_SYMTAB:
                symoff, nsyms, stroff, strsize = struct.unpack_from("<4I", kc, pos + 8)
                if symoff + nsyms * 16 > len(kc) or stroff + strsize > len(kc):
                    raise ValueError("LC_SYMTAB exceeds image size")
                strtab = memoryview(kc)[stroff : stroff + strsize]
                for i in range(nsyms):
                    n_strx, n_type, _, _, n_val = struct.unpack_from("<IBBHQ", kc, symoff + i * 16)
                    if (n_type & 0xE0) != 0 or (n_type & 0x0E) == 0 or n_val == 0 or n_strx >= strsize:
                        continue
                    raw_end = bytes(strtab[n_strx : min(strsize, n_strx + 256)]).find(b"\0")
                    if raw_end < 0:
                        end_idx = bytes(strtab[n_strx:]).find(b"\0")
                        name = bytes(strtab[n_strx : (n_strx + end_idx if end_idx >= 0 else strsize)]).decode("latin1")
                    else:
                        name = bytes(strtab[n_strx : n_strx + raw_end]).decode("latin1")
                    if name:
                        self.syms[name] = n_val
                        self.addr_syms.setdefault(n_val, []).append(name)
            elif cmd == LC_FUNCTION_STARTS and text_base_va is not None:
                dataoff, datasize = struct.unpack_from("<2I", kc, pos + 8)
                if dataoff + datasize > len(kc):
                    raise ValueError("LC_FUNCTION_STARTS exceeds image size")
                addr = text_base_va
                for delta in _uleb128_stream(memoryview(kc)[dataoff : dataoff + datasize]):
                    if delta == 0:
                        continue
                    addr += delta
                    if (addr & 3) == 0:
                        self.func_starts.add(addr)

    def _parse_top_symtab_fallback(self, top_cmds: list[tuple[int, int, int]]) -> None:
        kc = self.kc
        for cmd, pos, _ in top_cmds:
            if cmd != LC_SYMTAB:
                continue
            symoff, nsyms, stroff, strsize = struct.unpack_from("<4I", kc, pos + 8)
            if symoff + nsyms * 16 > len(kc) or stroff + strsize > len(kc):
                raise ValueError("top-level LC_SYMTAB exceeds image size")
            strtab = memoryview(kc)[stroff : stroff + strsize]
            for i in range(nsyms):
                n_strx, n_type, _, _, n_val = struct.unpack_from("<IBBHQ", kc, symoff + i * 16)
                if (n_type & 0xE0) != 0 or (n_type & 0x0E) == 0 or n_val == 0 or n_strx >= strsize:
                    continue
                if not any(r.va <= n_val < r.end for r in self.kernel_exec):
                    continue
                raw_end = bytes(strtab[n_strx : min(strsize, n_strx + 256)]).find(b"\0")
                if raw_end < 0:
                    end_idx = bytes(strtab[n_strx:]).find(b"\0")
                    name = bytes(strtab[n_strx : (n_strx + end_idx if end_idx >= 0 else strsize)]).decode("latin1")
                else:
                    name = bytes(strtab[n_strx : n_strx + raw_end]).decode("latin1")
                if name and name not in self.syms:
                    self.syms[name] = n_val
                    self.addr_syms.setdefault(n_val, []).append(name)

    def va_to_off(self, va: int) -> int | None:
        for lo, hi, fo in self.all_maps:
            if lo <= va < hi:
                return fo + (va - lo)
        return None

    def is_kernel_exec(self, va: int) -> bool:
        if va & 3:
            return False
        for rng in self.kernel_exec:
            if rng.va <= va < rng.end:
                return True
        return False

    def read_u32(self, va: int) -> int:
        for rng in self.kernel_exec:
            if rng.va <= va < rng.end:
                return struct.unpack_from("<I", self.kc, rng.fileoff + (va - rng.va))[0]
        off = self.va_to_off(va)
        if off is None or off + 4 > len(self.kc):
            raise ValueError(f"VA {va:#x} is unmapped")
        return struct.unpack_from("<I", self.kc, off)[0]

    def find_string_vas(self, needle: bytes) -> set[int]:
        raw = bytes(self.kc)
        vas: set[int] = set()
        pos = raw.find(needle)
        while pos >= 0:
            for lo, hi, fo in self.all_maps:
                if fo <= pos < fo + (hi - lo):
                    vas.add(lo + (pos - fo))
            pos = raw.find(needle, pos + 1)
        return vas


def _branch_target(pc: int, w: int) -> int | None:
    """Target VA of B or BL, else None."""
    if (w & 0x7C000000) == 0x14000000:
        return pc + _sext(w & 0x3FFFFFF, 26) * 4
    return None


def _cond_branch_target(pc: int, w: int) -> int | None:
    """Target VA of B.cond, CBZ/CBNZ, or TBZ/TBNZ, else None."""
    if (w & 0xFF000010) == 0x54000000 or (w & 0x7E000000) == 0x34000000:
        return pc + _sext((w >> 5) & 0x7FFFF, 19) * 4
    if (w & 0x7E000000) == 0x36000000:
        return pc + _sext((w >> 5) & 0x3FFF, 14) * 4
    return None


def _adrp_page(pc: int, w: int) -> int | None:
    if (w & 0x9F000000) != 0x90000000:
        return None
    imm = (((w >> 5) & 0x7FFFF) << 2) | ((w >> 29) & 3)
    return (pc & ~0xFFF) + (_sext(imm, 21) << 12)


def _is_ldadd32(w: int) -> bool:
    return (w & 0xFF20FC00) == 0xB8200000


def _is_ldadd8(w: int) -> bool:
    return (w & 0xFF20FC00) == 0x38200000


def _is_cas32(w: int) -> bool:
    return (w & 0xFFA07C00) == 0x88A07C00


def _is_cas16(w: int) -> bool:
    return (w & 0xFFA07C00) == 0x48A07C00


def _is_stxr32(w: int) -> bool:
    return (w & 0xFFE07C00) == 0x88007C00


def _is_stxr16(w: int) -> bool:
    return (w & 0xFFE07C00) == 0x48007C00


def _is_stxr8(w: int) -> bool:
    return (w & 0xFFE07C00) == 0x08007C00


def _is_any_atomic_mem(w: int) -> bool:
    return (
        _is_ldadd32(w)
        or _is_ldadd8(w)
        or _is_cas32(w)
        or _is_cas16(w)
        or _is_stxr32(w)
        or _is_stxr16(w)
        or _is_stxr8(w)
        or (w & 0x3F200C00) == 0x38200000
        or (w & 0x3F800000) == 0x08000000
    )


def _a1_rewrite_word(w: int, reg: int) -> int | None:
    """Rewrite a register constant of 0x02000000 to 0x01000000 for target register `reg`."""
    if w == (0x52A04000 | reg):  # MOVZ wReg, #0x200, LSL #16
        return 0x52A02000 | reg
    if w == (0xD2A04000 | reg):  # MOVZ xReg, #0x200, LSL #16
        return 0xD2A02000 | reg
    if w == (0x320703E0 | reg):  # ORR wReg, wzr, #0x02000000
        return 0x320803E0 | reg
    if w == (0xB26703E0 | reg):  # ORR xReg, xzr, #0x02000000
        return 0xB26803E0 | reg
    return None


def _is_a1_const_any_reg(w: int) -> int | None:
    """Return destination register if `w` loads constant 0x02000000, else None."""
    if (w & 0xFFFFFFE0) in (0x52A04000, 0xD2A04000, 0x320703E0, 0xB26703E0):
        return w & 0x1F
    return None


def _passthrough_src(w: int, dst_reg: int) -> int | None:
    """If `w` copies or zero-extends (UXTB/UXTH/AND 0xff/0xffff/MOV) into `dst_reg`, return its source reg."""
    if (w & 0x1F) != dst_reg or dst_reg == 31:
        return None
    if (w & 0xFFFFFC00) in (0x53001C00, 0x53003C00, 0x12001C00, 0x12003C00):  # UXTB, UXTH, AND #0xff/#0xffff
        return (w >> 5) & 0x1F
    if (w & 0x7FFFFC00) == 0x11000000:  # ADD Rd, Rn, #0 (MOV)
        return (w >> 5) & 0x1F
    if (w & 0x7FE0FFE0) == 0x2A0003E0:  # ORR Rd, WZR, Rm (MOV)
        return (w >> 16) & 0x1F
    return None


def _writes_gpr(w: int, reg: int) -> bool:
    """Conservative check whether `w` may overwrite general-purpose register `reg` (0..30)."""
    if reg == 31:
        return False
    # Branches, stores without writeback, TST/CMP/CMN, hints/barriers do not write Rd=bits[4:0].
    if (w & 0x7C000000) == 0x14000000 or (w & 0xFF000010) == 0x54000000:
        return False
    if (w & 0x7E000000) in (0x34000000, 0x36000000):
        return False
    if (w & 0xFFFFF01F) in (0xD503201F, 0xD503301F) or (w & 0xFE1F0000) == 0xD61F0000:
        return False
    if (w & 0xFC000000) == 0x94000000:  # BL clobbers caller-saved x0..x18, x30
        return reg <= 18 or reg == 30
    if (w & 0x7F80001F) in (0x7100001F, 0x6B00001F, 0x7200001F, 0x6A00001F):  # CMP/TST
        return False
    # Unsigned-offset STR/STRB/STRH and STLR/STLRB/STLRH
    if (w & 0x3FC00000) == 0x39000000 or (w & 0x3FFFFC00) == 0x089FFC00:
        return False
    if _is_ldadd32(w) or _is_ldadd8(w):
        return (w & 0x1F) == reg
    if _is_cas32(w) or _is_cas16(w):
        return ((w >> 16) & 0x1F) == reg
    if _is_stxr32(w) or _is_stxr16(w) or _is_stxr8(w):
        return ((w >> 16) & 0x1F) == reg
    return (w & 0x1F) == reg


def _partition_functions(view: _MachOView) -> tuple[list[Function], list[int]]:
    starts: set[int] = set()
    for rng in view.kernel_exec:
        starts.add(rng.va)
        words = struct.unpack_from(f"<{(rng.end - rng.va) // 4}I", view.kc, rng.fileoff)
        for i, w in enumerate(words):
            pc = rng.va + i * 4
            if (w & 0xFC000000) == 0x94000000:  # BL target
                tgt = _branch_target(pc, w)
                if tgt is not None and view.is_kernel_exec(tgt):
                    starts.add(tgt)
            elif w == PACIBSP:
                if i > 0 and words[i - 1] in (BTI_C, BTI_JC):
                    starts.add(pc - 4)
                else:
                    starts.add(pc)
            elif w in (BTI_C, BTI_JC):
                starts.add(pc)
    for va in view.syms.values():
        if view.is_kernel_exec(va):
            starts.add(va)
    for va in view.func_starts:
        if view.is_kernel_exec(va):
            starts.add(va)

    # Collapse a split between BTI c/jc and an immediately following PACIBSP.
    cleaned: set[int] = set(starts)
    for va in list(starts):
        if (va + 4) in cleaned and view.is_kernel_exec(va) and view.read_u32(va) in (BTI_C, BTI_JC):
            if view.is_kernel_exec(va + 4) and view.read_u32(va + 4) == PACIBSP:
                cleaned.discard(va + 4)

    funcs: list[Function] = []
    for rng in view.kernel_exec:
        in_rng = sorted(va for va in cleaned if rng.va <= va < rng.end)
        if not in_rng or in_rng[0] != rng.va:
            in_rng.insert(0, rng.va)
        for a, b in zip(in_rng, in_rng[1:] + [rng.end]):
            funcs.append(Function(a, b, rng.fileoff + (a - rng.va)))
    funcs.sort(key=lambda f: f.start)
    return funcs, [f.start for f in funcs]


def _func_at(funcs: list[Function], starts: list[int], va: int) -> Function | None:
    idx = bisect.bisect_right(starts, va) - 1
    if 0 <= idx < len(funcs) and funcs[idx].start <= va < funcs[idx].end:
        return funcs[idx]
    return None


def _func_words(kc: bytes | bytearray, fn: Function) -> tuple[int, ...]:
    n = (fn.end - fn.start) // 4
    return struct.unpack_from(f"<{n}I", kc, fn.fileoff)


def _outgoing_calls(kc: bytes | bytearray, fn: Function, funcs: list[Function], starts: list[int]) -> list[int]:
    """External function start VAs reached via BL or cross-function B from `fn`."""
    out: list[int] = []
    for i, w in enumerate(_func_words(kc, fn)):
        pc = fn.start + i * 4
        if (w & 0xFC000000) == 0x94000000:
            tgt = _branch_target(pc, w)
        elif (w & 0xFC000000) == 0x14000000:
            tgt = _branch_target(pc, w)
            if tgt is not None and fn.start <= tgt < fn.end:
                tgt = None
        else:
            tgt = None
        if tgt is not None:
            callee = _func_at(funcs, starts, tgt)
            if callee is not None and callee.start == tgt and callee.start != fn.start:
                if callee.start not in out:
                    out.append(callee.start)
    return out


def _has_ret(words: tuple[int, ...]) -> bool:
    return any(w in RET_WORDS for w in words)


def _has_spin_wait(fn: Function, words: tuple[int, ...]) -> bool:
    has_back_edge = False
    has_wait_or_load = False
    for i, w in enumerate(words):
        pc = fn.start + i * 4
        tgt = _branch_target(pc, w) if (w & 0xFC000000) == 0x14000000 else _cond_branch_target(pc, w)
        if tgt is not None and fn.start <= tgt <= pc:
            has_back_edge = True
        if w in (WFE, 0xD50320BF):  # WFE or SEVL
            has_wait_or_load = True
        elif (
            (w & 0x3FC00000) == 0x39400000  # LDRB/LDRH/LDR unsigned imm
            or (w & 0x3FFFFC00) == 0x08DFFC00  # LDARB/LDARH/LDAR
            or (w & 0x3FFF7C00) == 0x085F7C00  # LDXRB/LDAXRB/LDXRH/LDAXRH/LDXR/LDAXR
        ):
            has_wait_or_load = True
    return has_back_edge and has_wait_or_load


def _resolve_has_lock_pv(view: _MachOView, funcs: list[Function], starts: list[int]) -> int | None:
    if "_has_lock_pv" in view.syms:
        return view.syms["_has_lock_pv"]
    if not view.is_kernel_exec(VMA2_HAS_LOCK_PV_STORE_VA):
        return None
    store_w = view.read_u32(VMA2_HAS_LOCK_PV_STORE_VA)
    if (store_w & 0xFFC00000) != 0x39000000:  # STRB Wt, [Xn, #imm12]
        return None
    rn = (store_w >> 5) & 0x1F
    off12 = (store_w >> 10) & 0xFFF
    fn = _func_at(funcs, starts, VMA2_HAS_LOCK_PV_STORE_VA)
    if fn is None:
        return None
    words = _func_words(view.kc, fn)
    idx = (VMA2_HAS_LOCK_PV_STORE_VA - fn.start) // 4
    for back in range(idx - 1, max(-1, idx - 20), -1):
        w = words[back]
        page = _adrp_page(fn.start + back * 4, w)
        if page is not None and (w & 0x1F) == rn:
            return page + off12
        if _writes_gpr(w, rn):
            break
    return None


def _fn_references_va(kc: bytes | bytearray, fn: Function, target_va: int) -> bool:
    target_page = target_va & ~0xFFF
    target_lo = target_va & 0xFFF
    words = _func_words(kc, fn)
    reg_page: dict[int, int] = {}
    for i, w in enumerate(words):
        pc = fn.start + i * 4
        page = _adrp_page(pc, w)
        if page is not None:
            reg_page[w & 0x1F] = page
            continue
        if (w & 0xFFC00000) == 0x91000000:  # ADD Xd, Xn, #imm12
            rn, rd, imm = (w >> 5) & 0x1F, w & 0x1F, (w >> 10) & 0xFFF
            if reg_page.get(rn) == target_page and imm == target_lo:
                return True
            if rd in reg_page:
                del reg_page[rd]
        elif (w & 0x3B000000) == 0x39000000:  # LDR/STR unsigned imm
            scale = w >> 30
            rn, imm = (w >> 5) & 0x1F, ((w >> 10) & 0xFFF) << scale
            if reg_page.get(rn) == target_page and imm == target_lo:
                return True
            rt = w & 0x1F
            if (w & 0x00400000) and rt in reg_page:
                del reg_page[rt]
    return False


def _has_adjacent_byte_compare(words: tuple[int, ...]) -> bool:
    """True if `words` compares two adjacent ticket bytes (bytes 2 vs 3 of word, or 0 vs 1 of halfword)."""
    has_shift8 = False
    has_ubfx_17 = False
    has_lsr_25 = False
    has_ubfx_16 = False
    has_lsr_24 = False
    has_ubfx_1 = False
    has_ubfx_9 = False
    ldrb_offs: set[tuple[int, int]] = set()
    for w in words:
        # EOR/CMP/SUBS with LSR #8 or LSL #8 (bytes k and k+1)
        if (w & 0x7FE0FC00) in (0x4A002000, 0x4A402000, 0x6B002000, 0x6B402000):
            has_shift8 = True
        if (w & 0xFFFFFC00) in (0x53083C00, 0x53087C00, 0x53093C00, 0x53097C00):
            has_ubfx_9 = True
        if (w & 0xFFFFFC00) == 0x53011C00:
            has_ubfx_1 = True
        if (w & 0xFFFFFC00) == 0x53115C00:
            has_ubfx_17 = True
        if (w & 0xFFFFFC00) == 0x53197C00:
            has_lsr_25 = True
        if (w & 0xFFFFFC00) == 0x53105C00:
            has_ubfx_16 = True
        if (w & 0xFFFFFC00) == 0x53187C00:
            has_lsr_24 = True
        if (w & 0xFFC00000) == 0x39400000:  # LDRB Wt, [Xn, #off]
            ldrb_offs.add(((w >> 5) & 0x1F, (w >> 10) & 0xFFF))
    if has_shift8 or (has_ubfx_17 and has_lsr_25) or (has_ubfx_16 and has_lsr_24) or (has_ubfx_1 and has_ubfx_9):
        return True
    if has_ubfx_9 and any((w & 0xFFFFFC00) == 0x53001C00 for w in words):  # UXTB + LSR/UBFX #8/#9
        return True
    return any((rn, off + 1) in ldrb_offs for rn, off in ldrb_offs)


def _is_wait_only_function(words: tuple[int, ...]) -> bool:
    """True for hw_lck_ticket_wait(lck, ticket, ...): no atomic memory op, extracts byte 3 of w1."""
    if any(_is_any_atomic_mem(w) for w in words):
        return False
    # Extracts nticket from 2nd arg w1: LSR wRd, w1, #24 (0x53187C20) or #25 (0x53197C20) or BFXIL/UBFX from w1
    for w in words:
        if (w & 0xFFFFFE00) in (0x53187C00, 0x53197C00) and ((w >> 5) & 0x1F) == 1:
            return True
    return False


def _a5_single_rewrite(w: int) -> int | None:
    """Rewrite a single-word 7-bit ~1 ticket mask to full 8-bit, or None."""
    if (w & 0xFFFFFC00) == 0x721F1800:  # TST wRn, #0xfe / ANDS wRd, wRn, #0xfe
        return 0x72001C00 | (w & 0x3FF)
    if (w & 0xFFFFFC00) == 0x72171800:  # TST wRn, #0xfe00 / ANDS wRd, wRn, #0xfe00
        return 0x72181C00 | (w & 0x3FF)
    if (w & 0xFFFFFC00) == 0x720F1800:  # TST wRn, #0xfe0000 / ANDS wRd, wRn, #0xfe0000
        return 0x72101C00 | (w & 0x3FF)
    if (w & 0xFFFFFC00) == 0x121F1800 and (w & 0x1F) != 31:  # AND wRd, wRn, #0xfe -> #0xff
        return 0x12001C00 | (w & 0x3FF)
    if (w & 0xFFFFFC00) == 0x12171800 and (w & 0x1F) != 31:  # AND wRd, wRn, #0xfe00 -> #0xff00
        return 0x12181C00 | (w & 0x3FF)
    if (w & 0xFFFFFC00) == 0x120F1800 and (w & 0x1F) != 31:  # AND wRd, wRn, #0xfe0000 -> #0xff0000
        return 0x12101C00 | (w & 0x3FF)
    if (w & 0xFFFFFC00) == 0x121F7800 and (w & 0x1F) != 31:  # AND wRd, wRn, #0xfffffffe -> MOV wRd, wRn
        rn, rd = (w >> 5) & 0x1F, w & 0x1F
        return 0x2A0003E0 | (rn << 16) | rd
    return None


def _analyze_ticket_locks(
    kc: bytes | bytearray,
) -> tuple[dict[int, tuple[int, int, str]], dict[str, int], dict[str, int]]:
    """Discover and validate all A1..A6 edits without mutating `kc`.

    Returns (edits_by_va, counts, anchor_vas) where edits_by_va[va] = (fileoff, new_word, category).
    """
    view = _MachOView(kc)
    funcs, starts = _partition_functions(view)
    fn_by_start = {f.start: f for f in funcs}

    # 1. Fail closed if any non-kernel fileset kext contains an inlined +0x02000000 atomic ticket site.
    for rng in view.kext_exec:
        words = struct.unpack_from(f"<{(rng.end - rng.va) // 4}I", kc, rng.fileoff)
        for i, w in enumerate(words):
            reg = _is_a1_const_any_reg(w)
            if reg is None:
                continue
            for j in range(i + 1, min(len(words), i + 12)):
                wj = words[j]
                if (_is_ldadd32(wj) and ((wj >> 16) & 0x1F) == reg) or (
                    (wj & 0xFFE0FC00) == 0x0B000000 and ((wj >> 16) & 0x1F) == reg
                ):
                    raise ValueError(f"unexpected inlined ticket-lock atomic site in kext at {rng.va + i * 4:#x}")
                if _writes_gpr(wj, reg):
                    break

    # 2. Require exported _lck_ticket_lock and _lck_ticket_unlock in com.apple.kernel LC_SYMTAB.
    for req_sym in ("_lck_ticket_lock", "_lck_ticket_unlock"):
        if req_sym not in view.syms or not view.is_kernel_exec(view.syms[req_sym]):
            raise ValueError(f"required kernel symbol {req_sym} missing or non-executable")

    lock_fn = _func_at(funcs, starts, view.syms["_lck_ticket_lock"])
    unlock_fn = _func_at(funcs, starts, view.syms["_lck_ticket_unlock"])
    if lock_fn is None or unlock_fn is None:
        raise ValueError("failed to resolve function intervals for _lck_ticket_lock / _lck_ticket_unlock")

    has_lock_pv_va = _resolve_has_lock_pv(view, funcs, starts)

    # 3. Resolve lck_ticket_contended and hw_lck_ticket_contended from _lck_ticket_lock (+ nopreempt).
    seed_lock_fns = [lock_fn]
    for opt_sym in ("_lck_ticket_lock_nopreempt", "_hw_lck_ticket_lock", "_hw_lck_ticket_lock_nopreempt"):
        if opt_sym in view.syms:
            f = _func_at(funcs, starts, view.syms[opt_sym])
            if f is not None and f not in seed_lock_fns:
                seed_lock_fns.append(f)

    hw_contended_candidates: set[int] = set()
    lck_contended_candidates: set[int] = set()
    for sfn in seed_lock_fns:
        for c1_va in _outgoing_calls(kc, sfn, funcs, starts):
            c1 = fn_by_start[c1_va]
            c1_words = _func_words(kc, c1)
            if _has_ret(c1_words) and _has_spin_wait(c1, c1_words):
                hw_contended_candidates.add(c1_va)
                continue
            c1_calls = _outgoing_calls(kc, c1, funcs, starts)
            # Wrapper lck_ticket_contended calls or tail-branches to hw_lck_ticket_contended.
            has_tail_b = any(
                (w & 0xFC000000) == 0x14000000
                and (tgt := _branch_target(c1.start + idx * 4, w)) is not None
                and not (c1.start <= tgt < c1.end)
                for idx, w in enumerate(c1_words)
            )
            if not (_has_ret(c1_words) or has_tail_b):
                continue
            for c2_va in c1_calls:
                c2 = fn_by_start[c2_va]
                c2_words = _func_words(kc, c2)
                if _has_ret(c2_words) and _has_spin_wait(c2, c2_words):
                    lck_contended_candidates.add(c1_va)
                    hw_contended_candidates.add(c2_va)

    if "_hw_lck_ticket_contended" in view.syms and view.is_kernel_exec(view.syms["_hw_lck_ticket_contended"]):
        sym_hw = _func_at(funcs, starts, view.syms["_hw_lck_ticket_contended"])
        if sym_hw is not None:
            if hw_contended_candidates and sym_hw.start not in hw_contended_candidates:
                raise ValueError("_hw_lck_ticket_contended symbol disagrees with _lck_ticket_lock call graph")
            hw_contended_candidates.add(sym_hw.start)
    if "_lck_ticket_contended" in view.syms and view.is_kernel_exec(view.syms["_lck_ticket_contended"]):
        sym_lck = _func_at(funcs, starts, view.syms["_lck_ticket_contended"])
        if sym_lck is not None:
            lck_contended_candidates.add(sym_lck.start)

    if len(hw_contended_candidates) != 1:
        raise ValueError(
            f"expected unique hw_lck_ticket_contended from _lck_ticket_lock, found "
            f"{[hex(v) for v in sorted(hw_contended_candidates)]}"
        )
    hw_contended_va = next(iter(hw_contended_candidates))
    lck_contended_candidates.discard(hw_contended_va)
    if len(lck_contended_candidates) > 1:
        raise ValueError(
            f"ambiguous lck_ticket_contended wrappers: {[hex(v) for v in sorted(lck_contended_candidates)]}"
        )
    lck_contended_va = next(iter(lck_contended_candidates), 0)
    contended_targets = {hw_contended_va} | ({lck_contended_va} if lck_contended_va else set())

    # Optional cross-check when timeout strings "cticket" and "nticket" exist in the Mach-O.
    cticket_strs = view.find_string_vas(b"cticket")
    nticket_strs = view.find_string_vas(b"nticket")
    if cticket_strs and nticket_strs:
        # Either timeout handler in __DATA_CONST policy or panic helper references both substrings.
        str_pages = {(v & ~0xFFF) for v in (cticket_strs | nticket_strs)}
        if not any(
            (_adrp_page(f.start + idx * 4, w) in str_pages)
            for f in funcs
            for idx, w in enumerate(_func_words(kc, f))
        ):
            raise ValueError("cticket/nticket diagnostic strings present but unreferenced in kernel code")

    # 4. Resolve hw_lck_ticket_unlock_kick_pv from _lck_ticket_unlock (+ nopreempt).
    seed_unlock_fns = [unlock_fn]
    for opt_sym in ("_lck_ticket_unlock_nopreempt", "_hw_lck_ticket_unlock", "_hw_lck_ticket_unlock_nopreempt"):
        if opt_sym in view.syms:
            f = _func_at(funcs, starts, view.syms[opt_sym])
            if f is not None and f not in seed_unlock_fns:
                seed_unlock_fns.append(f)

    lock_callees: set[int] = set()
    for sfn in seed_lock_fns:
        lock_callees.update(_outgoing_calls(kc, sfn, funcs, starts))

    kick_pv_candidates: set[int] = set()
    for ufn in seed_unlock_fns:
        uwords = _func_words(kc, ufn)
        ucalls = _outgoing_calls(kc, ufn, funcs, starts)
        has_pv_atomic = any(_is_ldadd8(w) or _is_stxr8(w) for w in uwords)
        for c_va in ucalls:
            cfn = fn_by_start[c_va]
            cwords = _func_words(kc, cfn)
            # Skip non-returning panic stubs; if unlock delegates to inner_pv helper containing LDADD*B, follow 1 hop.
            if not _has_ret(cwords):
                continue
            if not has_pv_atomic and any(_is_ldadd8(w) or _is_stxr8(w) for w in cwords):
                for c2_va in _outgoing_calls(kc, cfn, funcs, starts):
                    if _has_ret(_func_words(kc, fn_by_start[c2_va])):
                        kick_pv_candidates.add(c2_va)
            elif has_pv_atomic:
                # Filter out preemption-enable or dtrace helpers by preferring callees invoked after byte atomic add.
                kick_pv_candidates.add(c_va)

    if "_hw_lck_ticket_unlock_kick_pv" in view.syms and view.is_kernel_exec(view.syms["_hw_lck_ticket_unlock_kick_pv"]):
        sym_kick = _func_at(funcs, starts, view.syms["_hw_lck_ticket_unlock_kick_pv"])
        if sym_kick is not None:
            kick_pv_candidates = {sym_kick.start}
    else:
        # H3: Exclude helpers also called by _lck_ticket_lock* (e.g. _enable_preemption / dtrace probes).
        non_lock_cands = kick_pv_candidates - lock_callees
        if non_lock_cands:
            kick_pv_candidates = non_lock_cands
        if len(kick_pv_candidates) > 1:
            # Follow PVWAITFLAG==1 path: inline TBZ/B.EQ-skipped call or out-of-line TBNZ/B.NE cold block.
            pv_branch_hits: set[int] = set()
            for ufn in seed_unlock_fns:
                uwords = _func_words(kc, ufn)
                pv_idxs = [i for i, w in enumerate(uwords) if _is_ldadd8(w) or _is_stxr8(w)]
                for i in pv_idxs:
                    for j in range(i + 1, min(len(uwords), i + 12)):
                        wj = uwords[j]
                        j_pc = ufn.start + j * 4
                        is_bit0_tbnz = (wj & 0x7F000000) == 0x37000000 and (
                            (((wj >> 31) << 5) | ((wj >> 19) & 0x1F)) == 0
                        )
                        is_bit0_tbz = (wj & 0x7F000000) == 0x36000000 and (
                            (((wj >> 31) << 5) | ((wj >> 19) & 0x1F)) == 0
                        )
                        is_tst1 = j > 0 and (uwords[j - 1] & 0xFFFFFC1F) == 0x7200001F
                        if is_bit0_tbnz or (is_tst1 and (wj & 0xFF00001F) == 0x54000001):
                            tgt = _cond_branch_target(j_pc, wj)
                            if tgt is not None and ufn.start <= tgt < ufn.end:
                                b_idx = (tgt - ufn.start) // 4
                                for k in range(b_idx, min(len(uwords), b_idx + 12)):
                                    wk = uwords[k]
                                    if (wk & 0x7C000000) == 0x14000000:
                                        ctgt = _branch_target(ufn.start + k * 4, wk)
                                        if ctgt in kick_pv_candidates:
                                            pv_branch_hits.add(ctgt)
                                            break
                        elif is_bit0_tbz or (is_tst1 and (wj & 0xFF00001F) == 0x54000000):
                            tgt = _cond_branch_target(j_pc, wj)
                            if tgt is not None and j_pc < tgt <= ufn.end:
                                end_idx = min(len(uwords), (tgt - ufn.start) // 4)
                                for k in range(j + 1, end_idx):
                                    wk = uwords[k]
                                    if (wk & 0x7C000000) == 0x14000000:
                                        ctgt = _branch_target(ufn.start + k * 4, wk)
                                        if ctgt in kick_pv_candidates:
                                            pv_branch_hits.add(ctgt)
                                            break
            if pv_branch_hits:
                kick_pv_candidates = pv_branch_hits
            else:
                # Fallback: callee invoked immediately after LDADD*B / STLXRB (within 12 instructions).
                narrowed: set[int] = set()
                for ufn in seed_unlock_fns:
                    uwords = _func_words(kc, ufn)
                    pv_idxs = [i for i, w in enumerate(uwords) if _is_ldadd8(w) or _is_stxr8(w)]
                    for i in pv_idxs:
                        for j in range(i + 1, min(len(uwords), i + 12)):
                            w = uwords[j]
                            if (w & 0x7C000000) == 0x14000000:
                                tgt = _branch_target(ufn.start + j * 4, w)
                                if tgt in kick_pv_candidates:
                                    narrowed.add(tgt)
                                    break
                if narrowed:
                    kick_pv_candidates = narrowed

    if len(kick_pv_candidates) != 1:
        raise ValueError(
            f"expected unique hw_lck_ticket_unlock_kick_pv from _lck_ticket_unlock, found "
            f"{[hex(v) for v in sorted(kick_pv_candidates)]}"
        )
    kick_pv_va = next(iter(kick_pv_candidates))

    # Build call graph across all kernel functions.
    callees_of: dict[int, list[int]] = {}
    callers_of_contended: set[int] = set()
    callers_of_kick_pv: set[int] = set()
    ticket_sym_fns: set[int] = set()
    for sym_name, sym_va in view.syms.items():
        if "ticket" in sym_name:
            f = _func_at(funcs, starts, sym_va)
            if f is not None:
                ticket_sym_fns.add(f.start)

    for fn in funcs:
        calls = _outgoing_calls(kc, fn, funcs, starts)
        callees_of[fn.start] = calls
        if any(c in contended_targets for c in calls):
            callers_of_contended.add(fn.start)
        if kick_pv_va in calls:
            callers_of_kick_pv.add(fn.start)

    edits: dict[int, tuple[int, int, str]] = {}

    def record_edit(fn: Function, word_idx: int, new_word: int, cat: str) -> None:
        va = fn.start + word_idx * 4
        fo = fn.fileoff + word_idx * 4
        prev = edits.get(va)
        if prev is not None:
            if prev[1] != new_word:
                raise ValueError(f"conflicting ticket-lock edits at {va:#x}: {prev} vs ({new_word:#x}, {cat})")
            return
        edits[va] = (fo, new_word, cat)

    def is_confirmed_ticket_fn(fn: Function, words: tuple[int, ...]) -> bool:
        if fn.start in ticket_sym_fns or fn.start in contended_targets or fn.start == kick_pv_va:
            return True
        if fn.start in callers_of_contended or fn.start in callers_of_kick_pv:
            return True
        # hw_lck_ticket_reserve_orig_allow_invalid: tests lck_valid bit 8 via TBZ/TBNZ #8.
        for w in words:
            if (w & 0x7E000000) == 0x36000000:
                bit = ((w >> 31) << 5) | ((w >> 19) & 0x1F)
                if bit == 8:
                    return True
        return _has_adjacent_byte_compare(words)

    # ---- Pass A1: 32-bit nticket acquire / reserve stride (0x02000000 -> 0x01000000) ----
    fns_with_a1: set[int] = set()
    a1_anchor_indices: dict[int, list[int]] = {}
    for fn in funcs:
        words = _func_words(kc, fn)
        for i, w in enumerate(words):
            def_idx: int | None = None
            new_def: int | None = None
            if _is_ldadd32(w):
                rs = (w >> 16) & 0x1F
                for back in range(i - 1, -1, -1):
                    cand = _a1_rewrite_word(words[back], rs)
                    if cand is not None:
                        def_idx, new_def = back, cand
                        break
                    if _writes_gpr(words[back], rs):
                        break
            elif _is_cas32(w) or _is_stxr32(w):
                rt_new = w & 0x1F
                for back in range(i - 1, max(-1, i - 16), -1):
                    wb = words[back]
                    # ADD wRt_new, wOld, wRs (unshifted) where wRs holds 0x02000000
                    if (wb & 0xFFE0FC00) == 0x0B000000 and (wb & 0x1F) == rt_new:
                        rs = (wb >> 16) & 0x1F
                        for b2 in range(back - 1, -1, -1):
                            cand = _a1_rewrite_word(words[b2], rs)
                            if cand is not None:
                                def_idx, new_def = b2, cand
                                break
                            if _writes_gpr(words[b2], rs):
                                break
                        break
                    # ADD wRt_new, wOld, wRs, LSL #24 where wRs holds #2
                    if (wb & 0xFFE0FC00) == 0x0B006000 and (wb & 0x1F) == rt_new:
                        rs = (wb >> 16) & 0x1F
                        for b2 in range(back - 1, -1, -1):
                            if words[b2] == (0x52800040 | rs):
                                def_idx, new_def = b2, 0x52800020 | rs
                                break
                            if words[b2] == (0xD2800040 | rs):
                                def_idx, new_def = b2, 0xD2800020 | rs
                                break
                            if _writes_gpr(words[b2], rs):
                                break
                        break
                    if _writes_gpr(wb, rt_new):
                        break

            if def_idx is not None and new_def is not None:
                if not is_confirmed_ticket_fn(fn, words):
                    raise ValueError(
                        f"unclassified +0x02000000 32-bit atomic site at {fn.start + i * 4:#x} "
                        f"(const at {fn.start + def_idx * 4:#x})"
                    )
                record_edit(fn, def_idx, new_def, "A1")
                fns_with_a1.add(fn.start)
                a1_anchor_indices.setdefault(fn.start, []).append(i)

        # Also fail closed if a constant 0x02000000 feeds an unrecognized 32-bit atomic RMW in any function.
        for i, w in enumerate(words):
            reg = _is_a1_const_any_reg(w)
            if reg is None or (fn.start + i * 4) in edits:
                continue
            for j in range(i + 1, min(len(words), i + 12)):
                wj = words[j]
                if (_is_ldadd32(wj) and ((wj >> 16) & 0x1F) == reg) or (
                    (wj & 0x7F200C00) == 0x38200000 and ((wj >> 16) & 0x1F) == reg
                ):
                    raise ValueError(f"unhandled +0x02000000 atomic instruction at {fn.start + j * 4:#x}")
                if _writes_gpr(wj, reg):
                    break

    # ---- Pass A6: Neutralize hw_lck_ticket_contended post-spin unconditional (cticket & 1) CASAH/LDCLR clear ----
    fns_with_a6: set[int] = set()
    a6_excluded_cas16: set[tuple[int, int]] = set()
    for c_va in sorted(contended_targets):
        cfn = fn_by_start[c_va]
        cwords = _func_words(kc, cfn)
        # H4: match 16-bit CAS*H/ST*XRH, 32-bit CAS*/ST*XR, or LSE LDCLRB/LDCLRH/LDCLR.
        cas16_idxs = [
            i
            for i, w in enumerate(cwords)
            if _is_cas16(w)
            or _is_stxr16(w)
            or _is_cas32(w)
            or _is_stxr32(w)
            or (w & 0x3F20FC00) == 0x38201000
        ]
        if not cas16_idxs:
            if c_va == hw_contended_va:
                raise ValueError(f"hw_lck_ticket_contended at {c_va:#x} has no CAS/STXR/LDCLR PV clear")
            continue
        for cas_i in cas16_idxs:
            if _is_cas16(cwords[cas_i]) or _is_stxr16(cwords[cas_i]):
                a6_excluded_cas16.add((c_va, cas_i))
            cas_pc = cfn.start + cas_i * 4
            patched_guard = False
            for g_i, gw in enumerate(cwords):
                g_pc = cfn.start + g_i * 4
                # TBZ testing bit 0 or bit 16 and jumping forward over cas_pc
                if (gw & 0x7F000000) == 0x36000000:
                    bit = ((gw >> 31) << 5) | ((gw >> 19) & 0x1F)
                    tgt = _cond_branch_target(g_pc, gw)
                    if bit in (0, 16) and tgt is not None and g_pc < cas_pc < tgt <= cfn.end:
                        off_words = (tgt - g_pc) // 4
                        record_edit(cfn, g_i, 0x14000000 | (off_words & 0x3FFFFFF), "A6")
                        patched_guard = True
                        break
                # TBNZ testing bit 0 or bit 16 and jumping to cold block containing cas_pc
                elif (gw & 0x7F000000) == 0x37000000:
                    bit = ((gw >> 31) << 5) | ((gw >> 19) & 0x1F)
                    tgt = _cond_branch_target(g_pc, gw)
                    if bit in (0, 16) and tgt is not None and cfn.start <= tgt <= cas_pc <= tgt + 16 * 4:
                        if not (g_pc < cas_pc < g_pc + 16 and tgt > cas_pc):
                            record_edit(cfn, g_i, NOP, "A6")
                            patched_guard = True
                            break
                # TST #1 / #0x10000 + B.EQ (over cas_pc) or B.NE (to cold cas_pc)
                elif g_i > 0 and (cwords[g_i - 1] & 0xFFFFFC1F) in (0x7200001F, 0x7210001F):
                    if (gw & 0xFF00001F) == 0x54000000:  # B.EQ over cas_pc
                        tgt = _cond_branch_target(g_pc, gw)
                        if tgt is not None and g_pc < cas_pc < tgt <= cfn.end:
                            off_words = (tgt - g_pc) // 4
                            record_edit(cfn, g_i, 0x14000000 | (off_words & 0x3FFFFFF), "A6")
                            patched_guard = True
                            break
                    elif (gw & 0xFF00001F) == 0x54000001:  # B.NE to cold cas_pc
                        tgt = _cond_branch_target(g_pc, gw)
                        if tgt is not None and cfn.start <= tgt <= cas_pc <= tgt + 16 * 4:
                            record_edit(cfn, g_i, NOP, "A6")
                            patched_guard = True
                            break
            if not patched_guard:
                raise ValueError(
                    f"unrecognized PVWAITFLAG bit-0 guard for 16-bit CAS*H/ST*XRH at {cas_pc:#x} in {c_va:#x}"
                )
            fns_with_a6.add(c_va)

    # ---- Pass A2: 16-bit tcurnext trylock stride (+0x0200 / nticket += 2 -> +0x0100 / nticket += 1) ----
    try_sym_fns: set[int] = set()
    for sname in (
        "_lck_ticket_lock_try",
        "_lck_ticket_lock_try_nopreempt",
        "_hw_lck_ticket_lock_try",
        "_hw_lck_ticket_lock_try_nopreempt",
    ):
        if sname in view.syms:
            tf = _func_at(funcs, starts, view.syms[sname])
            if tf is not None:
                try_sym_fns.add(tf.start)

    fns_with_a2: set[int] = set()
    a2_anchor_indices: dict[int, list[int]] = {}
    for fn in funcs:
        words = _func_words(kc, fn)
        cas16_sites = [
            i for i, w in enumerate(words) if (_is_cas16(w) or _is_stxr16(w)) and (fn.start, i) not in a6_excluded_cas16
        ]
        if not cas16_sites:
            continue
        if fn.start not in try_sym_fns and fn.start not in ticket_sym_fns and not _has_adjacent_byte_compare(words):
            continue
        for cas_i in cas16_sites:
            rt_new = words[cas_i] & 0x1F
            patched_this = False
            for back in range(cas_i - 1, max(-1, cas_i - 24), -1):
                wb = words[back]
                # Direct halfword ADD wNew, wOld, #0x200 -> #0x100
                if (wb & 0xFFFFFC00) == 0x11080000 and (wb & 0x1F) == rt_new:
                    record_edit(fn, back, 0x11040000 | (wb & 0x3FF), "A2")
                    patched_this = True
                    break
                # ADD wNew, wOld, wTmp where wTmp = MOVZ #0x200
                if (wb & 0xFFE0FC00) == 0x0B000000 and (wb & 0x1F) == rt_new:
                    rs = (wb >> 16) & 0x1F
                    for b2 in range(back - 1, max(-1, back - 16), -1):
                        if words[b2] == (0x52804000 | rs):
                            record_edit(fn, b2, 0x52802000 | rs, "A2")
                            patched_this = True
                            break
                        ps = _passthrough_src(words[b2], rs)
                        if ps is not None:
                            rs = ps
                            continue
                        if _writes_gpr(words[b2], rs):
                            break
                    if patched_this:
                        break
                # Byte ADD wN, wN_old, #2 feeding BFI wNew, wN, #8, #8 or ORR/ADD wNew, wC, wN, LSL #8
                if (wb & 0x1F) == rt_new and (
                    (wb & 0xFFFFFC00) == 0x33181C00  # BFI wNew, wN, #8, #8
                    or (wb & 0xFFE0FC00) in (0x2A002000, 0x0B002000)  # ORR/ADD ..., LSL #8
                ):
                    src_reg = ((wb >> 5) & 0x1F) if (wb & 0xFFFFFC00) == 0x33181C00 else ((wb >> 16) & 0x1F)
                    for b2 in range(back - 1, max(-1, back - 18), -1):
                        wb2 = words[b2]
                        if (wb2 & 0xFFFFFC00) == 0x11000800 and (wb2 & 0x1F) == src_reg:
                            record_edit(fn, b2, 0x11000400 | (wb2 & 0x3FF), "A2")
                            patched_this = True
                            break
                        ps = _passthrough_src(wb2, src_reg)
                        if ps is not None:
                            src_reg = ps
                            continue
                        if _writes_gpr(wb2, src_reg):
                            break
                    if patched_this:
                        break
                ps_top = _passthrough_src(wb, rt_new)
                if ps_top is not None:
                    rt_new = ps_top
                    continue
                if _writes_gpr(wb, rt_new):
                    break
            if not patched_this:
                raise ValueError(f"unrecognized trylock +2 stride before 16-bit atomic at {fn.start + cas_i * 4:#x}")
            fns_with_a2.add(fn.start)
            a2_anchor_indices.setdefault(fn.start, []).append(cas_i)

    for tf_va in try_sym_fns:
        if tf_va not in fns_with_a2 and not any(c in fns_with_a2 for c in callees_of.get(tf_va, ())):
            raise ValueError(f"trylock symbol function at {tf_va:#x} had no matched A2 patch")

    # ---- Pass A3: 8-bit cticket unlock stride (+2 -> +1) ----
    unlock_target_fns: set[int] = set(callers_of_kick_pv)
    for sname, sva in view.syms.items():
        if ("ticket_unlock" in sname) and sname != "_hw_lck_ticket_unlock_kick_pv":
            uf = _func_at(funcs, starts, sva)
            if uf is not None:
                unlock_target_fns.add(uf.start)

    fns_with_a3: set[int] = set()
    a3_anchor_indices: dict[int, list[int]] = {}
    for fn_va in sorted(unlock_target_fns):
        fn = fn_by_start[fn_va]
        words = _func_words(kc, fn)
        patched_fast = False
        patched_pv = False
        for i, w in enumerate(words):
            # Fast path: STLRB wRt, [xPtr] or STRB wRt, [xBase, #2 / #10 / #0]
            is_stlrb = (w & 0xFFFFFC00) == 0x089FFC00
            is_strb_ticket = (w & 0xFFFFFC00) in (0x39000800, 0x39002800, 0x39000000)
            if is_stlrb or is_strb_ticket:
                rt = w & 0x1F
                if rt == 31:
                    continue
                for back in range(i - 1, max(-1, i - 12), -1):
                    wb = words[back]
                    if (wb & 0xFFFFFC00) == 0x11000800 and (wb & 0x1F) == rt:
                        rn_src = (wb >> 5) & 0x1F
                        has_ldrb = False
                        for b2 in range(back - 1, max(-1, back - 10), -1):
                            if (words[b2] & 0xFFC00000) == 0x39400000 and (words[b2] & 0x1F) == rn_src:
                                has_ldrb = True
                                break
                            ps2 = _passthrough_src(words[b2], rn_src)
                            if ps2 is not None:
                                rn_src = ps2
                                continue
                            if _writes_gpr(words[b2], rn_src):
                                break
                        if has_ldrb:
                            record_edit(fn, back, 0x11000400 | (wb & 0x3FF), "A3")
                            patched_fast = True
                            a3_anchor_indices.setdefault(fn.start, []).append(i)
                        break
                    ps = _passthrough_src(wb, rt)
                    if ps is not None:
                        rt = ps
                        continue
                    if _writes_gpr(wb, rt):
                        break
            # PV cold path: LDADD*B wRs, wRt, [xPtr] with wRs = MOVZ #2
            elif _is_ldadd8(w):
                rs = (w >> 16) & 0x1F
                for back in range(i - 1, max(-1, i - 10), -1):
                    if words[back] == (0x52800040 | rs):
                        record_edit(fn, back, 0x52800020 | rs, "A3")
                        patched_pv = True
                        a3_anchor_indices.setdefault(fn.start, []).append(i)
                        break
                    if _writes_gpr(words[back], rs):
                        break
            # PV cold path alternative: LL/SC LDAXRB + ADD #2 + STLXRB
            elif _is_stxr8(w):
                rt = w & 0x1F
                for back in range(i - 1, max(-1, i - 10), -1):
                    wb = words[back]
                    if (wb & 0xFFFFFC00) == 0x11000800 and (wb & 0x1F) == rt:
                        record_edit(fn, back, 0x11000400 | (wb & 0x3FF), "A3")
                        patched_pv = True
                        a3_anchor_indices.setdefault(fn.start, []).append(i)
                        break
                    if _writes_gpr(wb, rt):
                        break

        has_ldadd8_site = any(_is_ldadd8(w) or _is_stxr8(w) for w in words)
        has_fast_ticket_store = any(
            ((w & 0xFFFFFC00) == 0x089FFC00 and (w & 0x1F) != 31)
            or ((w & 0xFFFFFC00) in (0x39000800, 0x39002800) and (w & 0x1F) != 31)
            for w in words
        )
        if has_ldadd8_site and not patched_pv:
            raise ValueError(f"unlock function at {fn.start:#x} has unpatched PV byte-atomic stride")
        if has_fast_ticket_store and not patched_fast:
            raise ValueError(f"unlock function at {fn.start:#x} has unpatched fast-path byte-store stride")
        if patched_fast or patched_pv:
            fns_with_a3.add(fn.start)

    # ---- Pass A4: hw_lck_ticket_init_locked / lck_ticket_init_locked (0x02000144 -> 0x01000144) ----
    for fn in funcs:
        words = _func_words(kc, fn)
        is_init_sym = any(
            "ticket_init" in s for va in range(fn.start, fn.end, 4) for s in view.addr_syms.get(va, ())
        )
        refs_pv = has_lock_pv_va is not None and _fn_references_va(kc, fn, has_lock_pv_va)
        builds_ticket_type = any(
            (w & 0xFFFFFFE0) in (0x52802880, 0x52800880, 0x52806880)  # MOVZ #0x144, #0x44, #0x344
            for w in words
        )
        if not (is_init_sym or (refs_pv and builds_ticket_type)):
            continue
        for i, w in enumerate(words):
            if (fn.start + i * 4) in edits:
                continue
            if (w & 0xFFFFFFE0) == 0x72A04000:  # MOVK wRd, #0x200, LSL #16
                record_edit(fn, i, 0x72A02000 | (w & 0x1F), "A4")
            elif (w & 0xFFFFFFE0) == 0xF2A04000:  # MOVK xRd, #0x200, LSL #16
                record_edit(fn, i, 0xF2A02000 | (w & 0x1F), "A4")
            elif (w & 0xFFFFFC00) == 0x32070000 and (w & 0x3E0) != 0x3E0:  # ORR wRd, wRn, #0x02000000
                record_edit(fn, i, 0x32080000 | (w & 0x3FF), "A4")
            elif (w & 0xFFFFFC00) == 0xB2670000 and (w & 0x3E0) != 0x3E0:  # ORR xRd, xRn, #0x02000000
                record_edit(fn, i, 0xB2680000 | (w & 0x3FF), "A4")
            elif (w & 0xFFFFFFE0) == 0x52A04000:  # MOVZ wRd, #0x200, LSL #16 feeding ORR/ADD + STR
                record_edit(fn, i, 0x52A02000 | (w & 0x1F), "A4")

    # ---- Pass A5: equal_tickets / ticket_count 7-bit mask removal (~1 -> full 8-bit) ----
    contended_has_a5 = False
    for fn in funcs:
        words = _func_words(kc, fn)
        dedicated_ticket_fn = (
            fn.start in ticket_sym_fns
            or fn.start in contended_targets
            or fn.start == kick_pv_va
            or (fn.start in callers_of_contended and _is_wait_only_function(words))
        )
        local_anchors = (
            a1_anchor_indices.get(fn.start, [])
            + a2_anchor_indices.get(fn.start, [])
            + a3_anchor_indices.get(fn.start, [])
        )
        has_adj_cmp = _has_adjacent_byte_compare(words)
        if not (dedicated_ticket_fn or local_anchors or has_adj_cmp):
            continue

        def in_a5_scope(idx: int) -> bool:
            if dedicated_ticket_fn:
                return True
            if any(a - 6 <= idx <= a + 16 for a in local_anchors):
                return True
            if has_adj_cmp:
                lo, hi = max(0, idx - 10), min(len(words), idx + 11)
                return _has_adjacent_byte_compare(words[lo:hi])
            return False

        # 5a. Single-instruction TST/ANDS/AND #0xfe, #0xfe00, #0xfe0000, #0xfffffffe
        for i, w in enumerate(words):
            if (fn.start + i * 4) in edits or not in_a5_scope(i):
                continue
            rewritten = _a5_single_rewrite(w)
            if rewritten is not None:
                record_edit(fn, i, rewritten, "A5")
                if fn.start == hw_contended_va:
                    contended_has_a5 = True

        # 5b. Paired 7-bit UBFX/LSR extracts on 32-bit lck_value or 16-bit tcurnext (H5: whole fn if dedicated)
        for i, w1 in enumerate(words):
            if (fn.start + i * 4) in edits or not in_a5_scope(i):
                continue
            search_range = range(len(words)) if dedicated_ticket_fn else range(max(0, i - 6), min(len(words), i + 7))
            # 32-bit lck_value: UBFX wA, wSrc, #17, #7 + LSR wB, wSrc2, #25
            if (w1 & 0xFFFFFC00) == 0x53115C00:
                for j in search_range:
                    if j != i and (fn.start + j * 4) not in edits and (words[j] & 0xFFFFFC00) == 0x53197C00:
                        record_edit(fn, i, 0x53105C00 | (w1 & 0x3FF), "A5")
                        record_edit(fn, j, 0x53187C00 | (words[j] & 0x3FF), "A5")
                        if fn.start == hw_contended_va:
                            contended_has_a5 = True
                        break
            # 16-bit tcurnext / byte pair: UBFX wA, wSrc, #1, #7 + (UBFX #9,#7 | LSR #9 | UBFX #1,#7 | LSR #1)
            elif (w1 & 0xFFFFFC00) == 0x53011C00:
                paired = False
                for j in search_range:
                    if j == i or (fn.start + j * 4) in edits:
                        continue
                    wj = words[j]
                    if (wj & 0xFFFFFC00) == 0x53093C00:
                        record_edit(fn, i, 0x53001C00 | (w1 & 0x3FF), "A5")
                        record_edit(fn, j, 0x53083C00 | (wj & 0x3FF), "A5")
                        paired = True
                        break
                    if (wj & 0xFFFFFC00) == 0x53097C00:
                        record_edit(fn, i, 0x53001C00 | (w1 & 0x3FF), "A5")
                        record_edit(fn, j, 0x53087C00 | (wj & 0x3FF), "A5")
                        paired = True
                        break
                    if (wj & 0xFFFFFC00) == 0x53011C00 and (wj & 0x1F) != (w1 & 0x1F):
                        record_edit(fn, i, 0x53001C00 | (w1 & 0x3FF), "A5")
                        record_edit(fn, j, 0x53001C00 | (wj & 0x3FF), "A5")
                        paired = True
                        break
                    if dedicated_ticket_fn and (wj & 0xFFFFFC00) == 0x53017C00:
                        rn_j, rd_j = (wj >> 5) & 0x1F, wj & 0x1F
                        record_edit(fn, i, 0x53001C00 | (w1 & 0x3FF), "A5")
                        record_edit(fn, j, 0x2A0003E0 | (rn_j << 16) | rd_j, "A5")
                        paired = True
                        break
                if paired and fn.start == hw_contended_va:
                    contended_has_a5 = True
            elif dedicated_ticket_fn and (w1 & 0xFFFFFC00) == 0x53017C00:
                for j in search_range:
                    if j == i or (fn.start + j * 4) in edits:
                        continue
                    wj = words[j]
                    if (wj & 0xFFFFFC00) == 0x53017C00 and (wj & 0x1F) != (w1 & 0x1F):
                        rn_i, rd_i = (w1 >> 5) & 0x1F, w1 & 0x1F
                        rn_j, rd_j = (wj >> 5) & 0x1F, wj & 0x1F
                        record_edit(fn, i, 0x2A0003E0 | (rn_i << 16) | rd_i, "A5")
                        record_edit(fn, j, 0x2A0003E0 | (rn_j << 16) | rd_j, "A5")
                        if fn.start == hw_contended_va:
                            contended_has_a5 = True
                        break

    # ---- Final Fail-Closed Completeness Invariants ----
    if hw_contended_va not in fns_with_a6:
        raise ValueError(f"hw_lck_ticket_contended at {hw_contended_va:#x} missing A6 neutralization")
    if not contended_has_a5:
        # Allow hw_lck_ticket_contended if it already used exact 8-bit comparison on spin wait (not expected on vma2)
        cwords = _func_words(kc, fn_by_start[hw_contended_va])
        if any((w & 0xFFFFFC00) in (0x721F1800, 0x72171800, 0x720F1800, 0x121F1800, 0x53115C00, 0x53011C00) for w in cwords):
            raise ValueError(f"hw_lck_ticket_contended at {hw_contended_va:#x} has unpatched 7-bit mask")

    def reaches_a1(fn_va: int, depth: int = 2) -> bool:
        if fn_va in fns_with_a1:
            return True
        if depth <= 0:
            return False
        return any(reaches_a1(c, depth - 1) for c in callees_of.get(fn_va, ()) if c not in contended_targets)

    for caller_va in sorted(callers_of_contended):
        if caller_va == lck_contended_va:
            continue
        cwords = _func_words(kc, fn_by_start[caller_va])
        if any(s == "_hw_lck_ticket_wait" for s in view.addr_syms.get(caller_va, ())):
            continue
        if _is_wait_only_function(cwords):
            continue
        if not reaches_a1(caller_va, depth=2):
            raise ValueError(f"contended-path caller at {caller_va:#x} lacks a matched A1 acquire stride")

    for caller_va in sorted(callers_of_kick_pv):
        if caller_va not in fns_with_a3 and not any(c in fns_with_a3 for c in callees_of.get(caller_va, ())):
            raise ValueError(f"kick_pv caller at {caller_va:#x} lacks a matched A3 unlock stride")

    counts = {"A1": 0, "A2": 0, "A3": 0, "A4": 0, "A5": 0, "A6": 0}
    for _, _, cat in edits.values():
        counts[cat] += 1
    counts["total"] = len(edits)

    anchors = {
        "lck_ticket_lock": lock_fn.start,
        "lck_ticket_unlock": unlock_fn.start,
        "hw_lck_ticket_contended": hw_contended_va,
        "lck_ticket_contended": lck_contended_va,
        "hw_lck_ticket_unlock_kick_pv": kick_pv_va,
        "has_lock_pv": has_lock_pv_va or 0,
    }
    return edits, counts, anchors


def patch_ticket_locks(kc: bytearray) -> dict[str, int]:
    """Validate and patch `kc` in place from 7-bit stride-2 to 8-bit stride-1 ticket locks.

    Mutates `kc` only after all discovery and fail-closed completeness invariants pass.
    """
    if not isinstance(kc, bytearray):
        raise TypeError("patch_ticket_locks expects a mutable bytearray")
    edits, counts, _ = _analyze_ticket_locks(kc)
    for va in sorted(edits):
        fo, new_word, _ = edits[va]
        struct.pack_into("<I", kc, fo, new_word)
    return counts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("kernelcache", nargs="?", type=Path, help="input vma2 kernelcache Mach-O")
    ap.add_argument("--in", dest="in_path", type=Path, help="input vma2 kernelcache Mach-O")
    ap.add_argument("--out", dest="out_path", type=Path, help="write patched kernelcache to this path")
    ap.add_argument("--verify", action="store_true", help="verify discovery and invariants without writing output")
    ap.add_argument("--json", action="store_true", help="emit JSON report of anchors and A1..A6 counts")
    args = ap.parse_args(argv)

    src = args.in_path or args.kernelcache
    if src is None:
        ap.error("an input kernelcache path is required")
    if args.verify and args.out_path is not None:
        ap.error("--verify cannot be combined with --out")

    raw = src.read_bytes()
    edits, counts, anchors = _analyze_ticket_locks(raw)

    if not args.verify and args.out_path is not None:
        buf = bytearray(raw)
        for va in sorted(edits):
            fo, new_word, _ = edits[va]
            struct.pack_into("<I", buf, fo, new_word)
        args.out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = args.out_path.with_name(args.out_path.name + ".tmp")
        tmp.write_bytes(buf)
        tmp.replace(args.out_path)

    if args.json:
        report = {
            "anchors": {k: hex(v) for k, v in anchors.items()},
            "counts": counts,
            "verified_only": bool(args.verify or args.out_path is None),
        }
        print(json.dumps(report, sort_keys=True))
    else:
        parts = " ".join(f"{k}={counts[k]}" for k in ("A1", "A2", "A3", "A4", "A5", "A6", "total"))
        print(f"[TICKET] {src}: {parts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
