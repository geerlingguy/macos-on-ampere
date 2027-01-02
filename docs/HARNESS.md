<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Harness

The scripts in `harness/` build the loader and the payload, boot the Astra, log its serial console and bring Linux back. They run on your computer, not on the Astra. [SETUP.md](SETUP.md) shows them in order; the top of each script says what it does.

## Test loop

```bash
harness/astra-build                     # build the loader on the Astra → build/efi/
harness/astra-pack [OPTIONS]            # translate the kernel and pack payload.bin → build/efi/
harness/astra-cycle NAME ARTIFACT_DIR   # boot once → log serial → power-cycle → wait for Linux (off/on if it stays away)
harness/astra-screenshot OUT.png        # save what the VGA screen shows, through the BMC
```

`ARTIFACT_DIR` (normally `build/efi`) replaces the contents of `EFI/malum/`. Without a `payload.bin`, the loader prints the board inventory.

`astra-pack` passes its options to `pack_altra.py`:

| Option | What it does |
|---|---|
| `--with-ramdisk` | Boots Apple's restore ramdisk in single-user mode |
| `--nvme-root` | Boots the Base System on the NVMe the same way |
| `--macos` | Boots the full system |
| `--desktop` | Adds what the desktop needs, with `--macos` |
| `--cpus=N` | Starts 1 to 128 CPUs (default: all the machine has). Above 64 some work is slower ([CORES.md](CORES.md)) |
| `--ram=GIB` | Gives macOS 8 to 508 GiB (default 256; more is less tested, see [HARDWARE.md](HARDWARE.md#open-questions)) |
| `--screen` | Puts the console on the VGA screen. Typing stays on serial; see it with `harness/astra-screenshot` |
| `--extra-args='...'` | Adds XNU boot arguments |
| `--pset-split=N` | For tests: puts the CPUs from N on in a second processor set, with 64 or fewer |
| `--ticket-patch` | For tests: changes the kernel's locks as for 128 CPUs, with 65 to 127 |
| `--watch` | The EL2 stub prints where XNU is. With one CPU it does so many times a millisecond at first, then every 5 s, then resets the machine; with several, a spare CPU asks each of XNU's once after 200 s and again 45 s later, so it takes up to 127 |

To use the shell, start `astra-cycle` with a `DONE_REGEX` that matches your last command's output, and type with `harness/astra-console-send 'COMMAND'` once the prompt is in the log. The default pattern power-cycles as soon as the prompt appears.

Each run writes `logs/NAME-YYYYMMDD-HHMMSS.log`. Pieces: `astra-power`, `astra-console-log`, `astra-console-send`, `astra-boot`, `astra-wait-linux`. Results go in [docs/BRINGUP-LOG.md](BRINGUP-LOG.md); frame rates, frame times and latency also go in [docs/METRICS.md](METRICS.md).

## Your computer

The scripts in `harness/` only need Bash and a few tools, on any Linux computer that reaches the Astra and its BMC. We run them on a Raspberry Pi 5 with Pi OS, which we call `astra-jump` in logs and docs; there is nothing special about it.

| Scripts | Reach | Beyond Bash, `ssh` and `rsync` |
|---|---|---|
| `astra-machine`, `astra-build`, `astra-pack`, `astra-gpu`, `astra-install`, `astra-install-macos`, `astra-boot`, `astra-wait-linux`, `astra-polaris build` and `record`, `astra-nvidia build`, `astra-intel build` | The Astra's Linux, over SSH | `sha256sum` |
| `astra-desktop`, `astra-picture`, the other `astra-polaris`, `astra-nvidia` and `astra-intel` commands | macOS, over SSH | `python3` |
| `astra-power` | The BMC, IPMI over LAN | `ipmitool` |
| `astra-console-log`, `astra-console-send` | The BMC's console, SSH on port 2200 | `sshpass`, `setsid`, `stdbuf`, `timeout` |
| `astra-cycle` | All of the above but macOS | The same |
| `astra-screenshot` | The BMC's remote screen, HTTPS | `timeout`, `python3-websocket`, `python3-pil` |

On a Mac, none of them have been tried. The console scripts won't run on what macOS ships: they need Bash 4.2 or later, GNU coreutils (`stdbuf`, `timeout`) and `setsid` from util-linux.

## Without this BMC

The console is the UART in ACPI's SPCR table, at 115200 baud, 8N1. The Astra's BMC (OpenBMC) serves it over SSH on port 2200, with a password. For another BMC, change `bmc_console` in `harness/lib.sh` and the last line of `harness/astra-console-send` to its console command.

With a serial cable and no BMC, the scripts in the first two rows above still work. Do the rest by hand:

- Instead of `astra-cycle NAME DIR`, open the port in a terminal program that logs (`tio`, `minicom`), run `harness/astra-boot DIR`, and afterwards hold the power button to turn the machine off, then turn it on. That boot goes to Linux.
- Type [SETUP.md](SETUP.md#7-install-macos)'s step 7 command by hand, don't paste it: XNU drops everything past 32 characters that arrive at once.
- Without a VGA output through a BMC, the desktop needs a display that UEFI itself draws to, or a GPU from [docs/GPUS.md](GPUS.md).
