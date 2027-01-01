<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# GPUs for macOS on the Astra

The cards that run macOS's desktop and apps on the Astra, and notes on each. Windfall has the [features of every card](https://github.com/geerlingguy/windfall#supported-features). To set one up, see [SETUP.md](SETUP.md#10-a-gpu-optional) and [USING-A-GPU.md](USING-A-GPU.md).

- **AMD:** `windfall-amdgpu` starts the card, the kext's `WindfallAccelerator` owns its ring, Mesa's radeonsi draws WindowServer's frames, and `WindfallMetal.bundle` gives apps Metal compute.
- **Nvidia:** `windfall-nvidia` starts the card with Nvidia's signed firmware, and Mesa's NVK and Zink draw the desktop.

## Status

| Status | Meaning |
|---|---|
| **Tested on the Astra** | Booted macOS on the Astra with the card and passed the checks in [setup, step 10](SETUP.md#10-a-gpu-optional); the bring-up log has the run |
| **Should work** | Same chip as a tested card: Windfall accepts its PCI ID and picks firmware, golden registers and shader engines from it. Untested |
| **Not supported** | Windfall refuses the PCI ID |

| Card | Chip | PCI ID (revision) | Status | Evidence |
|---|---|---|---|---|
| XFX RX 460 4 GB | Polaris 11 | `1002:67ef` (`cf`) | **Tested on the Astra** | M13, boots 1–58; `m13-polany1-20261219-193330`: radeonsi checks, GPU direct HDMI at 57 fps |
| RX 580 8 GB | Polaris 20 | `1002:67df` (`e7`) | **Tested on the Astra** | M14, `m14-580-8` (power management, Metal compute), `m14-580-11` to `-13` (radeonsi desktop on HDMI from boot), `rx580-retest-2` (HDMI and DisplayPort at once at 1080p60, apps and games); also on the Pi 5 (pectin fork, 2026-12-18 to 20) |
| Radeon Pro W5500 8 GB | Navi 14 | `1002:7341` | **Tested on the Astra** | `w5500-mac-1` to `-3`: Metal compute with textures (174 checks), Blender, llama.cpp. `w5500-displays-6`: a desktop on each of two monitors, DisplayPort and a passive HDMI adapter, at 1080p60; [details](#radeon-pro-w5500-navi-14) |
| RX 6700 XT 12 GB | Navi 22 | `1002:73df` (`c1`) | **Tested on the Astra** | M17, `navi-si-14` to `-29`: desktop on HDMI and VGA, power management, Metal compute with textures; [details](#rx-6700-xt-navi-22) |
| Radeon PRO W7700 16 GB | Navi 32 | `1002:7470` | **Tested on the Astra** | `navi32-mac-1` to `-5`: desktop on DisplayPort (passive HDMI adapter) and VGA, display modes, power management, Metal compute with textures, apps; [details](#radeon-pro-w7700-navi-32) |
| RX 9070 XT 16 GB | Navi 48 | `1002:7550` (`c0`) | **Tested on the Astra** | `navi48-mac-1` to `-4`: desktop on HDMI and VGA; `rx9070-displays-2`: two monitors at once, DisplayPort up to 4K at 60 Hz; display modes, power management, Metal compute with textures, apps; [details](#rx-9070-xt-navi-48) |
| Dell RTX 3060 12 GB | GA106 | `10de:2503` | **Tested on the Astra** | `nvidia-apps-3`, `nvidia-llama-4`, `nvidia-dp-1228-110526`: desktop on HDMI, DisplayPort (4K at 60 Hz) and VGA, Metal compute with textures, apps; [Windfall's notes](https://github.com/geerlingguy/windfall/blob/master/docs/nvidia-desktop.md) |
| RTX A2000 12 GB | GA106 | `10de:2571` | **Tested on the Astra** | `rtxa2000-1` to `-3`: desktop on Mini DisplayPort (1080p at 60 Hz, through an HDMI adapter), Metal compute, apps, games, video encoding and decoding (H.264, HEVC). The desktop moves to another monitor on another port while macOS runs: 4K at 60 Hz with sound on an LG over DisplayPort |
| RTX A4000 16 GB | GA104 | `10de:24b0` | **Tested on the Astra** | `rtxa4000-1` and `-2`: desktop on DisplayPort (1080p at 60 Hz, through an HDMI adapter) and VGA, Metal compute, apps, games, video encoding and decoding (H.264, HEVC). The desktop moves to another monitor on another port while macOS runs: 4K at 60 and 30 Hz with sound on an LG over DisplayPort |
| RTX PRO 6000 Blackwell Max-Q 96 GB | GB202 | `10de:2bb4` | **Tested on the Astra** | `rtxpro6000-mac-1` to `-31`: desktop on DisplayPort (4K at 60 Hz, and smaller sizes that the card scales) and VGA, display modes, Metal compute with textures, apps, games. Video encoding and decoding (H.264, HEVC), power readings and sound (`rtxpro6000-mac-34`) |

## Should work

Every PCI ID that Linux's amdgpu lists as Polaris 10 or 11 (`pciidlist` and `asic_type_quirks` in `drivers/gpu/drm/amd/amdgpu/amdgpu_drv.c`). Names are libdrm's `data/amdgpu.ids`; a device ID covers several cards, told apart by revision.

| Chip | Shader engines × CUs | Cards | Device IDs |
|---|---|---|---|
| Polaris 10, 20, 30 | 4 × 9 (RX 470/570: 32 CUs on) | RX 470, 480, 570, 580, 590, 590 GME, 580 2048SP, Pro 580X, Radeon Pro WX 5100 / WX 7100, Pro V7300X / V7350x2, Embedded E9390 / E9550 / E9560 | `67c0` `67c1` `67c2` `67c4` `67c7` `67c8` `67c9` `67ca` `67cc` `67cf` `67d0` `67d4` `67df` `6fdf`, and `67ff` at revisions `e3` `e7` `f3` `f7` |
| Polaris 11, 21 | 2 × 8 (RX 460: 14 CUs on) | RX 460, 560, 560X, Radeon 550 (`67ef:ef`), Pro 465, Radeon Pro WX 4100, Pro V5300X, Embedded E9260 | `67e0` `67e1` `67e3` `67e7` `67e8` `67e9` `67eb` `67ef`, and `67ff` at other revisions |

What could still differ from the RX 460, by card:

- **VRAM window.** The kext needs the VRAM BAR that macOS sees to equal Linux's. The Astra's firmware gives the RX 460 a 4 GiB BAR; the RX 580 got its full 8 GiB ([HARDWARE.md](HARDWARE.md) question 10).
- **Memory clock.** Left to power management since Windfall 840e0e5, which sets the display's urgency watermarks and tells the SMC a display is attached. The RX 580's HDMI stays clean at 300 MHz even without them (`m14-580-17`, `-18`), so it doesn't prove the fix; the RX 460, which broke at 300 MHz on the Astra (`m13-check2`), passed with it on the Pi 5 only. If HDMI breaks up on another card, try `windfall-amdgpu clocks --mclk-level max`.
- **Outputs.** Windfall reads the connectors from the card's own VBIOS. HDMI works on both tested cards, and DisplayPort on the RX 580 at 1920x1080 (`rx580-retest-2`). DVI (single link) is untested.
- **Power management needs the trained PCIe width.** Windfall asks the SMC for the width the link trained at (x16 for the RX 580 here, x8 for the RX 460, x1 on the Pi). Before M14 it always asked for x8, and the RX 580 fell off the bus (Surprise Down) at its first clock change.
- **2 GB cards.** radeonsi takes 1 GiB of VRAM per process (`AC_WINDFALL_HEAP_MB`), so two renderers fill one.
- **Power limit.** Before it was repasted, the RX 580 here fell off the PCIe bus under sustained compute without one, 3 of 3 times (120–156 W, `m15-13` to `m15-15`). After, it finished the same test 2 of 2 times at up to 157 W (`m15-20`). For a card that drops, `GFX_INIT_ARGS="--power-limit 110"` with `astra-polaris boot` is the fallback; it kept this one on (`m15-17`).
- **Firmware.** Some RX 470/480/570/580 and RX 560 revisions run a different SMC image (`k_smc`, `k2_smc`), picked by revision as amdgpu does; the RX 460 and the RX 580 (`k_smc`) have run here.

## Not supported

| Chip | Cards | Device IDs | Why |
|---|---|---|---|
| Polaris 12 | RX 540, 550 (`699f:c7`), 540X, 550X, RX 640, Pro WX 2100 / 3100 / 3200, E9170 / E9171 | `6980`–`699f` | Its own firmware and golden registers, which Windfall lacks |
| Vega M | Intel Kaby Lake-G's Radeon RX Vega M | `694c` `694e` `694f` | Not a PCIe card |
| Others | Tonga, Fiji, Vega, RDNA and later except the Radeon Pro W5500, the RX 6700 XT, the PRO W7700 and the RX 9070 XT; most Nvidia cards; Intel | | No driver, or untested: Windfall lists [every AMD card](https://github.com/geerlingguy/windfall/blob/master/amdgpu/README.md#compatibility) and [every Nvidia card](https://github.com/geerlingguy/windfall/blob/master/nvidia/README.md#compatibility) it accepts |

## Radeon Pro W5500 (Navi 14)

In the Astra on 2026-12-31. It passes `windfall-metal-test`, renders Blender's scene as the CPU does, and gives two monitors a desktop each (`w5500-displays-6`). The card has four DisplayPorts and no HDMI.

**It needs 750 mV.** The card here (from eBay, a Dell) stops answering with its own power table, whose lowest engine voltage is 700 mV: its SMU stops when it takes over the memory clock (`w5500-step700`). Linux's amdgpu can't start it either (`w5500-1`). With 750 mV it runs at up to 1800 MHz (`w5500-mac-3`), and Windfall now [sets that by itself](https://github.com/geerlingguy/windfall/blob/master/amdgpu/README.md#navi-14-radeon-pro-w5500). After the SMU has stopped, only a power cycle brings the card back, not a bus reset.

llama.cpp heats it to a 96 °C hotspot at its 105 W limit; `clocks --sclk 800` keeps it cooler.

## RX 6700 XT (Navi 22)

In the Astra from 2026-12-22 to 23 ([M17](MILESTONES.md#m17--rdna2-bring-up-rx-6700-xt)). Shared code has changed since, so a [retest](../ROADMAP.md#graphics-cards) is due. `windfall-metal-test` passes all its checks, textures included, and Geekbench 7 Metal runs to the end (`navi-si-17`). radeonsi draws the desktop on its HDMI port and copies it to the VGA: Safari scrolls at 60 fps and window moves run at 57 to 59 (`navi-si-14`, `navi-si-18`).

**HDMI** starts at 1920x1080 at 60 Hz: the mode UEFI set or, if it set none, the same one by `windfall-amdgpu modeset` through AMD's display firmware. So the monitor doesn't have to be there at power-on (`navi-si-30`). macOS then offers the connected monitor's modes and switches between them while it runs, also after a monitor swap (`navi-si-40` to `-43`). Seen on a screen: 1920x1080 at 60 Hz, 1280x720 at 120 Hz, and smaller sizes the card enlarges. Checked only by the card's registers and the VGA copy, with an EDID emulator: 1920x1080 at 120 Hz, 3440x1440 at 60 Hz and 3840x2160 at 30 Hz. 3840x2160 at 60 Hz is untested. `windfall-amdgpu display-edid` prints the monitor's EDID.

**Power management** runs from boot since `navi-si-14`: the engine goes from 500 to about 2600 MHz under load, with the card's own limits (186 W, 110 °C hotspot) and its fan curve. Shaders run 5 times as fast as at the boot clocks (12.0 against 2.4 TFLOPS) and copies in VRAM 2.6 times (157 against 60 GB/s). Four minutes at full load settled at 185 W, 74 °C, hotspot 99 °C and 1,840 rpm. Idle took 34 W here, with the memory held at its highest clock (1000 MHz). Windfall no longer holds it: 16 W on a Pi 5, not measured on the Astra ([PR 102](https://github.com/geerlingguy/windfall/pull/102)). `clocks --mclk-level max` holds it again for benchmarks. The SMU's default profile ignores short bursts of compute and stays at 500 MHz, so `gfx-init` sets one that doesn't (`navi-si-17`): Qwen4 35B with 33 layers' experts on the CPU generates 14.3 instead of 9.7 tokens/s, and Geekbench 7 Metal scores 6520 instead of 6122. `sudo ./windfall-amdgpu clocks --profile default` switches back until the next boot. `sudo ./windfall-amdgpu clocks` prints all this; `GFX10_INIT_ARGS="--power-limit 150"` or `--no-pm` with `astra-polaris boot` changes it.

Don't switch renderers under a running desktop on this card: WindowServer and the renderer then wait for each other.

Under Linux, Windfall's `windfall-amdgpu` (`amdgpu/gfx10.cpp`) posts it, loads its signed firmware and runs a compute shader with 4096 right results of 4096 (`navi22-10`, `-11`, `-12`: seven of seven, each from a bus reset).

What the runs of 2026-12-22 showed:

- The card is 0004:03:00.0. UEFI gives it a 16 GiB VRAM BAR at `0x280000000000`; after a bus reset Linux gives it 256 MiB.
- The option ROM read through its BAR (121,856 bytes) is not the copy UEFI leaves in ACPI's VFCT table (43,520 bytes), which amdgpu and our tests used. Our parser reads both; the first gives the same clocks under macOS (`m17-1`). UEFI has already posted the card there, so our own posting from it is untested.
- VMID 0 is enough for the ring, but not for shaders, which need a page table and VMID 1 ([Windfall's notes](../malum/windfall/amdgpu/README.md)). So the kext needs GPU page tables.
- A reset of the bus above the card stops the PSP and clears the VBIOS's "posted" flag. Linux survived every one.
- **Linux's amdgpu (7.0.0-48) can't start this card here**: `ring kiq_0.2.1.0 test failed (-110)`. The likely cause is lost CPU writes. amdgpu fills a queue descriptor in write-combined VRAM, reads it back and copies it to registers. The trace shows it writing 0 to `CP_HQD_PERSISTENT_STATE`, which it had just computed as `0x0be05300`. `harness/vram-write-test.c` shows the same without amdgpu: 52,098 of 262,144 dwords wrong after scattered writes through a write-combined mapping, none through a plain one. Not proven by a patched amdgpu. So there is no radeonsi or RADV baseline from Linux for this card.
- macOS loses writes the same way if it asks for a write-combined mapping (`navi-si-7`, [HARDWARE.md](HARDWARE.md)). radeonsi did; it now uses the plain mapping, like Metal and `windfall-amdgpu`.
- The kext keeps bus mastering off until it takes over the ring, then turns it on for the DMA window (`GPU_DMA_SIZE`). The card moves 11.6 GB/s each way (`navi-si-3`).
- Power management without memory clock control leaves the memory at a low clock: copies fell from 60 to 12 GB/s until it was turned on and held at 1000 MHz.

## Radeon PRO W7700 (Navi 32)

In the Astra from 2026-12-23 to 24. It passes `windfall-metal-test` and every check of `si_probe`, draws the desktop and apps, and copies the desktop to the VGA (`navi32-mac-1` to `-5`).

**Display:** the card has only DisplayPort connectors. With a passive DisplayPort to HDMI adapter it sends plain HDMI, which the driver detects. A DisplayPort monitor works too, up to 3840x2160 at 60 Hz ([Windfall PR 104](https://github.com/geerlingguy/windfall/pull/104)). The driver uses the first connector with a monitor. 1920x1080 at 60 Hz, 1280x720 at 120 and 60 Hz, and an enlarged 1600x900 have run on the JetKVM, switched while macOS ran. That monitor's modes end at 165 MHz.

**Power management** runs from the start, because the card's graphics engine doesn't come up without it. The card picks its own memory clock, 96 to 1124 MHz, and the desktop idles at 21 to 23 W; under Linux's amdgpu the card takes 15 to 17 W. Short work is faster with the clock held high (Geekbench 7 Metal 115410 instead of 97906, `navi32-mac-7`), at 41 to 44 W idle: `sudo ./windfall-amdgpu clocks --mclk-level max` holds it until the next boot, `auto` frees it, and `--mclk-high` in boot.env's `GFX10_INIT_ARGS` holds it at every boot. Llama 3.2 3B runs as fast either way (`navi32-mac-10`). The SMU isn't told that a display is on: with that message it stops answering, for a reason not found yet.

A plain reboot from Linux to macOS leaves the card ready to start (`navi32-mac-1`). Under Linux, a second start of our own driver needs `windfall-amdgpu gfx-reset` first, because a bus reset doesn't stop the card's security processor. Don't switch renderers under a running desktop: WindowServer then sends no more frames until macOS restarts (`navi32-mac-3`).

## RX 9070 XT (Navi 48)

First in the Astra on 2026-12-24. It passes all 135 checks of `windfall-metal-test` and every check of `si_probe`, draws the desktop and apps from boot, and copies the desktop to the VGA (`navi48-mac-1` to `-4`). It also starts after a power-off (`navi48-mac-4`).

**Display:** 1920x1080 at 60 Hz and 1280x720 at 120 Hz over HDMI, switched while macOS runs, on the JetKVM, whose modes end at 165 MHz. An LG on DisplayPort runs at 3840x2160 and 60 Hz, also from boot (`rx9070b-4`), and beside an HDMI monitor with a desktop of its own (`rx9070-displays-2`).

**Power management** runs from the start. The desktop idles at 14 to 15 W with one monitor, at 41 to 46 W with two, or at 42 W with the memory clock held high (`sudo ./windfall-amdgpu clocks --mclk-level max`). Llama takes up to 304 W, the card's own limit, at up to 88 °C on the hotspot.

**Video:** H.264 and HEVC encoding and decoding through VideoToolbox, in ffmpeg, OBS and HandBrakeCLI, after `harness/astra-polaris video` ([Windfall PR 170](https://github.com/geerlingguy/windfall/pull/170) has the measurements). 1080p encodes at about 115 fps, 4K at 61 (H.264) and 47 (HEVC). The PRO W7700's side of that code is untested on the Altra; it works on a Pi 5.

**Resets:** don't reset the bus after the card's own reset (`gfx-reset`): its link stays down until a power cycle (`navi48-2`). Never let a `windfall-amdgpu` from before Windfall PR 110 run `post` on it, because that starts the card's ASIC_Init before looking at the card's ID.

## Testing a card under Linux

These run our own driver on a newer AMD card before macOS does. With nothing else running on the Astra:

```bash
harness/astra-navi record navi22-1   # PCI state, VBIOS, IP discovery, firmware versions; changes nothing
harness/astra-navi trace navi22-1    # amdgpu starts the card again after a bus reset, every register access logged
harness/astra-navi test navi22-1     # our own post, firmware, ring and compute shader, then CPU writes to VRAM
harness/astra-navi restore navi22-1  # the card back to amdgpu
```

The same commands take a Radeon Pro W5500 (Navi 14), a Radeon PRO W7700 (Navi 32) or an RX 9070 XT (Navi 48), whose `test` also shows a test pattern on the monitor. An RX 9070 XT must not get a bus reset after its own reset: its link stays down until a power cycle (`navi48-2`).

**It worked if** the `test` log ends with `RESULT: the ring, fence and compute shader tests passed`. If the card hangs Linux, use `harness/astra-power cycle`; the log keeps the last lines.

`harness/astra-load NAME` loads an AMD card under Linux's amdgpu and logs its clocks, voltage and temperatures.

When a card passes, add it to the tested table with its run name.
