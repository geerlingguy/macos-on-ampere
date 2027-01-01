# macOS on Ampere

<p align="center">
  <img src="docs/images/macos-on-ampere.jpg" alt="System76 Thelio Astra desktop with an Apple logo on its front panel" width="600">
</p>

Bare-metal macOS 27 on an Ampere Altra Max (System76 Thelio Astra, 128 cores), built on [Project Malum](https://github.com/Cam396/ProjectMalum). [Windfall](https://github.com/geerlingguy/windfall), our Metal driver for AMD and Nvidia graphics cards, draws the desktop and runs apps' GPU work.

- **Video**: [The Hackintosh is BACK (and it's on Arm)](https://www.youtube.com/watch?v=0pWoH1fNruA)
- **Blog post**: [An Arm Hackintosh with a Metal driver for AMD RDNA3 GPUs](https://www.jeffgeerling.com/blog/2026/thelio-astra-hackintosh-with-amd-gpu/)

This repo is for experiments. Support for the Astra is moving to Project Malum in small steps ([docs/UPSTREAM.md](docs/UPSTREAM.md)).

## Status

macOS boots unattended from its NVMe drive to the desktop.

| | |
|---|---|
| CPU | All 128 cores. Apple's kernel stops at 32; ours is patched ([how](docs/CORES.md)) |
| RAM | 256 GiB by default, tested with up to 500 GiB |
| Graphics | AMD and Nvidia cards, [listed here](docs/GPUS.md). Without one, the CPU draws the desktop on the BMC's VGA output |
| Network | Built-in Intel I210 port ([docs](docs/I210.md)), two SFP28 25 Gb/s ports ([docs](docs/SFP28.md)), USB Ethernet |
| Apps | Finder, Safari, Xcode, and x86_64 programs with Rosetta 2, which is off by default ([docs](docs/ROSETTA.md)) |
| Not working | App Store sign-in and downloads aren't expected to work ([#167](https://github.com/geerlingguy/macos-on-ampere/issues/167)). Sleep is untested |

What is left to do is in [ROADMAP.md](ROADMAP.md), and benchmark results are in [docs/BENCHMARKS.md](docs/BENCHMARKS.md).

## Setup

[docs/SETUP.md](docs/SETUP.md) goes from a fresh Linux install to the macOS desktop. You need:

- an Ampere Altra or Altra Max machine with one socket (only the Thelio Astra has been tested);
- Linux on one NVMe drive, and a second drive that macOS may erase;
- a USB network adapter with the ASIX AX88179 chip;
- a second computer running Linux, to control the first one;
- a graphics card, if you want one.

## How it works

Malum translates Apple's `vma2` (Apple VM platform) kernelcache from arm64e to ARMv8.2 and boots it at EL1 with a tiny EL2 stub. The Altra's Neoverse N1 is the same CPU class as the Raspberry Pi 5's Cortex-A76, so the translation carries over. This repo adds what the Altra needs:

- a UEFI loader that reads the ACPI tables and hands Malum's EL2 stub the board's addresses ([docs/BOOT-FLOW.md](docs/BOOT-FLOW.md));
- the Malum files it needs, with an Altra target added ([malum/](malum/README.md));
- a test harness that boots, logs and recovers the Astra unattended over its BMC ([docs/HARNESS.md](docs/HARNESS.md)).

## Documentation

| Use it | |
|---|---|
| [SETUP.md](docs/SETUP.md) | Install macOS, step by step |
| [DESKTOP.md](docs/DESKTOP.md) | How the desktop, Safari and app icons are drawn, and what to do after a change |
| [GPUS.md](docs/GPUS.md) | Which graphics cards work, and notes on each |
| [USING-A-GPU.md](docs/USING-A-GPU.md) | Start a card at boot, swap cards, several monitors, video, sound, llama.cpp |
| [I210.md](docs/I210.md), [SFP28.md](docs/SFP28.md) | The Astra's own network ports |
| [ROSETTA.md](docs/ROSETTA.md) | Run x86_64 programs |

| Results | |
|---|---|
| [BENCHMARKS.md](docs/BENCHMARKS.md) | Geekbench, Cinebench, memory, NVMe, graphics cards, llama.cpp |
| [HPL.md](docs/HPL.md) | HPL (Linpack) |
| [METRICS.md](docs/METRICS.md) | How smooth the desktop is, by run |

| Work on it | |
|---|---|
| [AGENTS.md](AGENTS.md) | Rules for people and agents |
| [HARNESS.md](docs/HARNESS.md) | The scripts, the test loop, and machines without the Astra's BMC |
| [HARDWARE.md](docs/HARDWARE.md) | Hardware facts, other Ampere machines, open questions |
| [CORES.md](docs/CORES.md), [KERNEL.md](docs/KERNEL.md) | More than 32 cores, and what we found in Apple's kernel |
| [UPSTREAM.md](docs/UPSTREAM.md) | What went to Project Malum and others, and what could |
| [CLAUDE-CODE.md](docs/CLAUDE-CODE.md) | Working on this repo with Claude Code |
| [BRINGUP-LOG.md](docs/BRINGUP-LOG.md), [MILESTONES.md](docs/MILESTONES.md), [history/](docs/history/) | Every hardware run, finished milestones, and older documents |

## Layout

| Path | Contents |
|---|---|
| `loader/` | UEFI loader (`MalumAmpere.efi`) |
| `harness/` | Scripts for your computer: build, install, power, console logging, boot, recovery |
| `machines/` | One config per machine, and the picture macOS shows of it ([credits](machines/astra/LICENSE.md)) |
| `malum/` | Malum files used here, with the Altra target (MIT), and Windfall as a submodule |
| `bench/` | HPL, memory and disk tests, and llama.cpp scripts |
| `third_party/ProjectMalum/` | Unmodified Malum (submodule, optional, for reference) |
| `logs/` | Local serial logs (git-ignored) |

## License

GPL-3.0-or-later, except code linked into Apple's kernel or processes, which is MIT. See [LICENSING.md](LICENSING.md) for dependencies and clean-room rules. Malum is MIT (© cam396). The picture in `machines/astra/`, from Jeff Geerling's photo and made into an icon with help from [Cosmo](https://github.com/Cosmo), is CC BY-SA 4.0 and contains the System76 logo, by System76, Inc., from [system76/thelio](https://github.com/system76/thelio), recolored to white ([full notice](machines/astra/LICENSE.md)). All company and product names and logos are trademarks of their owners; this project is not affiliated with or endorsed by System76, Ampere or Apple. macOS itself is not included; you supply your own IPSW.
