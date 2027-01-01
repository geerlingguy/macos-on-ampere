# Roadmap

What is left to do. Finished work, with its evidence, is in [docs/MILESTONES.md](docs/MILESTONES.md). A milestone is done when its acceptance criterion is met on the Astra and the serial log is linked from [docs/BRINGUP-LOG.md](docs/BRINGUP-LOG.md).

## Milestones

| | Milestone | State |
|---|---|---|
| M0–M8 | Harness, loader, kernel, NVMe, 32 CPUs, network, desktop drawn by the CPU | Done |
| M9, M10 | Metal for apps; nothing machine-specific compiled in | Done |
| M11 | More than 32 cores | Done, 128 by default |
| M12 | Changes sent to other projects | [In progress](#upstream) |
| M13, M14, M16 | AMD Polaris: RX 460 and RX 580, on Windfall | Done |
| M15 | llama.cpp on the card | Done, except [faster prompts](#graphics-cards) |
| M17, M19, M20 | AMD RX 6700 XT, Radeon PRO W7700, RX 9070 XT | Done |
| M18 | Build a Mac app on the Astra, with Xcode | Done |
| M21 | Nvidia: RTX 3060, RTX A2000, RTX A4000, RTX PRO 6000 Blackwell | [In progress](#nvidia-m21) |

## Upstream

Order, reasons and checks are in [docs/UPSTREAM.md](docs/UPSTREAM.md). The owner OKs each one before anything is sent.

- [ ] The Astra as a board in Malum ([issue 224](https://github.com/geerlingguy/macos-on-ampere/issues/224)). Merged: UEFI start, NVMe with writing, up to 126 cores, the clock. Next: USB, all 128 cores, network.
- [ ] NVMe: stop the controller before freeing its queues when setup fails, for [pectin](https://github.com/Cosmo/pectin). Boot a Pi 5 with an NVMe drive first.
- [ ] `VTTBR_EL2` set to 0 on every CPU, for Malum and pectin, as a precaution. Boot a Pi 5 first.
- [ ] Mesa: the two llvmpipe changes, rebased on its `main`.
- [ ] DarwinTV: imageblock size and 16-bit images, split out of Windfall's `air.patch`.
- [ ] Drop the copies Malum now carries.

**Done when:** each useful general change is merged in Project Malum, pectin, DarwinTV or Mesa, or the reason it isn't is recorded.

## Graphics cards

- [ ] A desktop on each monitor ([Windfall issue 355](https://github.com/geerlingguy/windfall/issues/355)). Works on the Radeon Pro W5500 (`w5500-displays-6`) and the RX 9070 XT (`rx9070-displays-2`). Untested: an Nvidia card, Polaris, a pulled cable.
- [ ] Retest the RX 6700 XT when it is back in the Astra, because shared code changed for the W7700: cold and warm start, the desktop on HDMI and VGA, mode changes, Metal, llama.cpp, and its lower idle power ([Windfall PR 102](https://github.com/geerlingguy/windfall/pull/102)).
- [ ] Listen to the sound of the AMD cards and the RTX 3060 in the Astra.
- [ ] DisplayPort: modes above 1920x1080 on the RX 580, and active adapters.
- [ ] llama.cpp: the matrix kernels for prompts take 83% of the time on the RX 6700 XT and run into its power limit, so more speed needs fewer reads per multiply-add (`navi-si-28`).
- [ ] Interrupts for fences and vertical blank instead of polling, once a PCIe interrupt reaches XNU ([question 8](docs/HARDWARE.md#open-questions)). That would remove the last frames that take two refreshes.
- [ ] The card as WindowServer's own display, instead of a page-flip target behind the VGA display.
- [ ] Metal buffers backed by an IOSurface, if an app needs them.
- [ ] Hardware video encoding and decoding on the RX 6700 XT.
- [ ] Stretch goal: two cards side by side, with llama.cpp split across both.

### Nvidia (M21)

- [ ] Qwen4 a second time in one boot: a 6.3 GB block of VRAM isn't free any more once apps are open.
- [ ] Apple's MPS on the default Metal device: Geekbench there fails with "the GPU driver would not allocate" and wrong results.
- [ ] Desktop flaws on the RTX 3060: Calendar's Dock icon is blank, icons of drives and widgets are lost when the renderer changes over, and the size at login is 1280x720.
- [ ] Metal in apps: more than 32 images that a shader writes, writes to RGB9E5 textures, raster order groups and imageblocks. `atan2` in 1 of 128 cases, `sinpi` and `tanpi` by one bit, and BC5 by up to 0.028 differ from what they should be.
- [ ] Metal compute: GPU timestamps.
- [ ] HDMI above 340 MHz (4K at 60 Hz).
- [ ] More speed in games with many draws: Godot's shooter demo runs at 15 to 16 fps on the RTX A2000, RTX A4000 and RTX PRO 6000 alike. On the RTX PRO 6000 the CPU is the limit.
- [ ] Let `harness/astra-polaris install` work with an Nvidia card in the slot. Today it stops, because it finds no AMD card (`rtxa2000-1`).
- [ ] The RTX 3080 Ti in the Astra, and the owner's other Nvidia cards.

**Done when:** the RTX 3060 does what the RX 6700 XT does on the Astra.

## CPU, storage and network

- [ ] Above 64 cores: test sleep, more apps and more than about 2 hours of uptime. First touches of new memory are slow (3.1 to 3.3 GB/s with 126 threads, 7 to 10 with 64).
- [ ] NVMe interrupts instead of polling, once a PCIe interrupt reaches XNU. Letting waiting threads sleep was slower (`nvme-sleep1-20261221-003414`).
- [ ] Persistent storage for the xART data that Malum keeps in memory. pectin has one.
- [ ] SFP28 ports: compare the SHA-256 of large copies each way.
- [ ] Saved NVRAM, and the network adapter marked as built-in ([issue 167](https://github.com/geerlingguy/macos-on-ampere/issues/167)).

## Apps

- [ ] SwiftUI previews crash in Xcode, cause unknown ([M18](docs/MILESTONES.md#m18--build-bettersystemsettings-on-the-astra-done-2026-12-22)).
- [ ] TextEdit pauses for about half a second when it opens, while its shaders compile (`navi-si-34`).
- [ ] Books crashed once at launch, in Apple's CoreFP, and then opened three times (`navi32-mac-18`). Watch for it.
- [ ] Cinebench's window was blank on the RX 460. Retry it, now that the card draws apps' windows ([#116](https://github.com/geerlingguy/macos-on-ampere/pull/116)). Its score is not affected.
- [ ] Safari's page tiles have a vertical seam on Geekbench Browser's result page (`m13-tiles-20261220-201114`). It is already there in what WebKit paints on the CPU.

## The 96-core Altra Max

macOS on the owner's 96-core machine, an ADLINK Ampere Altra Developer Platform. The packer can build for it, but only the 128-core Astra has booted. When the machine is next on:

- [ ] Under Linux there, run these and send the output. They only read:

  ```bash
  sudo journalctl -k -b --no-pager | grep -E "found redistributor|SPCR|DMI:"
  lspci -nn; lsblk -d -o NAME,MODEL,SIZE,TRAN; free -g
  ```

- [ ] Settle the unknowns in [HARDWARE.md](docs/HARDWARE.md#other-altra-chips): above all, whether its Renesas USB controller works with Apple's driver; also the network port, the console and power control.
- [ ] Find out which graphics card it has, and whether there is a second NVMe that macOS may erase, 500 GB or more.
- [ ] Run `astra-machine` for it, then boot with `--cpus 64`, then with all 96.

**Done when:** the desktop comes up there with 96 CPUs.

## Cards in a dock on a stock Mac

This is Windfall's work, not this repo's: see [what works](https://github.com/geerlingguy/windfall#apple-silicon-macs) and [Windfall's issues](https://github.com/geerlingguy/windfall/issues). The results from the M4 Mac mini are in [docs/BENCHMARKS.md](docs/BENCHMARKS.md#gpu-the-same-rx-9070-xt-on-an-m4-mac-mini). Without an issue of their own:

- [ ] Compare tinygrad's own Mac driver (TinyGPU) with Windfall: Llama 3.2 3B and Qwen4 35B A3B. The port is written but hasn't run on the card.
- [ ] The RX 6700 XT logs "VRAM is full" in Godot.
- [ ] Try the mini with no monitor on its own ports, only the one on the card.
- [ ] Maybe a llama.cpp patch upstream, so that it doesn't assume Apple's GPUs on macOS ([notes](https://github.com/geerlingguy/ai-benchmarks/issues/67)).
- [ ] When testing is over: `./windfall-mac uninstall` on the mini, then turn SIP (`csrutil enable` in Recovery) and FileVault back on.
