# SPDX-License-Identifier: MIT
"""Convert the 26B131 vma2 kernelcache from PV to non-PV ticket locks for 128 CPUs (docs/KERNEL.md, "Past 64").

The kernel is built with CONFIG_PV_TICKET: tickets count waiters in 7 bits and use increment 2, so only 127 CPUs
fit. Non-PV ticket locks use increment 1 and compare the whole byte, allowing 255 CPUs. Every site is checked
against the original instruction before it changes.
"""
from xnu_cpus import _word, replace

TICKET_PATCHES = (
    # INC_WORD movz: PV increment 2 -> non-PV 1
    (0xFFFFFE0009ED592C, 0x52A04009, 0x52A02009),  # hw_lck_ticket_reserve_orig_allow_invalid (asm): INC_WORD movz; increment 2->1
    (0xFFFFFE0009F45DCC, 0x52A04008, 0x52A02008),  # hw_lck_ticket_lock fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009F46260, 0x52A04008, 0x52A02008),  # hw_lck_ticket_lock_nopreempt fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009F462C4, 0x52A04008, 0x52A02008),  # hw_lck_ticket_lock_to fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009F4634C, 0x52A04008, 0x52A02008),  # lck_ticket_lock fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009F463F4, 0x52A04008, 0x52A02008),  # lck_ticket_lock_nopreempt fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009F465C8, 0x52A04009, 0x52A02009),  # hw_lck_ticket_reserve fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009FA6B7C, 0x52A04008, 0x52A02008),  # inlined lck_ticket_lock_internal fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009FA6DEC, 0x52A04008, 0x52A02008),  # inlined lck_ticket_lock_internal fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009FA7088, 0x52A04008, 0x52A02008),  # inlined lck_ticket_lock_internal fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009FA785C, 0x52A04008, 0x52A02008),  # inlined lck_ticket_lock_internal fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009FA7A58, 0x52A04008, 0x52A02008),  # inlined lck_ticket_lock_internal fast path: INC_WORD movz; increment 2->1
    (0xFFFFFE0009FA7D84, 0x52A04008, 0x52A02008),  # inlined lck_ticket_lock_internal fast path: INC_WORD movz; increment 2->1
    # Inlined hw_lck_ticket_init_locked: initial nticket 2 -> 1 (movk 0x200 -> 0x100)
    (0xFFFFFE0009F05708, 0x72A04009, 0x72A02009),  # inlined hw_lck_ticket_init_locked: nticket=INCREMENT movk 0x200->0x100 (2->1)
    (0xFFFFFE0009F0AFE0, 0x72A0400A, 0x72A0200A),  # inlined hw_lck_ticket_init_locked: nticket=INCREMENT movk 0x200->0x100 (2->1)
    (0xFFFFFE0009F0B190, 0x72A04009, 0x72A02009),  # inlined hw_lck_ticket_init_locked: nticket=INCREMENT movk 0x200->0x100 (2->1)
    (0xFFFFFE0009F6CFA4, 0x72A04009, 0x72A02009),  # inlined hw_lck_ticket_init_locked: nticket=INCREMENT movk 0x200->0x100 (2->1)
    (0xFFFFFE0009F996C8, 0x72A04009, 0x72A02009),  # inlined hw_lck_ticket_init_locked: nticket=INCREMENT movk 0x200->0x100 (2->1)
    # tcurnext CAS add: increment 2 -> 1 (add #0x200 -> #0x100)
    (0xFFFFFE0009F46474, 0x1108014B, 0x1104014B),  # hw_lck_ticket_lock_try_internal: tcurnext CAS add INCREMENT<<8 0x200->0x100
    (0xFFFFFE0009F46520, 0x1108014B, 0x1104014B),  # lck_ticket_lock_try_internal: tcurnext CAS add INCREMENT<<8 0x200->0x100
    # Unlock: ticket add increment 2 -> 1
    (0xFFFFFE0009F45E3C, 0x11000929, 0x11000529),  # non-PV ticket unlock: cticket add INCREMENT 2->1
    (0xFFFFFE0009F46080, 0x11000929, 0x11000529),  # non-PV ticket unlock: cticket add INCREMENT 2->1
    (0xFFFFFE0009F46714, 0x11000929, 0x11000529),  # non-PV ticket unlock: cticket add INCREMENT 2->1
    (0xFFFFFE0009F4679C, 0x11000929, 0x11000529),  # non-PV ticket unlock: cticket add INCREMENT 2->1
    (0xFFFFFE0009F46840, 0x11000929, 0x11000529),  # non-PV ticket unlock: cticket add INCREMENT 2->1
    (0xFFFFFE0009F46B88, 0x11000908, 0x11000508),  # 16-bit ticket helper unlock: cticket add INCREMENT 2->1
    (0xFFFFFE0009F46C04, 0x11000908, 0x11000508),  # 16-bit ticket helper unlock: cticket add INCREMENT 2->1
    # 16-bit ticket helper fast path: ldaddah increment 2 -> 1
    (0xFFFFFE0009F4694C, 0x52804009, 0x52802009),  # 16-bit ticket helper fast path: ldaddah increment INCREMENT<<8 0x200->0x100
    # equal_tickets mask: PV wait-flag mask 0xfe -> full-byte 0xff
    (0xFFFFFE0009F45D88, 0x721F191F, 0x72001D1F),  # hw_lck_ticket_destroy: equal_tickets mask ~PVWAITFLAG 0xfe->0xff
    (0xFFFFFE0009F45DDC, 0x721F191F, 0x72001D1F),  # hw_lck_ticket_lock fast path: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009F46270, 0x721F191F, 0x72001D1F),  # hw_lck_ticket_lock_nopreempt fast path: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009F462D4, 0x721F191F, 0x72001D1F),  # hw_lck_ticket_lock_to fast path: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009F46468, 0x721F1953, 0x72001D53),  # hw_lck_ticket_lock_try_internal: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009F46514, 0x721F1953, 0x72001D53),  # lck_ticket_lock_try_internal: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009F46660, 0x721F193F, 0x72001D3F),  # hw_lck_ticket_reserve_allow_invalid: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009F46958, 0x721F195F, 0x72001D5F),  # 16-bit ticket helper fast path: equal_tickets mask 0xfe->0xff
    (0xFFFFFE0009EE489C, 0x721F193F, 0x72001D3F),  # inlined equal_tickets on 16-bit tcurnext at lock+4 (waitq/thread path) 0xfe->0xff
    (0xFFFFFE0009EE4914, 0x721F193F, 0x72001D3F),  # inlined equal_tickets on 16-bit tcurnext at lock+4 (waitq/thread path) 0xfe->0xff
    (0xFFFFFE0009EE4940, 0x721F195F, 0x72001D5F),  # inlined equal_tickets on 16-bit tcurnext at lock+4 (waitq/thread path) 0xfe->0xff
    (0xFFFFFE0009F094C4, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+0x14 0xfe->0xff
    (0xFFFFFE0009F09970, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+0x14 0xfe->0xff
    (0xFFFFFE0009F099B4, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+0x14 0xfe->0xff
    (0xFFFFFE0009F9C0AC, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+4 0xfe->0xff
    (0xFFFFFE0009F9C128, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+4 0xfe->0xff
    (0xFFFFFE0009F9C278, 0x721F193F, 0x72001D3F),  # inlined equal_tickets on 16-bit tcurnext at lock+0x14 0xfe->0xff
    (0xFFFFFE0009F9C418, 0x721F195F, 0x72001D5F),  # inlined equal_tickets on 16-bit tcurnext at lock+0x14 0xfe->0xff
    (0xFFFFFE000A024814, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+8 0xfe->0xff
    (0xFFFFFE000A024A3C, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on 16-bit tcurnext at lock+8 0xfe->0xff
    (0xFFFFFE000A0AD164, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on global 16-bit ticket lock 0xabe59b0 (lock+2) 0xfe->0xff
    (0xFFFFFE000A0AD404, 0x721F191F, 0x72001D1F),  # inlined equal_tickets on global 16-bit ticket lock 0xabe59b0 (lock+2) 0xfe->0xff
    (0xFFFFFE000A473D60, 0x721F193F, 0x72001D3F),  # inlined equal_tickets on 16-bit tcurnext at lock+0x28 0xfe->0xff
    # equal_tickets spin compare: 2 -> 1
    (0xFFFFFE0009F45F78, 0x7100093F, 0x7100053F),  # hw_lck_ticket_contended spin loop: equal_tickets cmp #2->#1
    (0xFFFFFE0009F469FC, 0x7100093F, 0x7100053F),  # 16-bit ticket helper contended spin loop: equal_tickets cmp #2->#1
    # Contended path: NOP unconditional PV wait-flag branch (tbnz w23,#0x10 -> nop)
    (0xFFFFFE0009F45FF8, 0x378004B7, 0xD503201F),  # hw_lck_ticket_contended: unconditional PVWAITFLAG branch tbnz w23,#0x10 -> NOP (non-PV odd cticket would spuriously enter PV wait-flag clear)
)

if len(TICKET_PATCHES) != 54 or len({va for va, _, _ in TICKET_PATCHES}) != 54:
    raise ValueError("TICKET_PATCHES must hold 54 unique sites")

HAS_LOCK_PV_STORE = 0xFFFFFE000A849298  # xnu_psets.PATCHES sets this byte store to wzr
HAS_LOCK_PV_DISABLED = 0x3905211F  # strb wzr, [x8, #0x148]

def assert_pv_disabled(out: bytearray) -> None:
    """The non-PV conversion assumes lck_is_pv stays 0; the has_lock_pv patch must be applied."""
    if _word(out, HAS_LOCK_PV_STORE) != HAS_LOCK_PV_DISABLED:
        raise ValueError("non-PV ticket locks need the has_lock_pv = 0 patch at 0xa849298")

def patch_ticket(out: bytearray) -> None:
    """Apply the non-PV ticket-lock patches to out in place, checking every old word."""
    replace(out, TICKET_PATCHES)
