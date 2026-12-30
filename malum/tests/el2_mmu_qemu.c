// SPDX-License-Identifier: MIT
/* Runs the Altra's EL2 stub on QEMU's virt machine: entry() plays the loader, kernel() plays XNU on every CPU.
 * It starts the other CPUs and sends each of them 200 SGIs, which all pass through the stub. */
#include "malum_handoff.h"

#define UART 0x09000000ULL
#define GICD 0x08000000ULL
#define GICR 0x080a0000ULL
#define CPUS 4u
#define ROUNDS 200u
#define HANDOFF ((struct malum_handoff *)0x41f00000ULL)
#define BOOT_ARGS 0x48280000ULL
#define RAM_START 0x42f04000ULL /* not aligned to 2 MiB, like on the Altra */
#define RAM_SIZE 0x3c0fc000ULL

extern void kernel_entry(void);
static volatile uint32_t up[CPUS], got[CPUS];

static void putc_(char c) { *(volatile uint32_t *)UART = (uint32_t)c; }
static void puts_(const char *s) {
    while (*s)
        putc_(*s++);
}

__asm__(".section .text.boot, \"ax\"\n"
        ".global _start\n"
        "_start:\n"
        "    ldr x0, =0x41e00000\n"
        "    mov sp, x0\n"
        "    bl entry\n"
        ".text\n"
        ".global kernel_entry\n"
        "kernel_entry:\n"
        "    mrs x1, mpidr_el1\n"
        "    and x1, x1, #0xff\n"
        "    ldr x2, =0x4c000000\n"
        "    add x2, x2, x1, lsl #16\n"
        "    mov sp, x2\n"
        "    b kernel\n");

__attribute__((used)) void entry(void) {
    struct malum_handoff *h = HANDOFF;
    h->magic = MALUM_HANDOFF_MAGIC;
    h->version = MALUM_FORMAT_VERSION;
    h->uart_pa = UART;
    h->kernel_entry_pa = (uint64_t)kernel_entry;
    h->boot_args_pa = BOOT_ARGS;
    h->gicd_pa = GICD;
    h->gicr_pa = GICR;
    h->gicr_size = 0x20000ULL * CPUS;
    *(volatile uint64_t *)(BOOT_ARGS + 16) = RAM_START;
    *(volatile uint64_t *)(BOOT_ARGS + 24) = RAM_SIZE;
    __asm__ volatile("dsb sy\nmov x0, %0\nbr %1" ::"r"(h), "r"(0x42080000ULL) : "x0");
}

static uint64_t smc(uint64_t a0, uint64_t a1, uint64_t a2, uint64_t a3) {
    register uint64_t x0 __asm__("x0") = a0, x1 __asm__("x1") = a1, x2 __asm__("x2") = a2, x3 __asm__("x3") = a3;
    __asm__ volatile("smc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3) : "memory");
    return x0;
}

__attribute__((used)) void kernel(void) {
    uint64_t cpu, intid;
    __asm__ volatile("mrs %0, mpidr_el1" : "=r"(cpu));
    cpu &= 0xffu;
    const uint64_t sgi = GICR + cpu * 0x20000ULL + 0x10000ULL;
    *(volatile uint32_t *)(sgi + 0x080) = 0xffffffffu; /* GICR_IGROUPR0 */
    *(volatile uint32_t *)(sgi + 0x100) = 0xffffu;     /* GICR_ISENABLER0: the SGIs */
    __asm__ volatile("msr S3_0_C4_C6_0, %0\nmsr S3_0_C12_C12_7, %1\nisb" ::"r"(0xffULL), "r"(1ULL));
    if (cpu != 0u) {
        up[cpu] = 1u;
        __asm__ volatile("dsb sy");
        for (;;) {
            __asm__ volatile("wfi\nmrs %0, S3_0_C12_C12_0" : "=r"(intid)); /* ICC_IAR1_EL1 */
            if (intid >= 1020u) continue;
            __asm__ volatile("msr S3_0_C12_C12_1, %0\nisb" ::"r"(intid)); /* ICC_EOIR1_EL1 */
            if (intid == 3u) got[cpu]++;
            __asm__ volatile("dsb sy");
        }
    }
    for (uint64_t i = 1; i < CPUS; ++i) {
        if (smc(0xc4000003ULL, i, (uint64_t)kernel_entry, 0) != 0) puts_("CPU_ON failed\n");
        while (!up[i])
            __asm__ volatile("yield");
    }
    for (uint32_t r = 1; r <= ROUNDS; ++r)
        for (uint64_t i = 1; i < CPUS; ++i) {
            __asm__ volatile("msr S3_0_C12_C11_5, %0\nisb" ::"r"((3ULL << 24) | (1ULL << i))); /* ICC_SGI1R_EL1 */
            while (got[i] != r)
                __asm__ volatile("yield");
        }
    puts_("el2_mmu: PASS\n");
    smc(0x84000008ULL, 0, 0, 0);
    for (;;)
        __asm__ volatile("wfi");
}
