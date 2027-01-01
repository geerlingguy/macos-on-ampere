# HPL (Linpack) on macOS

How we ran HPL 2.3 on macOS 27.2.1 on the Thelio Astra with 48, 64 and 126 CPUs (M11), and what it measured. macOS here has no compiler, MPI or Homebrew, so HPL is cross-built on Linux. It runs as one MPI rank and gets its threads from the BLAS: Apple's Accelerate, which works on the Neoverse N1, or OpenBLAS, which is faster here, above all with more than 64 threads.

This differs from [geerlingguy/top500-benchmark](https://github.com/geerlingguy/top500-benchmark), which uses OpenMPI with OpenBLAS and one rank per core. The HPL sources are the same, but the numbers are not directly comparable.

## What is in `bench/hpl/`

| File | What |
|---|---|
| `build.sh` | Downloads HPL 2.3 from netlib, checks its SHA-256, compiles it for `arm64-apple-macos27` and links `xhpl` |
| `build-openblas.sh` | Downloads OpenBLAS 0.3.34, checks its SHA-256, compiles its double-precision part for macOS with zig and links the same HPL to it as `xhpl-openblas` |
| `include/` | The few C library declarations HPL needs, standing in for Apple's SDK headers, which we don't have on Linux |
| `mpi1.c`, `include/mpi.h` | MPI for one rank. With a 1 × 1 process grid HPL sends no messages; a send or receive would abort with a message |
| `libSystem.tbd`, `Accelerate.tbd` | The libraries `xhpl` links to on the Mac, so `ld64.lld` can link without the SDK |
| `HPL.dat` | The input: N = 40000, NB = 256, P = Q = 1 |

HPL itself is not in this repo. Its license (BSD-style, with an advertising clause) asks that materials mentioning it acknowledge the University of Tennessee's Innovative Computing Laboratory: *This product includes software developed at the University of Tennessee, Knoxville, Innovative Computing Laboratory.*

## Step by step

1. Boot macOS with more than 32 CPUs and the desktop, from the repo on the Linux host (see [HARNESS.md](HARNESS.md#test-loop)):

   ```bash
   harness/astra-build
   harness/astra-gpu
   harness/astra-pack --macos --desktop --cpus 64
   harness/astra-cycle NAME build/efi '^ALL-DONE=42|panic\(cpu' 14400 &
   harness/astra-desktop    # once macOS answers on ssh
   ```

2. Build HPL on the Linux host. It needs `clang`, `ld64.lld` and `curl`, the same as `malum/altra-setup/build-tools.sh`:

   ```bash
   bench/hpl/build.sh build/hpl
   ```

3. Copy it to the Mac, into the desktop user's home:

   ```bash
   ssh root@astra-macos 'mkdir -p /Users/astra/hpl'
   scp build/hpl/xhpl build/hpl/HPL.dat root@astra-macos:/Users/astra/hpl/
   ssh root@astra-macos 'chown -R astra:staff /Users/astra/hpl'
   ```

   The Mac's disk keeps it across boots, so this is needed only once.

4. On the Mac, open Terminal and Activity Monitor (Window > CPU History shows every core), then run:

   ```bash
   cd ~/hpl
   ./xhpl
   ```

   It prints the parameters, then about 80 s later the result line and `PASSED`. For a longer run that fills the graphs for about 9 minutes, change the line `40000        Ns` in `HPL.dat` to `80000` (51 GB of RAM).

From the Linux host the same run is `ssh root@astra-macos 'cd /Users/astra/hpl && ./xhpl'`. Don't use `nohup` there: on this system it fails with `can't detach from console` and HPL never starts.

### With OpenBLAS

[OpenBLAS](https://github.com/OpenMathLib/OpenBLAS) 0.3.34 (BSD-3-Clause, not in this repo) has kernels and block sizes for the Neoverse N1. It needs more of the macOS headers than ours, so it is compiled with zig, which brings them; zig 0.17.1 is the version we used. After `bench/hpl/build.sh build/hpl`:

```bash
ZIG=/path/to/zig bench/hpl/build-openblas.sh build/hpl
scp build/hpl/xhpl-openblas root@astra-macos:/Users/astra/hpl/
ssh root@astra-macos 'cd /Users/astra/hpl && OPENBLAS_NUM_THREADS=126 ./xhpl-openblas'
```

The build options are `TARGET=NEOVERSEN1`, `OSNAME=Darwin`, `USE_THREAD=1` with pthreads, `NUM_THREADS=128`, static, double precision only and without LAPACK. macOS reserves register x18; in the linked code only the function prologues and epilogues that save and restore it touch it.

N = 160000 needs 205 GB of RAM and N = 232000 needs 431 GB (401 GiB), so the second needs `astra-pack --ram=500`.

## Results

macOS 27.2.1 (26B131), `--desktop`, 256 GiB for macOS, branch `m11-cpus`. 48 CPUs: boot `m11-desk48-20261218-091904`; 64 CPUs: boot `m11-desk64-20261218-101219`, with the copy-window patch (commit 5814c55). Other processes used about 4 cores during the runs (`imagent`, `axassetsd`, WindowServer).

| CPUs | N | NB | P × Q | Time | Gflops | Scaled residual |
|---|---|---|---|---|---|---|
| 48 | 2000 | 256 | 1 × 1 | 0.08 s | 68.6 | 4.12e-03 PASSED |
| 48 | 40000 | 256 | 1 × 1 | 76.45 s | 558.1 | 7.77e-04 PASSED |
| 48 | 80000 | 256 | 1 × 1 | 535.37 s | 637.6 | 6.07e-04 PASSED |
| 64 | 80000 | 256 | 1 × 1 | 443.06 s | 770.4 | 5.81e-04 PASSED |

### 126 CPUs, and OpenBLAS (2026-12-24)

Boots: A is `cores126-desk-20261224-020401`, B `cores126-ram500-desk-20261224-040223`, C `cores126-ram500b-desk-20261224-060018`, E `cores126-ram500c-desk-20261224-084355`, all with 126 CPUs, D `cores-fallback64b-20261224-054412` with 64. NB = 256 and 1 × 1 as above, one run each unless listed twice.

| Boot | CPUs | RAM | BLAS | Threads | N | Time | Gflops | Scaled residual |
|---|---|---|---|---|---|---|---|---|
| A | 126 | 256 GiB | Accelerate | 126 | 80000 | 758.73 s | 449.9 | 6.32e-04 PASSED |
| B | 126 | 500 GiB | Accelerate | 126 | 80000 | 875.50 s | 389.9 | 6.32e-04 PASSED |
| B | 126 | 500 GiB | Accelerate | 64 | 80000 | 412.66 s | 827.2 | 5.81e-04 PASSED |
| B | 126 | 500 GiB | Accelerate | 126 | 40000 | 65.16 s | 654.8 | 7.89e-04 PASSED |
| B | 126 | 500 GiB | Accelerate | 64 | 40000 | 60.73 s | 702.6 | 7.05e-04 PASSED |
| B | 126 | 500 GiB | OpenBLAS | 126 | 40000 | 37.65 s | 1,133.4 | 4.74e-03 PASSED |
| C | 126 | 500 GiB | OpenBLAS | 126 | 40000 | 41.61 s | 1,025.3 | 4.74e-03 PASSED |
| B | 126 | 500 GiB | OpenBLAS | 126 | 80000 | 244.92 s | 1,393.7 | 4.48e-03 PASSED |
| D | 64 | 256 GiB | OpenBLAS | 64 | 80000 | 335.21 s | 1,018.3 | 4.48e-03 PASSED |
| B | 126 | 500 GiB | OpenBLAS | 126 | 160000 | 1798.83 s | 1,518.0 | 3.36e-03 PASSED |
| C | 126 | 500 GiB | OpenBLAS | 126 | 232000 | 4973.90 s | 1,673.7 | not verified, see below |
| E | 126 | 500 GiB | OpenBLAS | 126 | 232000 | 5020.32 s | **1,658.2** | 4.25e-03 PASSED |

**Accelerate, not the kernel patch, held 126 CPUs back.** On the same boot, Accelerate got 827 Gflops with `VECLIB_MAXIMUM_THREADS=64` and 390 with all 126 threads, and OpenBLAS 1,394 with 126. At N = 80000 OpenBLAS gains 37% from 64 to 126 CPUs.

What else was measured on boot B:

- **More RAM did not help by itself:** 390 Gflops with 500 GiB and 450 with 256 GiB, N = 80000 in 51 GB both times (`top` and `sample` ran for a few seconds during the 500 GiB one).
- **The clock holds.** Fused multiply-adds in registers only: 24.0 Gflops on one thread, 23.9 each on 126, 3,015 together.
- **64 threads already use all the memory bandwidth:** 188 GB/s reading with 64 threads and with 126.
- **Accelerate with 126 threads:** both processor sets equally busy, 1 to 3% system time, 25 to 60% idle. A `sample` shows threads in dgemm's inner loop or waiting for work. It did only 5.3 Gflops per second of CPU time, against 11.5 for OpenBLAS, and heated the DIMMs more (91 °C against 77 °C at N = 80000). That fits blocking that is wrong for this CPU's caches, so it goes to memory more often, but we didn't measure cache misses.

At 126 CPUs the theoretical peak is 3,024 Gflops, so 1,658 is 55%.

N = 232000 fills 401 GiB, without swapping. The first run (boot C) was solved at 1,674 Gflops, but its answer was not verified: the script on the Linux host that ran it over ssh was stopped after 2 hours, during HPL's residual check, and HPL lost its output. The second (boot E) ran in the background on the Mac with its output in a file there, and passed at 1,658. The whole program took 2 h 1 min: 18 min to generate the matrix, 84 to solve, 19 to check. The SoC reached 83 °C and the hottest DIMM (C1) 91 °C, against 93 °C in the first run.

Average power, measured by the owner:

| CPUs | BLAS | N | Gflops | Power | Gflops/W |
|---|---|---|---|---|---|
| 64 | Accelerate | 80000 | 770.4 | 291 W | 2.65 |
| 126 | OpenBLAS | 160000 | 1,518.0 | 475 W | 3.20 |
| 126 | OpenBLAS | 232000 | 1,658.2 | 482 W | 3.44 |

### The run that fills the RAM, in full

HPL's complete output on boot E. Its clock is Pacific time: the program ran from 14:48:03 to 16:49:11 UTC and the solve from 15:06:21 to 16:30:01 UTC.

```
================================================================================
HPLinpack 2.3  --  High-Performance Linpack benchmark  --   December 2, 2018
Written by A. Petitet and R. Clint Whaley,  Innovative Computing Laboratory, UTK
Modified by Piotr Luszczek, Innovative Computing Laboratory, UTK
Modified by Julien Langou, University of Colorado Denver
================================================================================

An explanation of the input/output parameters follows:
T/V    : Wall time / encoded variant.
N      : The order of the coefficient matrix A.
NB     : The partitioning blocking factor.
P      : The number of process rows.
Q      : The number of process columns.
Time   : Time in seconds to solve the linear system.
Gflops : Rate of execution for solving the linear system.

The following parameter values will be used:

N      :  232000 
NB     :     256 
PMAP   : Row-major process mapping
P      :       1 
Q      :       1 
PFACT  :   Right 
NBMIN  :       4 
NDIV   :       2 
RFACT  :   Crout 
BCAST  :  1ringM 
DEPTH  :       1 
SWAP   : Mix (threshold = 64)
L1     : transposed form
U      : transposed form
EQUIL  : yes
ALIGN  : 8 double precision words

--------------------------------------------------------------------------------

- The matrix A is randomly generated for each test.
- The following scaled residual check will be computed:
      ||Ax-b||_oo / ( eps * ( || x ||_oo * || A ||_oo + || b ||_oo ) * N )
- The relative machine precision (eps) is taken to be               1.110223e-16
- Computational tests pass if scaled residuals are less than                16.0

================================================================================
T/V                N    NB     P     Q               Time                 Gflops
--------------------------------------------------------------------------------
WR11C2R4      232000   256     1     1            5020.32             1.6582e+03
HPL_pdgesv() start time Thu Dec 24 07:06:21 2026

HPL_pdgesv() end time   Thu Dec 24 08:30:01 2026

--------------------------------------------------------------------------------
||Ax-b||_oo/(eps*(||A||_oo*||x||_oo+||b||_oo)*N)=   4.25106618e-03 ...... PASSED
================================================================================

Finished      1 tests with the following results:
              1 tests completed and passed residual checks,
              0 tests completed and failed residual checks,
              0 tests skipped because of illegal input values.
--------------------------------------------------------------------------------

End of Tests.
================================================================================
```

### The first 64-CPU run in full


```
T/V                N    NB     P     Q               Time                 Gflops
--------------------------------------------------------------------------------
WR11C2R4       80000   256     1     1             443.06             7.7042e+02
HPL_pdgesv() start time Fri Dec 18 08:25:21 2026

HPL_pdgesv() end time   Fri Dec 18 08:32:44 2026

--------------------------------------------------------------------------------
||Ax-b||_oo/(eps*(||A||_oo*||x||_oo+||b||_oo)*N)=   5.80505378e-04 ...... PASSED
```

The other parameters, the same for all runs: PMAP row-major, PFACT Right, NBMIN 4, NDIV 2, RFACT Crout, BCAST 1ringM, DEPTH 1, SWAP mix (threshold 64), L1 and U transposed, EQUIL yes, ALIGN 8.

For scale: each Neoverse N1 core at 3.0 GHz has two 128-bit FMA units, 8 double-precision flops a cycle, so 24 Gflops. 48 cores peak at 1,152 Gflops (637.6 is 55%), 64 at 1,536 (770.4 is 50%). Before HPL, a plain `cblas_dgemm` of 2000 × 2000 ran at about 495 Gflops, using about 21 cores' worth of CPU time.

Temperatures from the BMC (`ipmitool sdr type Temperature`, read-only) during the N = 80000 runs: at 48 CPUs SoC 70-72 °C, hottest DIMM 90 °C (C1), voltage regulators 55-59 °C; at 64 CPUs SoC 68 °C, DIMMs 64-65 °C. All read `ok`; their upper-critical threshold is 105 °C. The BMC runs the fans by itself (FAN1 1,200-1,400 RPM). They speed up and slow down every few seconds under HPL, which alternates a short single-threaded panel step with the large multi-threaded update; the BMC's Redfish offers no fan-curve setting.
