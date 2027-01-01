<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# vma2 kernelcache notes (26B131)

Static analysis of the kernelcache that Malum's `extract_ipsw.py` takes from `UniversalMac_27.2.1_26B131_Restore.ipsw`. The patches described here have been booted on the Astra. Addresses are unslid kernel virtual addresses; file offset = address - `0xfffffe0007004000`.

## Physical address size: needs a patch

XNU sets `TCR_EL1` to a constant, `0x000800226511a511`. Its IPS field (bits 34:32) is `0b010`, a 40-bit physical address limit. The Astra's main DRAM starts at `0x80000000000` (44 bits), the GIC and UART at `0x100000000000` and up (45 bits), and ECAM reaches the top of 46 bits. Mapping any of them would raise an address size fault.

The CPU supports 48 bits (`ID_AA64MMFR0_EL1.PARange` = 5). XNU reads that register at this point but tests only the ASID size. Changing IPS to `0b101` (48 bits) takes four edits:

| Address | Original | Patched |
|---|---|---|
| `0xfffffe0009ed4290` | `f2c00441` (`movk x1, #0x22, lsl #32`) | `f2c004a1` (`movk x1, #0x25, lsl #32`) |
| `0xfffffe00078a4700` | `0x000800226511a511` | `0x000800256511a511` |
| `0xfffffe00078a4778` | `0x000800226511a511` | `0x000800256511a511` |
| `0xfffffe00078a4688` (`pmap_pt_attr_4k`) | `0x0008002265112511` | `0x0008002565112511` |

The data words matter because the kernel compares `TCR_EL1` with a stored value on address space switches and reloads it if they differ. The last one is for processes with 4 KB pages, which only x86_64 programs use here. The first scan looked only for the 16 KB value and missed it, and a CPU that switched to an x86_64 process hung ([ROSETTA.md](ROSETTA.md)). A scan for both page sizes finds these three stored copies and no others.

Booted in `m2-stub1-20261216-181316`: XNU issued an `hvc` from a kernel virtual address, so its MMU was on with its code above `0x80000000000`. Its UART and GIC mappings above `0x100000000000` work too (`m3-vgic1-20261216-202610`).

Other possible limits checked:

- The early page table code masks block addresses to 48 bits.
- Code that appears to read addresses from page table entries keeps 46 bits. The highest Astra address, the end of ECAM segment 0, is exactly 2^46, so everything fits.
- The 40- to 42-bit masks inspected round allocation sizes. The 26-bit field extracts are Poly1305.

Not ruled out: limits in tables or shifts this scan doesn't recognize, and drivers that assume 40-bit DMA.

## Console: PL011 setup must be skipped

XNU's PL011 init (`0xfffffe000a7f9a24`) writes only UARTCR (`0x30`) and UARTLCR_H (`0x2c`). The Astra's console is an SBSA UART, which has neither register. `pack_altra.py` makes the function return at once. Output then continued past this point (`m3-watch4-20261216-201355`).

## Interrupts: Group 0 goes through EL2

XNU takes its timer as a GIC Group 0 FIQ and writes `ICC_BPR0_EL1` and `ICC_IGRPEN0_EL1`. On Altra, Group 0 belongs to the EL3 firmware, and XNU stopped there. The EL2 stub sets `HCR_EL2.IMO` and `FMO`, so XNU uses the CPU's virtual GIC interface, and passes each physical interrupt on through a list register. With that, XNU printed its first console output (`m3-vgic1-20261216-202610`).

## Hypervisor devices at fixed addresses

`AppleVirtualPlatform` maps `0x30010000`, `0x4ffff8` and registers from `0x400000`, where Apple's hypervisor puts devices. On Altra the first read raised an SError. `pack_altra.py` makes all three functions return their "mapping failed" value.

## CPU limit: 32 in Apple's kernel, 128 in ours

Apple's kernel stops at 32 CPUs. `xnu_cpus.py` raises that to 64, and `xnu_psets.py` to 127. 128 also needs `xnu_ticket.py`; the desktop runs on it (`c128-128-20261225-031635`).

`cpu_to_processor()` indexes a table at `0xfffffe000abe5a58` with 16-byte entries. The next variable the code references is `0x200` bytes later, so the table holds at most 32 entries. All 32 work (`m6-smp32-plain-20261216-235630`). `--cpus` above 32 enlarges it and every other per-CPU array; see below.

### Beyond 32 (M11)

Apple has published no source for the kernel we boot (`xnu-13432.41.4~25`; the newest tag in [apple-oss-distributions/xnu](https://github.com/apple-oss-distributions/xnu) is `xnu-12377.121.6`, macOS 26). The Kernel Debug Kit for 26B131 has the same kernel, `kernel.release.vmapple`, with symbols and DWARF. Its code and data equal ours at fixed offsets: `__TEXT_EXEC` +`0x2bc8000`, `__DATA_CONST` +`0x6fc000`, `__DATA` +`0x2ec0000` (94-95% of bytes equal; the rest are ADRP immediates and our patches). The KDK stays outside the repo; only addresses and sizes are taken from it.

Limits:

- **64:** the scheduler's CPU sets are one 64-bit word; xnu asserts `MAX_CPUS <= 64` (`osfmk/kern/processor.h`, 12377). More need a second set; see [Past 64](#past-64-a-second-processor-set).
- **48:** CPU copy windows take 4 pages of 16 KiB per CPU in the 3 MiB from `0xfffffffbffd00000` to the top of kernel space. More needs that base moved.
- Our configuration (`VMAPPLE`) uses the Clutch scheduler, so no structure has an array of `MAX_CPUS` inside it (the Edge scheduler's `processor_set` does).

Every global and local array of 32 in the DWARF, sorted by hand. The ones indexed by CPU (KDK address, then ours):

| Array | Entry | KDK | Ours | Code references |
|---|---|---|---|---|
| `CpuDataEntries` | 16 B | `0xfffffe0007d25a58` | `0xfffffe000abe5a58` | 45 in 39 functions |
| `topology_cpu_array` | 136 B | `0xfffffe00072341c8` | `0xfffffe00079301c8` | none: one pointer, `topology_info.cpus` |
| `processor_array` | 8 B | `0xfffffe0007235628` | `0xfffffe0007931628` | 48 in 19 |
| `zone_bool_gen` | 48 B | `0xfffffe0007d98350` | `0xfffffe000ac58350` | 2 in 2 |
| `lck_mcs_array` (128 = 32 << 2) | 64 B | `0xfffffe0007cf0000` | `0xfffffe000abb0000` | 19 in 9 |
| `_kind_track_by_cpu` | 4 B | `0xfffffe00071a0054` | `0xfffffe000789c054` | 4 in 2 |

Plus one local, `kind_by_cpu[32]` in `recount_startup`. Two arrays of 32 are bounded and need nothing: `tcp_timer_cpus` (`tcp_timer_advanced_init` caps the number of TCP timer lists at 32, and `tcp_timer_advanced_add` hashes into them), and `vmpt_ring`, a ring of 32 slots (index `& 0x1f`). The MCS lock ID keeps the CPU in 14 bits (mask `0xfffc`), and its `& 0x1f` picks one of 32 hash heads, so locks need nothing either. References were found per function with registers tracked from each ADRP (scratchpad `m11/track.py`); a window of a few instructions after the ADRP missed several, because ADRPs are hoisted out of loops.

Two ADRPs are shared between `CpuDataEntries` and a neighbor, so they can't simply be repointed. Room for the grown arrays, 23 KiB at 48 CPUs or 31 KiB at 64: `internal_call_storage`, a pool of 768 thread calls (96 KiB, zero in the image, 7 references). Its start-up loop puts all 768 on a free list; stopping at 384 leaves the top 48 KiB unused.

CPU-count constants (every 32 and 31 in the functions above, the topology and CPU start code): `ml_parse_cpu_topology` loads 32 as the default for `cpus=` (`0xfffffe00074e1f44` in the KDK), and `register_and_init_prng` passes 32 to corecrypto as the number of generators (`0xfffffe0007c7fd80`); corecrypto's context has no per-generator storage (`cckprng_ctx`, 0x1080 bytes). The rest are string lengths, priorities and flags.

`malum-xlate/xnu_cpus.py` does this when `--cpus` is above 32. It halves `internal_call_storage` (384 thread calls instead of 768; the kernel's own count says how many it made) and puts the six arrays, sized for 64 CPUs, in the freed 48 KiB. It repoints 89 code sites (an ADRP and the instruction that adds the low bits; several references share a site) and `topology_info.cpus`, raises the PRNG's generator count to 64, and makes `recount_startup` read 0 for each CPU's kind instead of reading past its 32-entry local. One bound was in assembly, which the constant search missed: the reset handler searches `CpuDataEntries` up to `MAX_CPUS * 16` bytes (`add x3, x1, #0x200`, now `#0x400`). Without it CPU 32 never started (`m11-cpus1`). Every ADRP to an array's page that is not in the table was followed forward and none reaches into an array or one past its end; the same scan finds all 27 `processor_array` sites in the table.

33, 40 and 48 CPUs boot to a login (`m11-cpus2` to `m11-cpus4`), and the M6 memory test passes at 48 (`m11-m6-48`): 48 and 96 jobs of 1 GiB each, every checksum the same, 96 in 154 s against 205 s at 32 CPUs. Untested: whether 384 thread calls are always enough; running out panics (`_internal_call_allocate`).

**49 to 64.** pmap gives each CPU 4 copy windows, 16 KiB pages it maps physical memory through for `bcopy_phys`, `bzero_phys` and `ml_phys_read`/`write`. A window's address is `0xfffffecfffd00000 + (index << 14 | cpu << 16)`, in 3 MiB under the top of kernel space: room for 48 CPUs. Above 48, `xnu_cpus.py` changes the 6 places that build that address to `index << 20 | cpu << 14` and the bounds from 4 windows to 3, so the same 3 MiB holds 3 windows for each of 64 CPUs. A copy uses at most 2 windows, and an interrupt reading physical memory during one a third. 64 CPUs pass the M6 memory test (`m11-m6-64`: 64 and 96 jobs of 1 GiB, every checksum the same, 96 in 124 s) and run the desktop and HPL (`m11-desk64`).

**The CPU number programs see.** The kernel puts each CPU's number into the low 12 bits of `TPIDR_EL0`, and libraries use it to pick a per-CPU slot. macOS's malloc notes in each chunk of memory which slot owns it: the number plus 1, in 6 bits (`xca_alloc_idx` in `src/xzone_malloc/xzone_malloc.h`, libmalloc 812.100.31). A chunk of CPU 64 is marked as CPU 0's, so when CPU 64 is done with it, malloc doesn't take it back and never uses it again. On 128 CPUs, 4 threads that allocate and free 3 MB per round held 4.9 GB after 800 rounds. It is also why the desktop's renderer held 30 GB after 4 hours. The same program stays under 10 MB when its threads see a number up to 62. Above 63 CPUs, `xnu_cpus.py` therefore changes the two masks that make the value, in `ml_parse_cpu_topology` and `ml_processor_register`, from `0xfff` to `0x1f`: programs see the number modulo 32. The kernel never reads it back. In macOS 27.2.1, malloc and libdispatch only pick a slot with it, which has to work when two threads share one, because a thread can change CPUs at any time. `pthread_cpu_number_np` returns 0 to 31 too. With the change (`malloc-cpu-1-20261225-164943`) the same program holds 12 MB, the renderer stays at 215 MB, and Geekbench's multi-core score is 28,849 instead of 17,230 ([BENCHMARKS.md](BENCHMARKS.md#64-against-128-cores)).

**Fewer malloc lists above 63 CPUs.** malloc keeps a list of free memory for each of 241 kinds of allocation and each CPU. A program sets them all up when it starts, 1.5 MB with 128 CPUs, and `fork()` locks and unlocks each. In a program changed with lldb, fork and exit took 6.9 ms with 128 slots, 1.7 with 16 and 1.0 with 2. malloc can also keep one list per CPU cluster. Its boot argument for that, `malloc_xzone_slot_config=1`, does nothing here (`snappy-1`): programs read boot arguments only on a development kernel. So the hook that also fixes Rosetta's timer changes the instruction that picks the setting in memory, when the page of the shared cache is read (`malloc_slots.h`). The Altra has no clusters, so above 63 CPUs `xnu_cpus.py` (`SLOT_PATCHES`) tells programs of 16: the count in the commpage, and the CPU number modulo 16 in the cluster bits of `TPIDR_EL0` (12 to 19). The kernel itself keeps its one cluster, and `hw.ncpu` stays right. 8 clusters were worse (`snappy-9`): `fork` and exit took 1.23 ms, but 128 threads that allocate at once managed 77 million allocations a second instead of 112 to 129.

**corecrypto's return-address instructions.** The shim rewrites the pointer authentication the N1 lacks as pages are read, except in `libcorecrypto`, whose self-test reads its own code. There it emulated each instruction: 80 million in 395 s (`snappy-3-trapstat`), and SHA-256 of 64 bytes took 7.85 us. The boot argument `fips_mode=64` turns that self-test off, and the shim then rewrites corecrypto too: 0.27 us (`snappy-4`). `pack_altra.py` adds it.

### Past 64: a second processor set

The scheduler keeps sets of CPUs as one 64-bit word (`cpumap_t`): `cpu_bitmask`, `recommended_bitmask`, `cpu_state_map[]` and others in `processor_set`, set with `1ULL << cpu_id` on the global CPU number. On arm64 a shift by 64 wraps to 0, so CPU 64 gets CPU 0's bit. Widening the words needs a kernel built from source. But the words belong to a processor set, so `malum-xlate/xnu_psets.py` gives the kernel, built with `MAX_PSETS = 1`, a second one: CPUs 0 to 63 stay in set 0, CPUs 64 and up go to set 1, and the two CPUs that share a bit are never in the same word. `--cpus` above 64 uses it. `--cpus 64 --pset-split 32` puts 32 CPUs in each set, to try the second set before any two CPUs share a bit. Without either, the output has none of this.

What it changes:

- **Memory:** the arrays for 128 CPUs and the two sets go into the freed half of `internal_call_storage` and into half of the kernel's message buffer (`smsg_bufc`, now 64 KiB).
- **The second set:** `sched_num_psets` is 2 from the start, `sched_init` calls our code, which sets up set 1 as `processor_bootstrap` does set 0, and `ml_bootstrap_processors` puts each CPU into its set. Our code (118 instructions) takes the last page of FairPlayIOKit's code, which never runs here.
- **From a bit back to a CPU:** 14 places load `processor_array[bit]`; they now add 64 for set 1. The loop that wakes idle CPUs from a global mask signals both CPUs of a bit; a signal too many does nothing.
- **CPU masks on the stack:** `ledger_tab_settle` and `pmap_tte_remove` wait for other CPUs through a one-word mask, and would miss some. They now check each CPU.
- **Stealing:** with two sets `thread_select` tries to steal a thread from the other, but Clutch's function for that is a stub that returns with the set locked, and the caller locks it again. The patch takes the path for one set, so a thread changes sets only when it wakes up.
- **CPU list:** `ml_parse_cpu_topology` shifts a one-word mask right once per CPU of the DeviceTree and stopped at 64 (`cores96-20261224-013610`: `hw.activecpu: 64` with `cpus=96`). The shift now keeps the top bit.
- **Copy windows:** 3 for each of 128 CPUs, at `0xfffffecfff600000 + (index << 21 | cpu << 14)`, below the 3 MiB they had. `kmem_init`'s reservation and `pmap_enter_options`' range check follow.
- **Other bounds:** the reset handler and the EL2 stub search 128 CPUs, the PRNG gets 128 generators, and ticket locks never use the hypervisor's wait call, whose mask is one word (our stub doesn't offer it).

Limits: the kernel's ticket locks stop at 127 CPUs ([below](#128-ticket-locks-in-steps-of-1)). The masks of online and recommended CPUs are global and still one word, so CPUs must stay powered on and recommended. Three places still turn a bit of such a mask, or of a narrower one, into `processor_array[bit]`: `thread_setrun` (`0xfffffe0009f5a9c4`) picks a CPU of set 0, which is valid; `pulled_thread_queue_flush` (`0xfffffe0009f5f0c0`) would mark CPU n as down instead of n + 64 when a CPU stops being recommended; and `sfi_timer_global_off` (`0xfffffe0009f66e18`), whose mask has 32 bits, interrupts CPU n mod 32 when Selective Forced Idle is on, also with 64 CPUs or fewer. Before the first boot, the patched scheduler, ledger and pmap functions were run in user space with 126 made-up CPUs.

It boots with 64 CPUs as 32 + 32 (`cores64-split32-20261224-012252`), 96 (`cores96b-20261224-014511`) and 126 (`cores126-20261224-015403`), and runs the desktop on 126 (`cores126-desk-20261224-020401`). Every checksum of the M6 jobs was right, and 126 loops keep all 126 CPUs busy. HPL with OpenBLAS gains 37% from 64 to 126 CPUs (1,018 to 1,394 Gflops at N = 80000). With Apple's Accelerate it loses: 390 to 450 Gflops with 126 threads, but 827 with 64 threads on the same 126-CPU boot. So the library held HPL back, not this patch ([HPL.md](HPL.md)).

Work inside the kernel does get slower with more CPUs. 96 checksum jobs through pipes took 159 s on 96 CPUs against 128 s on 64, most of it system time. Touching new memory for the first time (one process, one page fault per 16 KiB) runs at 7 to 10 GB/s with 64 threads and 3.1 to 3.3 with 126 (`cores126-ram500-20261224-035117`, `cores126-ram500-desk-20261224-040223`), nearly all of it system time; with 32 threads it was 19.5. The normal 64-CPU kernel shows 6.2 with 64 threads, so it is slow without the second set too; whether the set adds to it was not measured. macOS still starts all cores by default (since 2026-12-25), because heavy computing gains more. `--cpus 64` goes back to one processor set. Not tested: longer than about 2 hours, sleep, and most apps.

### 128: ticket locks in steps of 1

128 CPUs with this patch ran the desktop, checksums and benchmarks for 76 minutes without a panic or lock timeout (`c128-128-20261225-031635`), and 126 with it passed a short test (`c128-126patch-20261225-025601`). A ticket lock holds the ticket being served and the next one, a byte each. This kernel can run under a hypervisor that puts waiters to sleep (`CONFIG_PV_TICKET`), so bit 0 of the first byte is a flag, tickets go up in steps of 2, and there are 128 of them. With 128 CPUs, one holding a lock and 127 waiting, the two numbers are equal again and the lock looks free to the functions that only check it.

`xnu_psets.py` already keeps the flag from being used, so `malum-xlate/xnu_ticket.py` changes the steps to 1, which gives 256 tickets. It changes 54 instructions, each checked first:

| Change | Places |
|---|---:|
| Take a ticket: add 1, not 2 | 16 |
| Unlock: add 1, not 2 | 7 |
| A lock that starts out held: next ticket 1, not 2 | 5 |
| Compare all 8 bits, not the upper 7 | 23 |
| Waiting: next in line at a distance of 1, not 2 | 2 |
| Never clear bit 0 after waiting | 1 |

Code that only runs with the flag on keeps its steps of 2. `--cpus` above 127 applies the patch; `--ticket-patch` applies it with fewer. Up to 127 without that option, the kernel is as before, byte for byte.

`tests/ticket_locks.c` runs the lock functions of the real kernel image in user space. With 128 tickets out, the unpatched ones say a held lock is free; the patched ones are right up to 255. Threads lock correctly too, 128 and 200 at once, and undoing any one change makes a test fail. The unpatched locks also pass with 128 threads, which never check a lock from outside, and fail with 200. So a 128-CPU boot without the patch might seem fine.

The patch is [#150](https://github.com/geerlingguy/macos-on-ampere/pull/150) by YeetTeamYT, after their [xnu-128core](https://github.com/YeetTeamYT/xnu-128core). S0CT's [#145](https://github.com/geerlingguy/macos-on-ampere/pull/145) proposed the same steps of 1 first, and found the `--watch` fix for 92 to 127 CPUs.

Without the second set, the other 64 cores could still run a second operating system beside macOS, each on its own CPUs and memory ([M11](MILESTONES.md#m11--more-than-32-cores-after-the-desktop), path 2, dropped).

## CPU identity: redistributor index

The kernel matches the running CPU to its DeviceTree entry on `MPIDR_EL1[15:0]` (for example at `0xfffffe000a0ab028`), the reset path uses only bits 7:0 (`0xfffffe0009ed0410`), and the GIC driver matches redistributors on 16 bits (`0xfffffe000a7f7b24`). Altra cores differ in Aff2 (bits 23:16), so those bits repeat.

The stub therefore gives each CPU the index of its redistributor (0-127; the boot CPU is 36) through `VMPIDR_EL2`, and the DeviceTree uses the same IDs. EL2 reads each redistributor's `GICR_TYPER` to turn an ID back into the real MPIDR for PSCI `CPU_ON` and for interrupts between CPUs, whose register writes it traps. Three patches make the GIC driver compute a redistributor's address from the ID instead of searching by affinity (`GICR_PATCHES` in `pack_altra.py`).

Two more things each CPU needs:

- The same `VTTBR_EL2.VMID`. It tags TLB entries even without stage 2 translation and is unknown after reset, and broadcast TLB invalidations only reach CPUs with the same value.
- Clean caches for the data it reads before turning its MMU on, so the stub cleans that data before each `CPU_ON`.

Booted with 4, 8, 16 and 32 CPUs (`m6-smp32-plain-20261216-235630`).

## Reading a program that has run shows translated code

Malum rewrites PAC instructions in user code pages as they run, in the page cache. `md5` of such a file then differs from the disk, and copying it writes the translated code, which no longer matches its signature. Seen with `find`, `sort`, `dyld` and others (`m7-setup1-20261217-023612`). Copy programs from volumes nothing has run from.

## Screen: text mode, device memory

The loader copies UEFI's graphics mode (GOP) into `boot_args.Video`; on the Astra that is the BMC chip's VGA, 1920x1080. With several screens it takes the first one outside the GPU's memory and sets 1920x1080 there (UEFI leaves the VGA at 800x600 when the RX 6700 XT has the first screen). XNU's console choice (`0xfffffe000a7f8ed0`) starts in text mode only if `display` is 0. `serial=3` still sends the console to the UART; `astra-pack --screen` uses `serial=2`, which draws it on the screen and keeps typing on the UART.

`initialize_screen` maps the framebuffer write-combining. On the Astra that left wrong pixels all over the screen (`vga-console3-20261217-015400`). `SCREEN_PATCHES` asks for a device mapping instead.

## Real-time threads: a limit in microseconds

macOS converts counter ticks to time with the counter's real rate, 25 MHz on the Altra and 24 MHz on a Mac. coreaudiod's sound threads ask for a real-time policy (`thread_policy_set`, `THREAD_TIME_CONSTRAINT_POLICY`) of 1200 ticks, measured on the Astra. That is 50 us on a Mac and 48 us here, and the kernel refuses less than 50 us of computation (`min_rt_quantum`, `osfmk/kern/sched_rt.c` and `thread_policy.c`). So no sound output could start: `AudioDeviceStart` returned 35. The limit is 1250 ticks here: 1250 are accepted and 1248 refused. `sched_realtime_timebase_init` (`0xfffffe0009f65988`) divides the counter's rate by 20000 to get it, and `malum-xlate/xnu_clock.py` replaces the last step of that (`lsr x9, x9, #46` at `0xfffffe0009f659a0`) with `mov w9, #1200`. The check is `computation < min_rt_quantum`, so 1200 passes. It finds the place by the code around it, and packing stops if there isn't exactly one. `python3 malum-xlate/xnu_clock.py KERNELCACHE` prints it.

The policy's other checks have no such problem: the longest computation is 50 ms, 1,250,000 ticks here against a Mac's 1,200,000 (40 ms accepted, 60 ms refused), and the constraint is only compared with the computation. Booted as `rtxpro6000-mac-12`: 1200 ticks are accepted, 1199 refused, and 30 s of silence plays to its end on the card's DisplayPort and on a USB output.

## Registering IOKit classes: take OSKext's lock first

`OSMetaClass::postModLoad` (`0xfffffe000a659fbc`) looks up the kext while it still holds the lock `preModLoad` took, and the lookup (`0xfffffe000a683380`) takes OSKext's lock (`0xfffffe000ac7cb08`). Kext loading takes the two in the other order. Our NVMe driver registers its classes while other kexts load, so with several CPUs three of five boots hung right after its "Online!" line. It now takes OSKext's lock first. [pectin](https://github.com/Cosmo/pectin) found this on the Pi 5.

## x18 belongs to XNU

XNU's exception code sets x18 to 0 (`0xfffffe0009ece53c`), so any interrupt or page fault can change it. Code in the kernel must be compiled with `-ffixed-x18`. Without it, our display driver lost a loop counter and panicked (`desktop2-20261217-060551`, `desktop3-20261217-061622`).

## Displays: counted in the device tree

`IOMobileFramebuffer.framework` waits for as many displays as `arm-io` has children with `device_type` `display-subsystem` or `ext-display-subsystem`. With none, WindowServer runs without a display even though our framebuffer service is there. `pack_altra.py --desktop` adds one, as Malum does for the Pi 5.

For several monitors on the card the kext adds up to three more `ext-display-subsystem` nodes and framebuffer services before WindowServer starts, all without a monitor until Windfall finds one. `MONITOR=any` in the card's `boot.env` turns this on; it runs `windfall-nvidia serve --monitor any --desktop card` or `windfall-amdgpu --desktop card displays`. Each has its own modes, vblanks, pointer and EDID name. Boot argument `malum_displays` sets how many there are, 1 to 4 (default 4). An AMD card reaches only its DMA window in RAM, so the displays' pointer pictures are in the window's last MiB, in front of the sound's memory (`w5500-displays-1`). Two monitors work on a Radeon Pro W5500 (`w5500-displays-6`) and an RX 9070 XT (`rx9070-displays-2`); Nvidia and other AMD cards haven't run this here yet.

macOS saves an arrangement for each set of monitors. If one that it took for a TV stays dark, choose "Use as Extended Display" under "When connected to TV" in System Settings > Displays. If that doesn't help, move the `com.apple.windowserver.displays` preference files away and restart (`w5500-displays-3` to `-5`).

The kext can't ask an `IOSurface` for its ID, because no symbol for it is known. The Metal plug-in writes it into the surface's `MalumSurfaceID` property at each present, and the kext tells Windfall which surface each display shows.

## Drivers

- **GIC:** `AppleARMGICv3` matches `ARM,gicv3`.
- **PCIe:** `AppleVirtualPlatformPCIE` matches `pcie,vmapple1`.
- **USB:** Apple's own stack (`AppleUSBXHCIPCI`) runs the Astra's controller, with Malum's method: the `pcie,vmapple1` bridge gets an emulated config space with one function (`malum-kext/usb_altra.cpp`). `AppleVirtualPlatformPCIEMSIController` panics without an MSI frame, so it gets a page that looks like one. No interrupt from the controller reaches XNU, so the kext raises INTID 148 every millisecond.
- **USB Ethernet:** no driver for the AX88179. `altra-setup/usb_ethernet.c` drives it from user space through IOUSBHost, and passes frames to a virtual interface pair (`feth0`, `feth1`) through BPF. macOS doesn't count `feth0` as a network service, so the driver itself asks for DHCP, and asks again when macOS drops the address.
- **Display:** `malum-kext/iomfb_pi5.cpp` (Malum) speaks WindowServer's protocol, as a subclass of Apple's `IOMobileFramebufferLegacy`. On the Astra it draws into RAM, and `graphics_altra.cpp` copies the pixels that changed to the VGA. Two answers decide how smooth the desktop is. WindowServer needs vblanks from a clock, not only after its own swaps, or it draws every other frame while a window moves. And `SwapSetColorMatrix` has to work for a matrix that changes nothing, or Core Animation's `needs_update()` stays true and WindowServer draws an idle desktop 60 times a second.
- **GPU:** none. `graphics_altra.cpp` publishes an accelerator whose only job is to make Metal load Malum's plug-in, which draws on the CPU.
- **NVMe:** no driver personality matches an NVMe device or PCI class `0x0108`. We build Malum's `malum-kext/nvme_bcm2712.cpp` for Altra. It is injected into unused kext space and started from `bsd_init`, just before XNU looks for its root device. It polls, and starts only if the SMMU passes DMA through and the drive has the macOS drive's serial.
