/* SPDX-License-Identifier: MIT */
#include <stdio.h>
#include <string.h>
#include "malloc_slots.h"
#include "rosetta_timebase.h"

static uint32_t page[4096], want[4096];
static const uint32_t check[] = {0xd53be008u, 0x5286c009u, 0x72a02dc9u, 0xeb09011fu, 0x54000101u};
static const uint32_t scale[] = {0xd53be056u, 0x14000004u, 0xd53cfad6u, 0x14000002u, 0xd53be0d6u,
                                 0xd2800fb7u, 0x9b177ed6u, 0xb201f3f7u, 0xf2955577u};
static uint64_t file_off;
static int failed;

static void expect(const char *name, uint64_t hz, uint32_t at) {
    uint32_t before[4096];
    memcpy(before, page, sizeof page);
    int ok = rosetta_timebase_fix(page, file_off, hz, 0) == at && memcmp(page, before, sizeof page) == 0;
    ok = rosetta_timebase_fix(page, file_off, hz, 1) == at && ok && memcmp(page, want, sizeof page) == 0;
    printf("%s: %s\n", name, ok ? "ok" : "FAIL");
    failed |= !ok;
}

static void load(uint32_t off, const uint32_t *w, size_t n) {
    memset(page, 0, sizeof page);
    memcpy(page + off / 4, w, n);
    memcpy(want, page, sizeof page);
}

static void malloc_slots(void) {
    static const uint32_t pick[] = {0xb941cf69u, 0x7100b93fu, 0x1a9f16a9u, 0x6a080134u, 0x52800048u, 0x1a961118u};
    load(0xf80, pick, sizeof pick);
    int ok = malloc_slots_fix(page, 0x1aa0000, 1) == 0 && malloc_slots_fix(page, 0x1aa4000, 0) == 0xf94 &&
             memcmp(page, want, sizeof page) == 0;
    want[0xf94 / 4] = 0x52800038u; /* mov w24, #1 */
    ok = ok && malloc_slots_fix(page, 0x1aa4000, 1) == 0xf94 && malloc_slots_fix(page, 0x1aa4000, 1) == 0 &&
         memcmp(page, want, sizeof page) == 0;
    printf("malloc's slots: %s\n", ok ? "ok" : "FAIL");
    failed |= !ok;
}

int main(void) {
    malloc_slots();
    file_off = 0x4000;
    load(0x1880, check, sizeof check);
    expect("check at 24 MHz", 24000000, 0);
    expect("check at a frequency with no whole multiplier", 26000000, 0);
    want[0x1884 / 4] = 0x528f0809u; /* mov w9, #0x7840 */
    want[0x1888 / 4] = 0x72a02fa9u; /* movk w9, #0x17d, lsl #16 */
    expect("check at 25 MHz", 25000000, 0x1884);
    expect("check again", 25000000, 0);
    file_off = 0x20000;
    load(0x1350, scale, sizeof scale);
    expect("scale at 24 MHz", 24000000, 0);
    want[0x1364 / 4] = 0xd2800f17u; /* mov x23, #0x78 */
    expect("scale at 25 MHz", 25000000, 0x1364);
    expect("scale again", 25000000, 0);
    load(0x1350, scale, sizeof scale);
    page[0x1360 / 4] = want[0x1360 / 4] = 0xd53be056u; /* the shim's own rewrite of CNTVCTSS_EL0 */
    want[0x1364 / 4] = 0xd2800f17u;
    expect("scale after the shim's rewrite", 25000000, 0x1364);
    file_off = 0x4000;
    load(0x1884, check, sizeof check);
    expect("check at another offset", 25000000, 0);
    load(0x1880, check, sizeof check);
    page[0x188c / 4] = want[0x188c / 4] = 0;
    expect("check with other code after it", 25000000, 0);
    file_off = 0x8000;
    load(0x1880, check, sizeof check);
    expect("check in another page", 25000000, 0);
    file_off = 0x8000;
    load(0x1350, scale, sizeof scale);
    expect("scale in another page", 25000000, 0);
    for (size_t i = 0; i < sizeof rosetta_scale / sizeof rosetta_scale[0]; i++) {
        uint32_t at = rosetta_scale[i] & 0x3fffu;
        char name[40];
        snprintf(name, sizeof name, "scale at file offset 0x%x", (unsigned)rosetta_scale[i]);
        file_off = rosetta_scale[i] - at;
        if (at < 20 || at > 0x3ff0) {
            printf("%s: crosses a page\n", name);
            failed = 1;
            continue;
        }
        load(at - 20, scale, sizeof scale);
        want[at / 4] = 0xd2800f17u;
        expect(name, 25000000, at);
    }
    puts(failed ? "FAIL" : "PASS");
    return failed;
}
