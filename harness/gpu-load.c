// SPDX-License-Identifier: GPL-3.0-or-later
// Loads a GPU under Linux with an OpenGL ES compute shader and checks its results. No headers or packages needed.
// Build: gcc -O2 -o gpu-load gpu-load.c -l:libEGL.so.1 -l:libGLESv2.so.2
// Usage: gpu-load SECONDS [BUSY_PERCENT]   (EGL picks the first device that isn't software; prints its name)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
typedef void *P;
P eglGetProcAddress(const char *);
unsigned eglInitialize(P, int *, int *), eglBindAPI(unsigned), eglMakeCurrent(P, P, P, P);
P eglCreateContext(P, P, P, const int *);
unsigned glCreateShader(unsigned), glCreateProgram(void), glGetError(void);
void glShaderSource(unsigned, int, const char *const *, const int *), glCompileShader(unsigned), glAttachShader(unsigned, unsigned);
void glLinkProgram(unsigned), glUseProgram(unsigned), glGetProgramiv(unsigned, unsigned, int *), glUniform1ui(int, unsigned);
void glGenBuffers(int, unsigned *), glBindBuffer(unsigned, unsigned), glBufferData(unsigned, long, const void *, unsigned);
void glBindBufferBase(unsigned, unsigned, unsigned), glDispatchCompute(unsigned, unsigned, unsigned), glMemoryBarrier(unsigned), glFinish(void);
void *glMapBufferRange(unsigned, long, long, unsigned);
unsigned char glUnmapBuffer(unsigned);
const unsigned char *glGetString(unsigned);
enum { GROUPS = 1024, LOCAL = 64, N = GROUPS * LOCAL };
static const char *kSource =
    "#version 310 es\nlayout(local_size_x = 64) in;\nlayout(std430, binding = 0) buffer B { uint b[]; };\n"
    "layout(location = 0) uniform uint rounds;\nvoid main() {\n"
    "  uint i = gl_GlobalInvocationID.x, x = i * 2654435761u + 1u; vec4 f = vec4(float(i & 255u), 1.0, 2.0, 3.0) * 0.001;\n"
    "  for (uint r = 0u; r < rounds; ++r) { x ^= x << 13; x ^= x >> 17; x ^= x << 5; f = f * 0.999 + f.yzwx * 0.001; f = f * 0.998 + f.wxyz * 0.002; }\n"
    "  b[i] = f.x < 1000.0 ? x : 0u; }\n"; // f only heats: its bits aren't the same on every GPU
static double now(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec + t.tv_nsec * 1e-9; }
int main(int argc, char **argv) {
    const double seconds = argc > 1 ? atof(argv[1]) : 10;
    const int busy = argc > 2 ? atoi(argv[2]) : 100;
    if (busy < 1 || busy > 100) return 2;
    unsigned (*devices)(int, P *, int *) = (unsigned (*)(int, P *, int *))eglGetProcAddress("eglQueryDevicesEXT");
    P (*display)(unsigned, P, const int *) = (P (*)(unsigned, P, const int *))eglGetProcAddress("eglGetPlatformDisplayEXT");
    P list[8];
    int n = 0, ok = 0;
    if (!devices || !display || !devices(8, list, &n)) return puts("no EGL devices"), 1;
    for (int d = 0; d < n && !ok; ++d) {
        P dpy = display(0x313F /* EGL_PLATFORM_DEVICE_EXT */, list[d], NULL);
        if (!dpy || !eglInitialize(dpy, NULL, NULL) || !eglBindAPI(0x30A0)) continue;
        P ctx = eglCreateContext(dpy, NULL, NULL, (const int[]){0x3098, 3, 0x30FB, 1, 0x3038});
        if (!ctx || !eglMakeCurrent(dpy, NULL, NULL, ctx)) continue;
        const char *name = (const char *)glGetString(0x1F01);
        printf("device %d: %s, %s\n", d, name, (const char *)glGetString(0x1F02));
        ok = !strstr(name, "llvmpipe") || getenv("GPU_LOAD_SOFTWARE");
    }
    if (!ok) return puts("no GPU: only software renderers"), 1;
    const unsigned s = glCreateShader(0x91B9), p = glCreateProgram();
    glShaderSource(s, 1, &kSource, NULL), glCompileShader(s), glAttachShader(p, s), glLinkProgram(p);
    int linked = 0;
    glGetProgramiv(p, 0x8B82, &linked);
    if (!linked) return puts("the shader does not compile"), 1;
    glUseProgram(p);
    unsigned b;
    glGenBuffers(1, &b), glBindBuffer(0x90D2, b), glBufferData(0x90D2, N * 4L, NULL, 0x88E9), glBindBufferBase(0x90D2, 0, b);
    unsigned rounds = 64;
    unsigned long runs = 0, wrong = 0;
    static unsigned want[N];
    unsigned wantRounds = 0;
    double said = now(), work = 0;
    for (const double end = now() + seconds; now() < end;) {
        const double t = now();
        glUniform1ui(0, rounds), glDispatchCompute(GROUPS, 1, 1), glMemoryBarrier(0x200), glFinish();
        const double took = now() - t;
        const unsigned *v = glMapBufferRange(0x90D2, 0, N * 4L, 1);
        if (!v || glGetError()) return puts("\nRESULT: FAIL, the GPU stopped"), 1;
        if (wantRounds != rounds) { // a sample of the threads, on the CPU
            for (unsigned i = 0; i < N; i += 257) {
                unsigned x = i * 2654435761u + 1u;
                for (unsigned r = 0; r < rounds; ++r) x ^= x << 13, x ^= x >> 17, x ^= x << 5;
                want[i] = x;
            }
            wantRounds = rounds;
        }
        for (unsigned i = 0; i < N; i += 257) wrong += v[i] != want[i];
        glUnmapBuffer(0x90D2);
        ++runs, work += (double)N * rounds;
        if (took < 0.01 && rounds < 1u << 18) rounds *= 2; // short enough that the desktop and the kernel's timeout don't mind
        if (busy < 100) usleep((useconds_t)(took * 1e6 * (100 - busy) / busy));
        if (now() - said > 5) said = now(), printf("%lu runs of %u rounds, %.2f ms each, %lu wrong\n", runs, rounds, took * 1e3, wrong), fflush(stdout);
    }
    printf("RESULT: %s, %lu runs, %lu wrong, %.1f billion rounds/s\n", wrong ? "FAIL" : "PASS", runs, wrong, work / seconds / 1e9);
    return wrong != 0;
}
