// SPDX-License-Identifier: GPL-3.0-or-later
// small HELLO_SWIFT HELLO_APPKIT: what small things cost one thread: starting programs, files, pipes, messages
#include <fcntl.h>
#include <mach/mach.h>
#include <mach/mach_time.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>
extern char **environ;
static double us(void) { return clock_gettime_nsec_np(CLOCK_UPTIME_RAW) / 1e3; }
static int cmp(const void *a, const void *b) { double d = *(double *)a - *(double *)b; return d < 0 ? -1 : d > 0; }
static void show(const char *n, double *t, int c) { qsort(t, c, sizeof *t, cmp); printf("%-34s median %10.2f  p95 %10.2f us  (%d)\n", n, t[c / 2], t[c * 95 / 100], c); fflush(stdout); }
#define RUN(name, count, body) do { int N = count; double *t = malloc(N * sizeof *t); for (int i = 0; i < N; i++) { double t0_ = us(); body; t[i] = us() - t0_; } show(name, t, N); free(t); } while (0)
static posix_spawn_file_actions_t quiet;
static void spawn(char *p) { pid_t c; char *v[] = {p, 0}; int s; if (posix_spawn(&c, p, &quiet, 0, v, environ)) { perror(p); exit(1); } waitpid(c, &s, 0); }
static mach_port_t A, B;
struct m { mach_msg_header_t h; char x[64]; };
static void snd(mach_port_t p) { struct m m = {{MACH_MSGH_BITS(MACH_MSG_TYPE_MAKE_SEND, 0), sizeof(mach_msg_header_t), p, 0, 0, 1}, {0}}; mach_msg(&m.h, MACH_SEND_MSG, m.h.msgh_size, 0, 0, 0, 0); }
static void rcv(mach_port_t p) { struct m m; mach_msg(&m.h, MACH_RCV_MSG, 0, sizeof m, p, 0, 0); }
static void *echo(void *x) { for (;;) { rcv(A); snd(B); } return x; }
int main(int c, char **v) {
  if (c < 3) return 2;
  posix_spawn_file_actions_init(&quiet); posix_spawn_file_actions_addopen(&quiet, 1, "/dev/null", O_WRONLY, 0);
  { double a = us(); volatile unsigned long x = 1; for (long i = 0; i < 1000000000; i++) x = x * 3 + 1; printf("1e9 dependent mul+add with memory  %.3f s\n", (us() - a) / 1e6); }
  { double a = us(); register unsigned long x = 1; for (long i = 0; i < 1000000000; i++) __asm__ volatile("eor %0, %0, %0, lsr #7" : "+r"(x)); printf("1e9 dependent register ops        %.3f s\n", (us() - a) / 1e6); }
  RUN("getppid", 100000, getppid());
  RUN("posix_spawn /usr/bin/true", 300, spawn("/usr/bin/true"));
  RUN("fork + exit", 300, { int s; pid_t p = fork(); if (!p) _exit(0); waitpid(p, &s, 0); });
  RUN("Swift hello", 60, spawn(v[1])); RUN("AppKit hello", 15, spawn(v[2]));
  { struct stat s; RUN("stat", 50000, stat("/usr/lib/dyld", &s)); }
  RUN("open + close", 50000, close(open("/usr/lib/dyld", O_RDONLY)));
  { int a[2], b[2]; char x = 0; pipe(a); pipe(b); pid_t p = fork(); if (!p) { for (;;) { if (read(a[0], &x, 1) != 1) _exit(0); write(b[1], &x, 1); } } RUN("pipe round trip, 2 processes", 20000, { write(a[1], &x, 1); read(b[0], &x, 1); }); kill(p, 9); waitpid(p, 0, 0); }
  { pthread_t th; mach_port_allocate(mach_task_self(), MACH_PORT_RIGHT_RECEIVE, &A); mach_port_allocate(mach_task_self(), MACH_PORT_RIGHT_RECEIVE, &B); pthread_create(&th, 0, echo, 0); RUN("mach message round trip, 2 threads", 20000, { snd(A); rcv(B); }); }
  { size_t n = 256ul << 20, pg = getpagesize(); double a = us(); char *p = mmap(0, n, PROT_READ | PROT_WRITE, MAP_ANON | MAP_PRIVATE, -1, 0); for (size_t i = 0; i < n; i += pg) p[i] = 1; printf("%-34s mean   %10.2f us a page of %zu\n", "zero-fill page fault", (us() - a) / (n / pg), pg); a = us(); munmap(p, n); printf("%-34s mean   %10.2f us a page\n", "munmap", (us() - a) / (n / pg)); }
  RUN("usleep(1000)", 1000, usleep(1000));
}
