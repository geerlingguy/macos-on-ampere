/* SPDX-License-Identifier: MIT */
/* Runs the ticket lock functions of a real kernel image (tests/test_ticket_locks.py) in this process on arm64 Linux:
 * first every ticket out at once in one thread, then many threads that take the locks for real.
 *
 * The image is mapped whole, so its code finds its data. Only these change: "mrs xN, TPIDR_EL1" reads x18, which the
 * kernel leaves alone and kcall() sets to a made-up thread; the spin function that keeps time yields instead; WFE is a
 * hint, because the CPU here runs other waiters; and the pointers that the boot would have relocated. */
#define _GNU_SOURCE
#include <fcntl.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>

#define BASE 0xFFFFFE0007004000ull
enum { /* offsets in the image */
    HW_DESTROY = 0x2f41d5c, HW_LOCK = 0x2f41dbc, HW_UNLOCK = 0x2f41e1c, HW_CONTENDED = 0x2f41f00,
    HW_LOCK_NP = 0x2f42260, HW_LOCK_TO = 0x2f422b0, LCK_LOCK = 0x2f42338, LCK_LOCK_NP = 0x2f423ec,
    HW_TRY = 0x2f4243c, LCK_TRY = 0x2f424ec, HW_RESERVE = 0x2f425a8, HW_ALLOW_INVALID = 0x2f42624,
    HW_UNLOCK_NP = 0x2f42704, LCK_UNLOCK_NP = 0x2f42788, LCK_UNLOCK = 0x2f4281c, PGH_LOCK = 0x2f42938,
    PGH_UNLOCK = 0x2f42b78, PGH_UNLOCK_LOOKUP = 0x2f42bec,
    FIRST = 0x2f41d28, END = 0x2f42c68, KEEP_SPINNING = 0x2f42e64, PANIC = 0x3835f88,
};
/* Where the kernel checks inline whether a lock is held: eor wN, wN, wN, lsr #8; tst wN, #mask. Offset of the tst. */
static const uint32_t held_sites[] = {
    0x2ee089c, 0x2ee0914, 0x2ee0940, 0x2f054c4, 0x2f05970, 0x2f059b4, 0x2f980ac, 0x2f98128,
    0x2f98278, 0x2f98418, 0x3020814, 0x3020a3c, 0x30a9164, 0x30a9404, 0x346fd60};
/* Where the zone allocator takes a ticket inline: mov, ldadda [xB], lsr, lsr, cmp. */
static const uint32_t reserve_sites[] = {0x2fa2b7c, 0x2fa2dec, 0x2fa3088, 0x2fa385c, 0x2fa3a58, 0x2fa3d84};
/* Where a lock starts out held: movz, movk (offset of the movk). */
static const uint32_t init_sites[] = {0x2f01708, 0x2f06fe0, 0x2f07190, 0x2f68fa4, 0x2f956c8};

static uint8_t *img;
static uint32_t *tramp;
static uint64_t timeout_value = 1000000;
static struct { uint64_t name; uint64_t *timeout; uint16_t shift; uint8_t rest[64]; } policy = {.timeout = &timeout_value};

struct cpu { /* the made-up thread and its cpu_data */
    uint8_t thread[4096], data[512];
    int id;
} __attribute__((aligned(4096)));

uint64_t kcall(void *fn, void *a0, uint64_t a1, uint64_t a2, struct cpu *cpu);
__asm__(".text\n.globl kcall\nkcall: stp x29, x30, [sp, #-16]!\n mov x29, sp\n mov x18, x4\n mov x9, x0\n mov x0, x1\n"
        " mov x1, x2\n mov x2, x3\n blr x9\n ldp x29, x30, [sp], #16\n ret\n");
#define K(fn, lock, a1, a2, cpu) kcall(img + (fn), lock, (uint64_t)(a1), (uint64_t)(a2), cpu)

#define FAIL(...) do { fprintf(stderr, "FAIL: " __VA_ARGS__); fputc('\n', stderr); exit(1); } while (0)

static uint32_t *word(uint32_t off) { return (uint32_t *)(img + off); }

static void relocate(uint32_t adrp_at) { /* adrp + add of a timeout policy: point its timeout at ours */
    const uint32_t a = *word(adrp_at), b = *word(adrp_at + 4);
    if ((a & 0x9F000000) != 0x90000000 || (b & 0xFFC00000) != 0x91000000) FAIL("no policy at %#x", adrp_at);
    int64_t pages = (int64_t)((uint64_t)((a >> 5 & 0x7FFFF) << 2 | (a >> 29 & 3)) << 43) >> 43;
    uint8_t *p = img + (((BASE + adrp_at) & ~0xFFFull) - BASE) + pages * 4096 + (b >> 10 & 0xFFF);
    *(uint64_t **)(p + 8) = &timeout_value;
}

static void load(const char *path) {
    struct stat st;
    const int fd = open(path, O_RDONLY);
    if (fd < 0 || fstat(fd, &st)) { perror(path); exit(2); }
    img = mmap(NULL, (size_t)st.st_size, PROT_READ | PROT_WRITE, MAP_PRIVATE, fd, 0);
    tramp = mmap(NULL, 65536, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (img == MAP_FAILED || tramp == MAP_FAILED) { perror("mmap"); exit(2); }
    for (uint32_t off = FIRST; off < END; off += 4) {
        uint32_t *w = word(off);
        if ((*w & ~31u) == 0xD538D080) *w = 0xAA1203E0 | (*w & 31); /* mrs xN, TPIDR_EL1 -> mov xN, x18 */
        if (*w == 0xD503205F) *w = 0xD503203F;                      /* wfe -> yield */
    }
    const uint32_t keep[] = {0xD2800F88, 0xD4000001, 0x52800020, 0xD65F03C0}; /* sched_yield(); return 1 */
    memcpy(word(KEEP_SPINNING), keep, sizeof keep);
    *word(PANIC) = 0xD4200000; /* brk #0 */
    relocate(HW_LOCK + 0x38);
    relocate(HW_LOCK_NP + 0x28);
    relocate(LCK_LOCK + 0x88); /* lck_ticket_contended */
    /* How often to look before the spin function: lck_ticket's and the page hash's loops read the same word. */
    const uint32_t a = *word(HW_CONTENDED + 0x54), l = *word(HW_CONTENDED + 0x64);
    int64_t pages = (int64_t)((uint64_t)((a >> 5 & 0x7FFFF) << 2 | (a >> 29 & 3)) << 43) >> 43;
    *(uint32_t *)(img + (((BASE + HW_CONTENDED + 0x54) & ~0xFFFull) - BASE) + pages * 4096 + (l >> 10 & 0xFFF) * 4) = 4;
    unsigned off, insn;
    int used;
    for (const char *poke = getenv("POKE"); poke && sscanf(poke, " %x:%x%n", &off, &insn, &used) == 2; poke += used) {
        *word(off) = insn;
        __builtin___clear_cache((char *)word(off), (char *)word(off + 4));
    }
    __builtin___clear_cache((char *)word(FIRST), (char *)word(KEEP_SPINNING + 16));
    if (mprotect(img, (size_t)st.st_size, PROT_READ | PROT_WRITE | PROT_EXEC)) { perror("mprotect"); exit(2); }
}

static struct cpu *new_cpu(int id) {
    struct cpu *c = aligned_alloc(4096, sizeof *c);
    memset(c, 0, sizeof *c);
    c->id = id;
    *(void **)(c->thread + 408) = c->data;
    *(uint32_t *)(c->thread + 1256) = (uint32_t)id + 1; /* the thread's compact ID, a lock's owner */
    return c;
}
static uint32_t preemption(struct cpu *c) { return *(uint32_t *)(c->thread + 416); }

/* The kernel's own inline checks, copied out one by one. */
static uint32_t *snippet(const uint32_t *code, unsigned n) {
    static unsigned used;
    uint32_t *at = tramp + used;
    memcpy(at, code, n * 4);
    used += n;
    return at;
}
static uint32_t *held_fn[15], *reserve_fn[6], *init_fn[5];
static void make_snippets(void) {
    for (unsigned i = 0; i < 15; ++i) {
        const uint32_t eor = *word(held_sites[i] - 4), tst = *word(held_sites[i]), r = eor & 31;
        if (eor != (0x4A402000 | r << 16 | r << 5 | r)) FAIL("no eor at %#x", held_sites[i]);
        const uint32_t code[] = {0x2A0003E0 | r, eor, tst, 0x1A9F07E0, 0xD65F03C0}; /* mov wR, w0; ..; cset w0, ne; ret */
        held_fn[i] = snippet(code, 5);
    }
    for (unsigned i = 0; i < 6; ++i) {
        const uint32_t *w = word(reserve_sites[i]), base = w[1] >> 5 & 31;
        if ((w[1] & 0xFFE0FC00) != 0xB8A00000 || w[4] != 0x6B29003F) FAIL("no reserve at %#x", reserve_sites[i]);
        const uint32_t code[] = {0xAA0003EA | (base << 16), 0xAA0003E0 | base, w[0], w[1], w[2], w[3], w[4],
                                 0xAA0A03E0 | base, 0x1A9F17E0, 0xD65F03C0}; /* mov x10, xB; mov xB, x0; ..; cset w0, eq */
        reserve_fn[i] = snippet(code, 10);
    }
    for (unsigned i = 0; i < 5; ++i) {
        const uint32_t *w = word(init_sites[i]), r = w[0] & 31;
        const uint32_t code[] = {w[-1], w[0], 0x2A0003E0 | r << 16, 0xD65F03C0};
        init_fn[i] = snippet(code, 4);
    }
    __builtin___clear_cache((char *)tramp, (char *)tramp + 65536);
    if (mprotect(tramp, 65536, PROT_READ | PROT_EXEC)) { perror("mprotect"); exit(2); }
}
#define RUN(fn, arg) ((uint32_t)kcall(fn, (void *)(uintptr_t)(arg), 0, 0, cpus[0]))

static struct cpu *cpus[256];
#define FREE_LOCK 0x144u /* type 0x44, valid */
#define SERVING(l) ((l) >> 16 & 0xFF)
#define NEXT(l) ((l) >> 24)

/* n tickets out, for each n up to `tickets`, starting from each value the counters can have: a lock that is held must
 * look held to every function and inline check, and each waiter's turn must come once and in order. */
static void deterministic(unsigned tickets) {
    struct cpu *c = cpus[0];
    static uint32_t lock, lck[4], mine[256];
    static uint16_t pgh;

    for (unsigned i = 0; i < 5; ++i) {
        lock = RUN(init_fn[i], 0);
        if (K(HW_TRY, &lock, 0, 0, c)) FAIL("init site %u: a lock that starts held is free", i);
        *(uint32_t *)(c->thread + 416) = 1;
        K(HW_UNLOCK, &lock, 0, 0, c);
        if (!K(HW_TRY, &lock, 0, 0, c)) FAIL("init site %u: not free after one unlock", i);
        K(HW_UNLOCK, &lock, 0, 0, c);
    }
    lock = FREE_LOCK;
    lck[2] = FREE_LOCK;
    for (unsigned start = 0; start < 256; ++start) {
        for (unsigned n = 0; n < tickets; ++n) {
            /* take ticket n: through the function, or one of the allocator's inline copies */
            unsigned got;
            if (n % 7) {
                const uint32_t before = lock;
                got = RUN(reserve_fn[n % 7 - 1], (uintptr_t)&lock);
                mine[n] = NEXT(before);
                ++*(uint32_t *)(c->thread + 416); /* the inline copies leave the preemption count to their callers */
            } else {
                uint32_t t;
                got = K(HW_RESERVE, &lock, &t, 0, c) & 1;
                mine[n] = NEXT(t);
            }
            if (got != (n == 0)) FAIL("start %u: ticket %u of %u %s", start, n + 1, tickets, got ? "got a held lock" : "had to wait");
            for (unsigned i = 0; i < 15; ++i)
                if (!RUN(held_fn[i], lock >> 16)) FAIL("start %u, %u tickets out: check %u says the lock is free", start, n + 1, i);
            if (K(HW_TRY, &lock, 0, 0, c)) FAIL("start %u, %u tickets out: hw_lck_ticket_lock_try took a held lock", start, n + 1);
            lck[2] = lock;
            if (K(LCK_TRY, lck, 0, 0, c)) FAIL("start %u, %u tickets out: lck_ticket_lock_try took a held lock", start, n + 1);
        }
        for (unsigned n = 0; n < tickets; ++n) { /* ticket n's turn, and nobody else's */
            for (unsigned m = n; m < tickets; ++m)
                if ((SERVING(lock) == mine[m]) != (m == n)) FAIL("start %u: at turn %u, ticket %u's turn is wrong", start, n, m);
            if (n && K(HW_CONTENDED, &lock, mine[n], &policy, c) != 1) FAIL("start %u: ticket %u did not get its turn", start, n);
            K(HW_UNLOCK, &lock, 0, 0, c);
        }
        for (unsigned i = 0; i < 15; ++i)
            if (RUN(held_fn[i], lock >> 16)) FAIL("start %u: check %u says a free lock is held", start, i);
        /* the same with the page hash's 16-bit lock: take one, then hand out the rest by hand */
        if (preemption(c)) FAIL("start %u: preemption count %u", start, preemption(c));
        K(PGH_LOCK, &pgh, 0, 0, c);
        const uint16_t step = (uint16_t)((pgh >> 8) - (pgh & 0xFF)) & 0xFF;
        pgh = (uint16_t)(pgh + ((step * (tickets - 1) & 0xFF) << 8));
        for (unsigned i = 0; i < 15; ++i)
            if (!RUN(held_fn[i], pgh)) FAIL("start %u: check %u says the page hash lock is free", start, i);
        pgh = (uint16_t)(pgh - ((step * (tickets - 1) & 0xFF) << 8));
        K(start & 1 ? PGH_UNLOCK : PGH_UNLOCK_LOOKUP, &pgh, 0, 0, c);
        if ((pgh >> 8) != (pgh & 0xFF)) FAIL("the page hash lock is not free");
        /* one step on, for the next start value */
        if (!K(HW_TRY, &lock, 0, 0, c)) FAIL("start %u: the lock is not free at the end", start);
        K(HW_UNLOCK, &lock, 0, 0, c);
        if ((lock & 0xFFFF) != FREE_LOCK) FAIL("the lock's type changed: %#x", lock);
    }
    K(HW_DESTROY, &lock, 0, 0, c);
    if (lock) FAIL("destroy left %#x", lock);
}

/* Every pair of counter values: held unless equal. True only with 256 tickets. */
static void every_pair(void) {
    for (unsigned i = 0; i < 15; ++i)
        for (uint32_t v = 0; v < 65536; ++v)
            if (RUN(held_fn[i], v) != ((v & 0xFF) != v >> 8)) FAIL("check %u is wrong about %#x", i, v);
}

/* Threads. Each lock guards a plain counter and the ID of the thread inside. */
struct guarded {
    uint32_t hw;        /* hw_lck_ticket_t */
    uint32_t pad0[31];
    uint32_t lck[4];    /* lck_ticket_t: type in the first word's top byte, then the lock and its owner */
    uint32_t pad1[28];
    uint16_t pgh;
    uint16_t pad2[63];
    volatile long count[3];
    volatile int inside[3];
    long taken[3];
} __attribute__((aligned(128)));
static struct guarded g = {.hw = FREE_LOCK, .lck = {0x44000000, 0, FREE_LOCK, 0}};
static unsigned nthreads, seconds, most_out;
static volatile int stop;
static pthread_barrier_t barrier;

static void enter(int k, struct cpu *c, unsigned r) {
    if (g.inside[k]) FAIL("threads %d and %d hold lock %d at once", g.inside[k] - 1, c->id, k);
    g.inside[k] = c->id + 1;
    const long v = g.count[k];
    const uint32_t l = k == 0 ? g.hw >> 16 : k == 1 ? g.lck[2] >> 16 : __atomic_load_n(&g.pgh, __ATOMIC_RELAXED);
    const unsigned out = (uint8_t)((l >> 8) - l); /* in steps */
    if (out > most_out) most_out = out;
    if (r % 16 == 0) sched_yield(); /* let the rest queue up */
    if (g.inside[k] != c->id + 1) FAIL("thread %d joined %d in lock %d", g.inside[k] - 1, c->id, k);
    g.count[k] = v + 1;
    g.inside[k] = 0;
}

static void *thread(void *arg) {
    struct cpu *c = arg;
    long n[3] = {0};
    unsigned r = (unsigned)c->id * 2654435761u + 1;
    pthread_barrier_wait(&barrier);
    while (!stop) {
        r = r * 1664525 + 1013904223;
        const unsigned op = r >> 28, y = r >> 8;
        uint32_t t;
        int k = op < 7 ? 0 : op < 12 ? 1 : 2;
        const uint32_t np = 1; /* what a caller of the _nopreempt functions has done */
        switch (op) {
        case 0: case 1: K(HW_LOCK, &g.hw, 0, 0, c); enter(0, c, y); K(HW_UNLOCK, &g.hw, 0, 0, c); break;
        case 2:
            *(uint32_t *)(c->thread + 416) += np;
            K(HW_LOCK_NP, &g.hw, 0, 0, c); enter(0, c, y); K(HW_UNLOCK_NP, &g.hw, 0, 0, c);
            *(uint32_t *)(c->thread + 416) -= np;
            break;
        case 3:
            if (K(HW_LOCK_TO, &g.hw, &policy, 0, c) != 1) FAIL("hw_lck_ticket_lock_to");
            enter(0, c, y); K(HW_UNLOCK, &g.hw, 0, 0, c);
            break;
        case 4:
            if (!(K(HW_TRY, &g.hw, 0, 0, c) & 1)) { k = -1; break; }
            enter(0, c, y); K(HW_UNLOCK, &g.hw, 0, 0, c);
            break;
        case 5:
            if (!(K(HW_RESERVE, &g.hw, &t, 0, c) & 1) && K(HW_CONTENDED, &g.hw, t >> 24, &policy, c) != 1) FAIL("contended");
            enter(0, c, y); K(HW_UNLOCK, &g.hw, 0, 0, c);
            break;
        case 6:
            if (K(HW_ALLOW_INVALID, &g.hw, &policy, 0, c) != 1) FAIL("allow_invalid");
            enter(0, c, y); K(HW_UNLOCK, &g.hw, 0, 0, c);
            break;
        case 7: case 8: case 9: K(LCK_LOCK, g.lck, 0, 0, c); enter(1, c, y); K(LCK_UNLOCK, g.lck, 0, 0, c); break;
        case 10:
            *(uint32_t *)(c->thread + 416) += np;
            K(LCK_LOCK_NP, g.lck, 0, 0, c); enter(1, c, y); K(LCK_UNLOCK_NP, g.lck, 0, 0, c);
            *(uint32_t *)(c->thread + 416) -= np;
            break;
        case 11:
            if (!(K(LCK_TRY, g.lck, 0, 0, c) & 1)) { k = -1; break; }
            enter(1, c, y); K(LCK_UNLOCK, g.lck, 0, 0, c);
            break;
        default: /* vmp_pgh_unlock_after_lookup's store has no release; the kernel's callers don't need one, enter() does */
            K(PGH_LOCK, &g.pgh, 0, 0, c); enter(2, c, y);
            __atomic_thread_fence(__ATOMIC_RELEASE);
            K(op & 1 ? PGH_UNLOCK : PGH_UNLOCK_LOOKUP, &g.pgh, 0, 0, c);
        }
        if (k >= 0) ++n[k];
        if (preemption(c)) FAIL("thread %d: preemption count %u after operation %u", c->id, preemption(c), op);
    }
    for (int k = 0; k < 3; ++k) __atomic_fetch_add(&g.taken[k], n[k], __ATOMIC_RELAXED);
    return NULL;
}

static void run(void *(*fn)(void *), unsigned n, pthread_t *t) {
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 262144);
    for (unsigned i = 0; i < n; ++i)
        if (pthread_create(&t[i], &a, fn, cpus[i])) { perror("pthread_create"); exit(2); }
}

static void stress(void) {
    pthread_t t[256];
    pthread_barrier_init(&barrier, NULL, nthreads);
    run(thread, nthreads, t);
    sleep(seconds);
    stop = 1;
    for (unsigned i = 0; i < nthreads; ++i) pthread_join(t[i], NULL);
    for (int k = 0; k < 3; ++k) {
        if (g.count[k] != g.taken[k]) FAIL("lock %d: %ld times in, counted %ld", k, g.taken[k], g.count[k]);
        printf("  lock %d taken %ld times, its counters wrapped at least %ld times\n", k, g.taken[k], g.taken[k] / 256);
    }
    printf("  most tickets out at once: %u steps\n", most_out);
}

/* All waiters of a lock that becomes invalid must give up, and pass the turn on. */
static uint32_t dying;
static long gave_up;
static void *waiter(void *arg) {
    struct cpu *c = arg;
    if ((int)K(HW_ALLOW_INVALID, &dying, &policy, 0, c) != -1 || preemption(c)) FAIL("a waiter took an invalid lock");
    __atomic_fetch_add(&gave_up, 1, __ATOMIC_RELAXED);
    return NULL;
}
static void invalidate(void) {
    pthread_t t[256];
    struct cpu *c = cpus[nthreads - 1];
    dying = FREE_LOCK;
    K(HW_LOCK, &dying, 0, 0, c);
    const unsigned step = (uint8_t)(NEXT(dying) - SERVING(dying)), all = (uint8_t)(step * nthreads);
    run(waiter, nthreads - 1, t);
    while ((uint8_t)(NEXT(__atomic_load_n(&dying, __ATOMIC_RELAXED)) - SERVING(dying)) != all) sched_yield();
    __atomic_fetch_and(&dying, ~0x100u, __ATOMIC_RELAXED);
    K(HW_UNLOCK, &dying, 0, 0, c);
    for (unsigned i = 0; i < nthreads - 1; ++i) pthread_join(t[i], NULL);
    if (gave_up != nthreads - 1 || NEXT(dying) != SERVING(dying)) FAIL("%ld waiters gave up, lock %#x", gave_up, dying);
}

/* Destroying a lock that is invalid but still held must wait for it. */
static void *destroyer(void *arg) {
    K(HW_DESTROY, &dying, 0, 0, arg);
    return NULL;
}
static void destroy(void) {
    pthread_t t[1];
    struct cpu *c = cpus[1];
    dying = FREE_LOCK;
    K(HW_LOCK, &dying, 0, 0, c);
    const uint32_t held = dying &= ~0x100u;
    run(destroyer, 1, t);
    while (__atomic_load_n(&dying, __ATOMIC_RELAXED) == held) sched_yield();
    if (!__atomic_load_n(&dying, __ATOMIC_RELAXED)) FAIL("hw_lck_ticket_destroy did not wait for a held lock");
    K(HW_UNLOCK, &dying, 0, 0, c);
    pthread_join(t[0], NULL);
    if (dying) FAIL("destroy left %#x", dying);
}

/* IMAGE pairs | tickets N | dying N | threads N SECONDS. POKE="OFFSET:WORD ..." changes instructions. */
int main(int argc, char **argv) {
    if (argc < 3) return 2;
    setvbuf(stdout, NULL, _IOLBF, 0);
    load(argv[1]);
    for (int i = 0; i < 256; ++i) cpus[i] = new_cpu(i);
    make_snippets();
    const unsigned n = argc > 3 ? (unsigned)atoi(argv[3]) : 0;
    if (!strcmp(argv[2], "tickets") && n && n < 256) deterministic(n);
    else if (!strcmp(argv[2], "pairs")) every_pair();
    else if (!strcmp(argv[2], "dying") && n > 1 && n < 256) {
        nthreads = n;
        destroy();
        invalidate();
    } else if (!strcmp(argv[2], "threads") && argc > 4 && n > 1 && n < 256) {
        nthreads = n;
        seconds = (unsigned)atoi(argv[4]);
        stress();
    } else return 2;
    puts("ok");
    return 0;
}
