/* SPDX-License-Identifier: MIT */
/* macOS 26B131's malloc keeps lists of free memory for each CPU, and every program sets all of them up when it starts.
 * malloc_slots_fix() makes it keep them for each CPU cluster, the number in the commpage (xnu_cpus.py, SLOT_PATCHES;
 * with fewer than 2 clusters malloc goes back to one per CPU by itself). The boot argument malloc_xzone_slot_config=1
 * would do the same, but a release kernel's programs don't read it. The page belongs to dyld_shared_cache_arm64e.01 and is
 * recognized by its file offset and the instructions there. */
#ifndef MALLOC_SLOTS_H
#define MALLOC_SLOTS_H
#include <stdint.h>

#define MALLOC_SLOTS_OFF 0x1aa4f94u /* xzm_main_malloc_zone_create + 0x6c8 */

/* Returns the page offset of the instruction to change, or 0. Changes it only if write is set. */
static inline uint32_t malloc_slots_fix(volatile uint32_t *page, uint64_t file_off, int write) {
    const uint32_t at = MALLOC_SLOTS_OFF & 0x3fffu;
    if (file_off != (MALLOC_SLOTS_OFF & ~0x3fffu)) return 0;
    volatile uint32_t *p = page + at / 4;
    if (p[-5] != 0xb941cf69u || p[-4] != 0x7100b93fu || p[-3] != 0x1a9f16a9u || /* w9 = not a small system program */
        p[-2] != 0x6a080134u ||                                                 /* ands w20, w9, w8 */
        p[-1] != 0x52800048u || p[0] != 0x1a961118u)                            /* w24 = 2 (per CPU), or w22 */
        return 0;
    if (write) p[0] = 0x52800038u; /* mov w24, #1: per cluster */
    return at;
}
#endif
