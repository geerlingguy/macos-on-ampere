<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Prior art: Snapintosh (reviewed 2026-12-20)

[Snapintosh](https://github.com/Snapintosh/Snapintosh) boots macOS on a Snapdragon X2 Elite laptop. It renders the desktop on the Adreno X2-90 with its own Metal driver and shader compiler, with no software fallback.

**Licenses.** The repository is MIT, except for two parts that are off limits here ([LICENSING.md](../../LICENSING.md)):
- `compat/adreno-ib-tables.h` and its generator are GPL-2.0-only, translated from Linux's msm driver.
- A QEMU patch is GPL-2.0-or-later.

Its GPU parts are separate MIT repositories:
- [air2ir3](https://github.com/Snapintosh/air2ir3): AIR to Mesa's ir3.
- [SnapMetal](https://github.com/Snapintosh/SnapMetal): the Metal plug-in.
- [SnapAdreno](https://github.com/Snapintosh/SnapAdreno): the IOGPU and display kext.

Facts and ideas from them can be used with credit. Check each file's notice before reading its code.

**Useful to us:**
- **Imageblock kernels.** air2ir3's `COVERAGE.md` says 46 of QuartzCore's 240 functions take an imageblock (Apple tile memory), including `backdrop_capture_compute_tile_*` and the compute blurs. Core Animation avoids them, and draws the same effects with fragment pipelines (`downsample_4_frag_lph`, `narrow_blur_*_frag_lph`), when the device answers NO to `supportsFamily:` Apple1–9, to `supportsTileShaders` and to the SIMD-group queries. Our WindowServer device (`MalumV3DMetal.m`) answers YES to Apple1–4 and to every feature set, so Core Animation picks the imageblock kernels. That's the parked Safari glass bug's kernel. Answering NO on the Astra only (the Pi 5 path must stay identical) could remove that path entirely. Try it if the glass bug comes back.
- **Pacing.** They see the same 100–350 ms stalls that aren't GPU time, and their plan for a steady 60 Hz matches ours:
  - completion driven by GPU events, not a polling timer;
  - presentation at the panel's vblank (`--present-beam`);
  - WindowServer's work ahead of other clients'.
- **Large blits.** A single 4 MiB copy hung their GPU, so they split blits into chunks of at most 1 MiB, and they recover the GPU after an overrunning command buffer. Neither is needed on Polaris so far.
