/* vma2_el2.S — 4-Core SMP ARMv8.2-A (Cortex-A76) EL2 Micro-Hypervisor for macOS 27.2.1 (26B131) vma2 */
.section .text.boot, "ax"
.global _start
_start:
#ifdef TARGET_ALTRA
    /* x0 = struct malum_handoff. Position-independent: the stack lives in .bss. */
    mov x19, x0
    mov x10, xzr
    adrp x1, el2_stack_top
    add  x1, x1, :lo12:el2_stack_top
    mov  sp, x1
#else
    mrs x10, mpidr_el1
    and x10, x10, #0xff

    /* Per-CPU 16 KiB EL2 stack below 0x40080000:
     * cpu0: 0x4007f000, cpu1: 0x4007b000, cpu2: 0x40077000, cpu3: 0x40073000 */
    ldr x0, =0x4007f000
    lsl x1, x10, #14
    sub sp, x0, x1
#endif

    /* Install EL2 vector table on EVERY CPU */
    adr x0, el2_vectors
    msr vbar_el2, x0
    isb

    cbz x10, 1f
    /* Secondary CPU: enter C secondary wait loop */
    mov x0, x10
    bl el2_secondary_main
0:  wfe
    b 0b

1:
    /* Zero .bss explicitly on CPU0 before entering C */
    adrp x0, __bss_start
    add  x0, x0, :lo12:__bss_start
    adrp x1, __bss_end
    add  x1, x1, :lo12:__bss_end
3:  cmp  x0, x1
    b.hs 4f
    stp  xzr, xzr, [x0], #16
    b    3b
4:
#ifdef TARGET_ALTRA
    mov x0, x19
#endif
    bl el2_main
2:  wfe
    b 2b

.macro SAVE_REGS
    sub sp, sp, #272
    stp x0,  x1,  [sp, #0]
    stp x2,  x3,  [sp, #16]
    stp x4,  x5,  [sp, #32]
    stp x6,  x7,  [sp, #48]
    stp x8,  x9,  [sp, #64]
    stp x10, x11, [sp, #80]
    stp x12, x13, [sp, #96]
    stp x14, x15, [sp, #112]
    stp x16, x17, [sp, #128]
    stp x18, x19, [sp, #144]
    stp x20, x21, [sp, #160]
    stp x22, x23, [sp, #176]
    stp x24, x25, [sp, #192]
    stp x26, x27, [sp, #208]
    stp x28, x29, [sp, #224]
    mrs x0, elr_el2
    mrs x1, spsr_el2
    stp x30, x0,  [sp, #240]
    str x1,       [sp, #256]
.endm

.macro RESTORE_REGS
    ldr x1,       [sp, #256]
    ldp x30, x0,  [sp, #240]
    msr spsr_el2, x1
    msr elr_el2,  x0
    ldp x28, x29, [sp, #224]
    ldp x26, x27, [sp, #208]
    ldp x24, x25, [sp, #192]
    ldp x22, x23, [sp, #176]
    ldp x20, x21, [sp, #160]
    ldp x18, x19, [sp, #144]
    ldp x16, x17, [sp, #128]
    ldp x14, x15, [sp, #112]
    ldp x12, x13, [sp, #96]
    ldp x10, x11, [sp, #80]
    ldp x8,  x9,  [sp, #64]
    ldp x6,  x7,  [sp, #48]
    ldp x4,  x5,  [sp, #32]
    ldp x2,  x3,  [sp, #16]
    ldp x0,  x1,  [sp, #0]
    add sp, sp, #272
    eret
.endm

/* ARMv8 EL2 Vector Table — every slot strictly 1 instruction (<= 128 bytes) */
.balign 2048
.global el2_vectors
el2_vectors:
    /* Current EL SP0 (+0x000..+0x1ff) */
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    /* Current EL SPx (+0x200..+0x3ff) */
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    /* Lower EL AArch64 (+0x400..+0x5ff) */
    .balign 128
    b el2_sync_a64
    .balign 128
    b el2_irq_a64
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    /* Lower EL AArch32 (+0x600..+0x7ff) */
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled
    .balign 128
    b el2_unhandled

el2_sync_a64:
    SAVE_REGS
    mov x0, sp
    bl el2_handle_sync
    RESTORE_REGS

el2_irq_a64:
    SAVE_REGS
    mov x0, sp
    bl el2_handle_irq
    RESTORE_REGS

el2_unhandled:
    SAVE_REGS
    mov x0, sp
    bl el2_handle_unhandled
3:  wfe
    b 3b

.global el2_secondary_trampoline
el2_secondary_trampoline:
#ifdef TARGET_ALTRA
    /* Entered at EL2 from the firmware's PSCI_CPU_ON (x0 = redistributor index) */
    adrp x1, el2_cpu_stacks
    add  x1, x1, :lo12:el2_cpu_stacks
    add  x2, x0, #1
    add  x1, x1, x2, lsl #12
    mov  sp, x1
    adr  x1, el2_vectors
    msr  vbar_el2, x1
    isb
    adrp x1, el2_mmu_ready
    ldr  x1, [x1, :lo12:el2_mmu_ready]
    cbz  x1, 7f
    mov  x19, x0
    bl   el2_mmu_on
    mov  x0, x19
7:  bl   el2_secondary_main
8:  wfe
    b 8b
#else
    /* Entered directly at EL2 from PSCI_CPU_ON (x0 = cpu_id) */
    mov x10, x0
    ldr x1, =0x4007f000
    lsl x2, x10, #14
    sub sp, x1, x2
    adr x1, el2_vectors
    msr vbar_el2, x1
    isb
    mov x0, x10
    bl el2_secondary_main
9:  wfe
    b 9b
#endif

.global enter_el1_kernel
enter_el1_kernel:
    /* x0 = entry_pa, x1 = x0_arg */
#ifdef MALUM_EL2_PMU             /* for measurements only: programs may use this CPU's performance counters */
    mrs x2, pmcr_el0
    ubfx x3, x2, #11, #5         /* all of the counters for EL1 and EL0, no traps */
    msr mdcr_el2, x3
    mov x2, #0x47                /* PMCR: long cycle counter, reset, enable */
    msr pmcr_el0, x2
    mov x2, #0xf
    msr pmuserenr_el0, x2
#endif
    msr elr_el2, x0
    mov x0, #0x3c5        /* EL1h, DAIF masked */
    msr spsr_el2, x0
    mov x0, x1
    mov x1, xzr
    mov x2, xzr
    mov x3, xzr
    isb
    eret

#ifdef TARGET_ALTRA
/* Turns on this CPU's EL2 MMU and caches with el2_pt (malum_el2.c). Uses only x9 and x10, no memory. */
.global el2_mmu_on
.hidden el2_mmu_on
el2_mmu_on:
    mov  x9, #0x04ff             /* MAIR: 0 = write-back, 1 = Device-nGnRE */
    msr  mair_el2, x9
    movz x9, #0x3510             /* 48-bit addresses, 4 KiB pages, write-back inner shareable walks */
    movk x9, #0x8085, lsl #16    /* 48-bit output, and the bits that are always 1 */
    msr  tcr_el2, x9
    adrp x9, el2_pt
    add  x9, x9, :lo12:el2_pt
    msr  ttbr0_el2, x9
    dsb  sy
    isb
    tlbi alle2
    dsb  sy
    isb
    mrs  x9, sctlr_el2
    mov  x10, #0x1005            /* I, C, M */
    orr  x9, x9, x10
    msr  sctlr_el2, x9
    isb
    ret

.section .bss
.balign 16
    .space 16384
el2_stack_top:
el2_cpu_stacks: /* 4 KiB for each of MAX_CPUS */
    .space 128 * 4096
#endif
