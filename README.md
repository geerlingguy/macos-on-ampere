# macOS on Ampere

<p align="center">
  <img src="docs/images/macos-on-ampere.jpg" alt="System76 Thelio Astra desktop with an Apple logo on its front panel" width="600">
</p>

Bare-metal macOS 27 on an Ampere Altra Max (System76 Thelio Astra, 128 cores), built on [Project Malum](https://github.com/Cam396/ProjectMalum) (macOS 27 on Raspberry Pi 5). [Windfall](https://github.com/geerlingguy/windfall), our Metal driver for AMD and Nvidia graphics cards, draws the desktop and runs apps' GPU work.

This repo is for experiments. Support for the Astra is moving to Project Malum in small steps ([docs/UPSTREAM.md](docs/UPSTREAM.md)).

- **Video**: [The Hackintosh is BACK (and it's on Arm)](https://www.youtube.com/watch?v=0pWoH1fNruA)
- **Blog post**: [An Arm Hackintosh with a Metal driver for AMD RDNA3 GPUs](https://www.jeffgeerling.com/blog/2026/thelio-astra-hackintosh-with-amd-gpu/)

**Status:** macOS boots unattended from its NVMe to the desktop, on up to 128 CPU cores and with up to 500 GiB of RAM. Apple's kernel stops at 32; ours is patched, and starts all of the machine's by default ([why](#how-many-cores)). Login, ssh, USB keyboard, mouse and Ethernet, the built-in Intel I210 Ethernet port, Finder, the Dock and Safari work, with JavaScript's JIT on. Without a GPU, the CPU draws the desktop (Mesa's llvmpipe) to the BMC's VGA output.

**GPU acceleration** comes from [Windfall](https://github.com/geerlingguy/windfall). It works on AMD Polaris cards and on three newer ones, the RX 6700 XT (RDNA2), the Radeon PRO W7700 (RDNA3) and the RX 9070 XT (RDNA4). On the RX 460, WindowServer draws the desktop on the card through Mesa's radeonsi and shows it on the card's HDMI port at 57 fps. Apps get a Metal compute device, and llama.cpp runs on it. The RX 470/480/570/580/590 and RX 560 should work too; [docs/GPUS.md](docs/GPUS.md) lists what is tested. The RX 6700 XT (M17) draws the desktop on its own HDMI port at 60 fps, switches between the monitor's resolutions, and runs Metal compute. So does the RX 9070 XT, and the PRO W7700 through a passive DisplayPort to HDMI adapter. Four Nvidia cards, an RTX 3060 12GB, an RTX A2000 12GB, an RTX A4000 16GB and an RTX PRO 6000 Blackwell Max-Q 96GB, draw the desktop and apps too, and run Metal compute (M21, in progress). Other RX 6000 and RX 7000 cards are untested; [Windfall's README](https://github.com/geerlingguy/windfall#compatibility) lists them. See [ROADMAP.md](ROADMAP.md).

## Goals

1. **Serial single-user mode**: `root#` on the BMC serial console. Done (M4).
2. **Multi-user boot**: full launchd, sshd, networking, APFS root on NVMe. Done (M7).
3. **macOS desktop**: WindowServer on the BMC's VGA, drawn by the CPU. Done (M8).
4. **More than 32 cores**: up to 128. Done (M11).
5. **GPU acceleration**: a PCIe graphics card draws the desktop, drives its own display and runs Metal compute. Works on the RX 460 and RX 580 (M13 to M16), the RX 6700 XT (M17), the Radeon PRO W7700 (M19) and the RX 9070 XT (M20). The Nvidia RTX 3060, RTX A2000, RTX A4000 and RTX PRO 6000 Blackwell (M21) work too, with some features still in progress.

## How many cores?

All 128 of the Astra's. macOS starts every core the machine has, unless you ask for fewer.

![Activity Monitor's CPU History on the Astra, Core 1 to Core 126 busy](docs/images/activity-monitor-126-cores.jpg)

*Activity Monitor with 126 shell loops at 126 CPUs (`cores126-desk-20261224-020401`).*

| Cores | What sets the limit |
|---|---|
| 32 | Apple's kernel for this platform is built for at most 32 CPUs. |
| 64 | We patched the compiled kernel to move and enlarge its per-CPU tables. One processor set then holds 64. |
| 126 | A second patch adds another processor set for the other cores. 127 boots too, the most the kernel's own locks allow. |
| 128 | The kernel's ticket locks can't count past 127. A third patch lets them, and `--cpus 128` applies it. The desktop ran on 128 for 76 minutes ([docs/KERNEL.md](docs/KERNEL.md#128-ticket-locks-in-steps-of-1)). |

**Why 64 was a wall.** The kernel tracks groups of CPUs (which are running, which may take work, which have something waiting) as a single 64-bit number, one bit per CPU. CPU 0 is bit 0, CPU 63 is bit 63, and there is no bit 64. On arm64, shifting a 1 left by 64 places wraps around to shift 0, so CPU 64 would land on CPU 0's bit and the two would be mistaken for each other. Making those numbers wider means changing every instruction that reads or writes them. That needs the kernel's source code, and Apple hasn't published the source for this release. Intel Macs stop at 64 cores for the same reason.

**How we got past it.** Those numbers belong to a processor set, and Apple's kernel is built with one. Our patch gives it a second: CPUs 0 to 63 stay in the first and the rest go in the second, so two CPUs that share a bit are never in the same number.

**What 128 costs.** It is faster at some work and slower at other work than 64:

- Heavy computing gains: Cinebench 2026 scores 58% more on 128 cores than on 64, and HPL with OpenBLAS runs 42% faster (1,459 against 1,028 Gflops).
- Geekbench 7's multi-core score is 22% higher (28,849 against 23,652). It was lower until a fix for macOS's malloc, which lost memory on CPUs above 62.
- Starting many small programs was 19% slower or worse, measured before that fix ([docs/BENCHMARKS.md](docs/BENCHMARKS.md#64-against-128-cores)).
- Apple's own math library, Accelerate, is slower with 126 threads than with 64 ([docs/HPL.md](docs/HPL.md)), and so is some work inside the kernel.
- Sleep, most apps and long uptimes are untested.

To start another number, pass it to `astra-pack`, for example `--cpus 64`.

![Activity Monitor's CPU History on the Astra, Core 1 to Core 64 busy under HPL](docs/images/activity-monitor-64-cores.jpg)

*Activity Monitor during HPL at 64 CPUs (`m11-desk64-20261218-101219`).*

Details: [docs/KERNEL.md](docs/KERNEL.md#beyond-32-m11).

## How it works

Malum translates Apple's `vma2` (Apple VM platform) kernelcache from arm64e to ARMv8.2 and boots it at EL1 with a tiny EL2 stub. Neoverse N1 is the same CPU class as the Pi 5's Cortex-A76, so the translation carries over. This repo adds what the Altra needs:

- a UEFI loader that reads the ACPI tables and hands Malum's EL2 stub the board's addresses ([docs/BOOT-FLOW.md](docs/BOOT-FLOW.md));
- the Malum files it needs, with an Altra target added ([malum/](malum/README.md));
- a test harness that boots, logs and recovers the Astra unattended over its BMC.

Background: [docs/AUDIT.md](docs/AUDIT.md). Hardware facts and open questions: [docs/HARDWARE.md](docs/HARDWARE.md). Kernel findings: [docs/KERNEL.md](docs/KERNEL.md).

## Layout

| Path | Contents |
|---|---|
| `loader/` | UEFI loader (`MalumAmpere.efi`) |
| `harness/` | Scripts for your computer: build, install, power, console logging, boot, recovery |
| `.claude/settings.json` | Claude Code command allow/deny rules |
| `machines/` | One config per machine, and the picture macOS shows of it ([credits](machines/astra/LICENSE.md)) |
| `malum/` | Malum files used here, with the Altra target (MIT) |
| `bench/desktop/` | How fast the desktop feels, on the Astra and on a Mac ([README](bench/desktop/README.md)) |
| `bench/hpl/` | HPL (Linpack) build for macOS ([docs/HPL.md](docs/HPL.md)) |
| `third_party/ProjectMalum/` | Unmodified Malum (submodule, optional, for reference) |
| `docs/` | Audit, boot flow, hardware notes, bring-up log |
| `logs/` | Local serial logs (git-ignored) |

## Machines

| Name | Role |
|---|---|
| **astra** | Thelio Astra. Linux on its own NVMe (build host, recovery); macOS on a dedicated second NVMe. |
| **astra-bmc** | The Astra's BMC: power control and host serial console. |
| **astra-jump** | The computer that runs the harness: any Linux computer on the same network ([Your computer](#your-computer)). Ours is a Raspberry Pi 5. |

## Setup

From a fresh Linux install to the macOS desktop, by hand. Each step says where to run it: **on the Astra** (its Linux) or **on your computer**, which can be any Linux computer on the same network. If you use Claude Code, see also [docs/CLAUDE-CODE.md](docs/CLAUDE-CODE.md); nothing here needs it.

The scripts and boots below have all run on the Astra, but nobody has followed this page from a fresh install yet, and a few of its one-line commands are new. If a step fails, please open an issue. Times come from the [bring-up log](docs/BRINGUP-LOG.md); steps without one haven't been timed.

### What you need

- **The machine:** An Ampere Altra or Altra Max with one socket and UEFI, Secure Boot off. Only the Thelio Astra with 128 cores has been tested; [docs/HARDWARE.md](docs/HARDWARE.md#another-ampere-system-m10) lists what another one must have, and [other chips](docs/HARDWARE.md#other-altra-chips). macOS gets 256 GiB of RAM, or all of it if there is less, unless you pass `--ram=GIB` to `astra-pack` (8 or more).
- **A drive for Linux:** With Ubuntu 26.04 for arm64. It builds everything, holds the loader and is the way back after a failed boot. The macOS image alone is 25.6 GB and gets unpacked beside it; allow 100 GB.
- **A second NVMe for macOS:** 500 GB or more (the partitions take 415 GiB). **The scripts erase all of it.** One drive for both won't do: `astra-install` writes a new partition table, the setup expects fixed partition numbers, and the scripts refuse a drive that Linux uses.
- **A USB network adapter:** With the ASIX AX88179 chip (`0b95:1790`), the only one this repo has a macOS driver for. SSH, and so the desktop setup, needs it. The board's I210 port works too, with Apple's driver, but the first setup was only done over this adapter: see [Built-in Intel I210 Ethernet port](#built-in-intel-i210-ethernet-port). The driver for its Broadcom ports [works, but is new](#sfp28-25-gbs-ports).
- **A serial console and power control:** The Astra's BMC does both. For other ways, see [Without this BMC](#without-this-bmc).
- **Your computer:** Linux, on the same network as the Astra and its BMC. It must be a second computer, because the Astra reboots during the steps. Ours is a Raspberry Pi 5. A Mac hasn't been tried; see [Your computer](#your-computer).
- **The macOS restore image:** `UniversalMac_27.2.1_26B131_Restore.ipsw`, 25.6 GB, from Apple (step 5). No other version works: the patches are addresses in this kernel.
- **A GPU (optional):** An AMD Polaris 10 or 11 card with HDMI, an RX 6700 XT, an RX 9070 XT, a Radeon PRO W7700 with a passive DisplayPort to HDMI adapter, an Nvidia RTX 3060, or an RTX A2000 12GB, RTX A4000 or RTX PRO 6000 Blackwell Max-Q with a DisplayPort monitor; [docs/GPUS.md](docs/GPUS.md) lists them. Without one, the CPU draws the desktop on the BMC's VGA.

### 1. Prepare Linux on the Astra

On the Astra, install the build tools:

```bash
sudo apt update
sudo apt install -y openssh-server build-essential gnu-efi efibootmgr rsync curl git python3 liblzfse1 python3-cryptography gdisk clang lld llvm
```

The scripts run `sudo` over SSH, where it can't ask for a password, so let your user run it without one:

```bash
echo "$USER ALL=(ALL) NOPASSWD: ALL" | sudo tee /etc/sudoers.d/malum
```

To see Linux's boot messages on the serial console too, set this in `/etc/default/grub`, then run `sudo update-grub` and reboot:

```bash
GRUB_CMDLINE_LINUX_DEFAULT="console=tty0 console=ttyAMA0,115200"
```

If that boot stalls for two minutes on `systemd-networkd-wait-online`, add `optional: true` to each unused interface in `/etc/netplan/*.yaml`, run `sudo netplan generate` and reboot.

**It worked if** `sudo -n true && echo ok` prints `ok`.

### 2. Set up your computer

On your computer (Debian, Ubuntu or Raspberry Pi OS):

```bash
sudo apt update
sudo apt install -y git openssh-client rsync ipmitool sshpass python3 python3-websocket python3-pil
git clone https://github.com/geerlingguy/macos-on-ampere.git
cd macos-on-ampere
git submodule update --init malum/windfall
cp harness/altra.env.example harness/altra.env
```

`malum/windfall` holds the graphics code, and `astra-pack` fails without it. Run all later commands from this folder.

Fill in `harness/altra.env`: the names or addresses of the Astra and its BMC, and a user on each. Leave `BOOTNEXT_ID` empty until step 4. In the BMC, that user must be an Administrator, or it can't open the console.

Make an SSH key if you have none (`ssh-keygen -t ed25519`), and copy it to the Astra. macOS will accept the same key. Then log in to the BMC's console once to accept its host key, because `sshpass` fails on an unknown one:

```bash
source harness/altra.env
ssh-copy-id "$ASTRA_USER@$ASTRA_HOST"
ssh -p "$BMC_CONSOLE_PORT" "$BMC_USER@$BMC_HOST"
```

Leave that console with `Enter`, `~`, `.`. The scripts read the BMC's password from the environment. Set it in each terminal you use:

```bash
read -rsp 'BMC password: ' IPMI_PASSWORD; export IPMI_PASSWORD
```

**It worked if** `harness/astra-power status` prints `Chassis Power is on`, and `harness/astra-wait-linux 10` prints `linux up`.

### 3. Describe the machine

On the Astra, look up the macOS drive's serial number, the USB controller that the network adapter is plugged into, and the GPU if macOS should have one:

```bash
lsblk -do NAME,MODEL,SERIAL,SIZE              # the drive macOS may ERASE
lsblk -o NAME,SERIAL,MOUNTPOINTS              # must show nothing mounted from it
readlink -f /sys/bus/usb/drivers/ax88179_178a/*:*   # the adapter; take the last address before /usb, like 0003:04:00.0
lspci -Dnn | grep -iE 'vga|display'           # the GPU, like 0004:01:00.0
```

On your computer, give them to `astra-machine`; leave out the last one without a GPU. These are our values:

```bash
harness/astra-machine astra 51IF300SFQH1 0003:04:00.0 0004:01:00.0
```

It reads the machine's addresses from ACPI, sysfs and the kernel log, and its names from SMBIOS, as root on its Linux, and writes `machines/astra.conf`. It refuses a drive that this Linux uses. For another name than `astra`, set `MACHINE` in `harness/altra.env` too. Everything that boots or installs macOS reads that file, and nothing machine-specific is compiled in. Run it again after moving a card, drive or adapter. It takes a few seconds. About This Mac shows `MODEL`, `CHIP` and `CPU_MHZ` from that file, so change those to call the machine something else.

**It worked if** it prints `wrote .../machines/astra.conf`, and `MACOS_NVME_SERIAL` in that file is the drive you mean.

### 4. Build and try the loader

On your computer:

```bash
harness/astra-build     # builds MalumAmpere.efi on the Astra and copies it to build/efi/; a few seconds
```

On the Astra, once, add a UEFI entry for it. The entry stays out of the boot order, so normal boots still go to Linux:

```bash
esp=$(findmnt -no SOURCE /boot/efi)
sudo efibootmgr --create-only --disk "/dev/$(lsblk -no PKNAME "$esp")" --part "$(cat "/sys/class/block/${esp##*/}/partition")" --label Malum --loader '\EFI\malum\MalumAmpere.efi'
```

It lists the entries. Put the number of `Malum` (`0001` for `Boot0001`) in `BOOTNEXT_ID` in `harness/altra.env`.

Now boot it once. Without a macOS payload, the loader prints what it finds in the machine and returns:

```bash
harness/astra-cycle inventory build/efi 'returning to the boot manager' 600
```

`astra-cycle` copies the files to `EFI/malum/` on the Astra, reboots into them, logs the serial console to `logs/`, then power-cycles and waits for Linux. From reboot to Linux's login takes about 3 minutes on the Astra.

**It worked if** it ends with `cycle inventory: console result 0`, and the log lists the CPUs, GIC, UART and memory.

### 5. Get the macOS files

On the Astra, download the restore image from Apple:

```bash
sudo mkdir -p /srv/ipsw && sudo chown "$USER" /srv/ipsw
curl -fL -C - -o /srv/ipsw/UniversalMac_27.2.1_26B131_Restore.ipsw \
  https://updates.cdn-apple.com/2026FallFCS/c202a724-db7e-4d56-917b-110aa0226507/UniversalMac_27.2.1_26B131_Restore.ipsw
```

Its SHA-256, as [ipsw.io](https://www.ipsw.io/download/VirtualMac2,1/26B131) lists it, is `233e85a09887579d47d0b195e7db72be7f204261059c6946f719acf6b300814f`.

On your computer, copy the tools over:

```bash
source harness/altra.env
rsync -a --exclude build malum/ "$ASTRA_USER@$ASTRA_HOST:malum/"
```

On the Astra, extract what macOS needs. This decrypts Apple's images with the key that Apple's server hands out, so it needs internet access:

```bash
cd ~/malum
python3 malum-xlate/extract_ipsw.py /srv/ipsw/UniversalMac_27.2.1_26B131_Restore.ipsw --ramdisk --images --decrypt
MALUM_LZFSE_SO=/usr/lib/aarch64-linux-gnu/liblzfse.so.1 python3 malum-xlate/dmg_to_raw.py \
  build/macos27-rootfs/022-22150-178.dmg build/work/basesystem.raw
```

**It worked if** the first command prints `[KC]`, `[DT]`, `[RAMDISK]` and an `[AEA-DONE]` line for each decrypted image, and the second ends with `[DMG->RAW DONE]`. Both can be run again; finished files are kept.

### 6. Try macOS without touching a drive

Before erasing anything, boot Apple's restore ramdisk to a shell. On your computer:

```bash
harness/astra-pack --with-ramdisk       # translates the kernel on the Astra and writes build/efi/payload.bin
harness/astra-cycle ramdisk build/efi
```

**It worked if** the result is 0 and the end of the log (`logs/ramdisk-*.log`) shows a `root#` prompt, about half a minute after XNU starts. If it hangs instead, `harness/astra-power cycle` brings Linux back. Compare the log with the [bring-up log](docs/BRINGUP-LOG.md).

### 7. Install macOS

**This erases the macOS drive.** The scripts pick it by the serial in `machines/astra.conf`, and stop if it is mounted. On your computer:

```bash
harness/astra-install build/work/basesystem.raw   # erases the drive; writes and verifies Apple's Base System
harness/astra-install-macos write                 # adds the system, its Cryptexes and our setup script
harness/astra-pack --nvme-root
harness/astra-cycle setup build/efi 'SETUP: (DONE|FAILED)|panic\(cpu' 1500
```

The last command boots the Base System. When its log shows the `-sh-3.2#` prompt (`tail -f logs/setup-*.log`), start the setup from a second terminal, with `IPMI_PASSWORD` set there too:

```bash
harness/astra-console-send 'sh -c "$(head -c 65536 /dev/disk0s6)"'
```

It makes the remaining volumes and fills them, in about a minute. After `SETUP: DONE`, `astra-cycle` brings Linux back. Then finish with the one thing macOS can't do itself:

```bash
harness/astra-install-macos finish
```

**It worked if** both installs print `wrote and verified` for every image, and the log has `SETUP: DONE`. After `SETUP: FAILED`, start again from `astra-install-macos write`.

### 8. Boot macOS

macOS uses the same network adapter and address as Linux on the Astra, but has its own SSH host key. Name it in `~/.ssh/config` on your computer, with the Astra's address:

```
Host astra-macos
  HostName ASTRA_ADDRESS
  HostKeyAlias astra-macos
  User root
```

Then boot and log until the shell on the serial console is up. Unlike `astra-cycle`, this leaves macOS running:

```bash
harness/astra-pack --macos
harness/astra-console-log macos 'sh-3.2# *$' & sleep 3; harness/astra-boot build/efi; wait
```

**It worked if** `ssh root@astra-macos sw_vers` prints 27.2.1, about a minute after XNU starts. Don't connect earlier than that the first time, or SSH may save Linux's key under this name.

**The serial console is now a root shell without a password.** Root logs in over SSH with the key in `~/.ssh/id_ed25519.pub`, or the file `MACOS_SSH_KEY` named during `astra-install-macos write`.

Each `astra-boot` starts macOS once. To go back to Linux, run `sync` on macOS, then `harness/astra-power cycle` and `harness/astra-wait-linux`. Building, packing and `astra-boot` all need Linux running.

### 9. The desktop

With Linux running, on the Astra, install what the software renderer ([malum/altra-gpu](malum/altra-gpu/README.md)) needs:

```bash
sudo apt install -y meson ninja-build cmake pkg-config flex bison python3-mako python3-yaml python3-packaging zlib1g-dev libexpat1-dev llvm-21-dev libelf-dev
```

On your computer, build it, boot macOS with it, and set up an account over SSH:

```bash
harness/astra-gpu                       # about 5 minutes the first time
harness/astra-pack --macos --desktop
harness/astra-console-log desktop 'sh-3.2# *$' & sleep 3; harness/astra-boot build/efi; wait
harness/astra-desktop                   # once ssh root@astra-macos works
```

`astra-desktop` makes an administrator called `astra` with a random password, kept in `~/.config/astra-macos-user` on your computer, and **macOS logs it in without asking**. Go back to Linux as in step 8, then boot the same payload again:

```bash
harness/astra-console-log desktop 'sh-3.2# *$' & sleep 3; harness/astra-boot build/efi; wait
harness/astra-screenshot desktop.png    # what the VGA shows, through the BMC
```

**It worked if** the BMC's screen shows the menu bar, the Dock and the wallpaper. The first boots compile shaders for minutes, with unfinished patches on screen, and app icons fill in a few minutes after the login. If the screen stays black, the Metal plug-in on macOS is not the one `astra-pack` trusted: run `astra-desktop` again and reboot.

### 10. A GPU (optional)

Give `astra-machine` the card's address (step 3) first. The card draws the desktop on its HDMI port, and apps get Metal compute on it.

With Linux running, on the Astra:

```bash
sudo apt install -y libdrm-dev lld-21 zstd linux-firmware
```

On your computer:

```bash
harness/astra-polaris record            # records amdgpu's answers about this card; once per card
harness/astra-polaris build             # about 15 minutes the first time
harness/astra-pack --macos --desktop    # again, to trust the card's Metal bundle
harness/astra-console-log gpu 'sh-3.2# *$' & sleep 3; harness/astra-boot build/efi; wait
harness/astra-polaris install           # once ssh root@astra-macos works
harness/astra-polaris start             # starts the card, for this boot
```

**It worked if** this passes on macOS, as root:

```bash
cd /usr/local/malum-gpu/polaris && ./windfall-amdgpu client-run fill.paco --check fill-buffer
```

Then let the card draw the desktop from the next boot on, and boot again:

```bash
harness/astra-polaris boot MALUM_GPU_SCANOUT=16 MALUM_GPU_SCANOUT_ONLY=1   # if the card drops off the bus under load: add GFX_INIT_ARGS="--power-limit 110"
```

**It worked if** the desktop is on the card's HDMI port, and `/var/log/malum_polaris.log` on macOS says `WindowServer's renderer runs on the card`. `harness/astra-polaris boot-off` undoes it. [Desktop and GPU notes](#desktop-and-gpu-notes) has the details, and what to do after swapping cards.

An Nvidia RTX 3060 12GB can draw the desktop and apps' windows too, shown over VGA and the card's HDMI port, up to 1920x1080 at 60 Hz so far. DisplayPort works at 3840x2160 and 60 Hz, also on an RTX A2000 12GB, an RTX A4000 and an RTX PRO 6000 Blackwell Max-Q, which have only DisplayPort. On the A2000 and A4000, an HDMI monitor works through a passive adapter, at 1920x1080 and 60 Hz so far. The payload needs a machine config made with that card in the slot. After `astra-polaris install` and `boot`:

```sh
harness/astra-nvidia build
harness/astra-nvidia install   # from the next boot on
```

**It worked if** `/var/log/malum_polaris.log` says `WindowServer's renderer runs on the Nvidia card`. If the card doesn't start or its renderer keeps crashing, the CPU draws the desktop. `harness/astra-nvidia remove` undoes it.

### Your computer

The scripts in `harness/` only need Bash and a few tools, on any Linux computer that reaches the Astra and its BMC. We run them on a Raspberry Pi 5 with Pi OS, which we call `astra-jump`; there is nothing special about it.

| Scripts | Reach | Beyond Bash, `ssh` and `rsync` |
|---|---|---|
| `astra-machine`, `astra-build`, `astra-pack`, `astra-gpu`, `astra-install`, `astra-install-macos`, `astra-boot`, `astra-wait-linux`, `astra-polaris build` and `record`, `astra-nvidia build` | The Astra's Linux, over SSH | `sha256sum` |
| `astra-desktop`, `astra-picture`, the other `astra-polaris` and `astra-nvidia` commands | macOS, over SSH | `python3` |
| `astra-power` | The BMC, IPMI over LAN | `ipmitool` |
| `astra-console-log`, `astra-console-send` | The BMC's console, SSH on port 2200 | `sshpass`, `setsid`, `stdbuf`, `timeout` |
| `astra-cycle` | All of the above but macOS | The same |
| `astra-screenshot` | The BMC's remote screen, HTTPS | `timeout`, `python3-websocket`, `python3-pil` |

On a Mac, none of them have been tried. The console scripts won't run on what macOS ships: they need Bash 4.2 or later, GNU coreutils (`stdbuf`, `timeout`) and `setsid` from util-linux.

### Without this BMC

The console is the UART in ACPI's SPCR table, at 115200 baud, 8N1. The Astra's BMC (OpenBMC) serves it over SSH on port 2200, with a password. For another BMC, change `bmc_console` in `harness/lib.sh` and the last line of `harness/astra-console-send` to its console command.

With a serial cable and no BMC, the scripts in the first two rows above still work. Do the rest by hand:

- Instead of `astra-cycle NAME DIR`, open the port in a terminal program that logs (`tio`, `minicom`), run `harness/astra-boot DIR`, and afterwards hold the power button to turn the machine off, then turn it on. That boot goes to Linux.
- Type the setup command of step 7 by hand, don't paste it: XNU drops everything past 32 characters that arrive at once.
- Without a VGA output through a BMC, the desktop needs a display that UEFI itself draws to, or a GPU from [docs/GPUS.md](docs/GPUS.md).

## Desktop and GPU notes

Run `astra-desktop` again whenever the Metal plug-in or the renderer changes: macOS only loads the exact builds that `astra-pack --desktop` trusted, and the screen stays black with an older plug-in. When that plug-in can draw OpenGL windows, `astra-pack` also adds the boot argument `malum_opengl=1`, which puts OpenGL on the card; `--extra-args=malum_opengl=0` leaves OpenGL on the CPU. The renderer logs to `/var/log/malum_gpud.log`. `astra-desktop` also turns off three of the user's agents that spin forever without an Apple Account here, about 6 CPUs between them: `imagent`, `axassetsd` and `intelligenceflowd`. To turn one back on, run `sudo launchctl enable user/501/com.apple.imagent` on macOS and log in again.

About This Mac, System Settings and System Information show a picture of the Thelio Astra, which `astra-desktop` installs with `harness/astra-picture`. For another machine, put a square 1024-pixel PNG through `machines/make-icns.py` into `machines/NAME/picture.icns`, with a `LICENSE.md` beside it whose `> ` line becomes the bundle's copyright notice; without one, macOS keeps its generic picture. `harness/astra-picture remove` brings that back. The line with the cores and the clock comes from the payload, but the small About This Mac window reads a copy that `astra-desktop` saves for the user: run it again after changing `--cpus`, the language or the region.

Safari runs JavaScript with JavaScriptCore's JIT: Malum's EL1 shim emulates the instructions it uses that the Neoverse N1 lacks. Older images had a `local.malum-nojit` login agent and a locked reopen list instead; `astra-desktop` removes both. Without `malum_opengl=1`, OpenGL uses Apple's software renderer, because Apple's OpenGL-on-Metal layer rejects our older Metal plug-ins.

The plug-in itself is in `/System/Library/CoreServices/CoreTypes.bundle/Contents/Library/org.malum.gpu`, on the writable Data volume, with a link in `/Library/GPUBundles` where Metal looks. WebKit's sandbox doesn't let Safari's GPU process load code from `/Library/GPUBundles`, so without this Safari draws pages on the CPU. Safari draws WebGL on the card too. A web page whose shader never ends can freeze the whole desktop, because nothing resets the card; to turn WebGL off, run `sudo touch /Library/GPUBundles/malum-no-webgl` and open Safari again.

Apps get Metal too: `astra-desktop` also installs `local.malum-appgpud`, which starts one renderer per app, running as `nobody`, and logs to `/var/log/malum_appgpud.log`. Every app gets a Metal device unless `/Library/GPUBundles/malum-apps` exists; then only the programs named in it do, one name per line or separated by spaces (for example `iconservicesagent Finder Dock`). Apps left out draw nothing where CoreAnimation renders in their own process, such as Activity Monitor's process list, so use it only for debugging. A new build of the desktop's renderer gets its shaders before it is installed: `astra-desktop` compiles those for every kind of draw seen on this Mac so far, about 20 s. An app's renderer compiles the shaders of new draws on eight helper threads before drawing, and keeps them in `/usr/local/malum-gpu/appcache`. With that cache empty, many app icons take longer than RenderBox waits (5 s), and icon services keeps a grid placeholder for them. So `astra-desktop` also installs `local.malum-iconwarm`. Once per renderer build, after the login, it draws every app's icon until no new shaders appear (a few minutes), then draws each app's icon once more on its own (the Apps icon alone takes longer than 5 s among the others), clears the Dock's own icon cache, and has icon services and the Dock draw them again. It logs to `/var/log/malum_iconwarm.log`. To draw the icons again by hand, run this as root on macOS:

```bash
rm -rf "$(sudo -u astra getconf DARWIN_USER_CACHE_DIR)com.apple.iconservices" /Library/Caches/com.apple.iconservices.store
killall -9 iconservicesd; killall -9 iconservicesagent
```

### GPUs

With a GPU in the machine config, macOS lists the card (System Information shows "AMD Radeon RX 460 Graphics" for the RX 460) and the kext publishes pectin's `WindfallAccelerator` for it. The boot argument `altra_gpu=0` leaves the card alone. The Astra's UEFI doesn't post the Polaris cards, so it needs pectin's tools once per boot. `astra-polaris build` makes them on the Astra's Linux, and `install` and `start` put them on macOS and run them ([Setup, step 10](#10-a-gpu-optional)).

`start` runs `windfall-amdgpu post` (the VBIOS's ASIC_Init) and `gfx-init` (firmware through the SMU, then the GFX ring for the kernel), leaving the memory clock to power management. For steady benchmark numbers, hold it at its top level until the next boot with `windfall-amdgpu clocks --mclk-level max`: short jobs otherwise finish before the clock rises. After that any user can run Metal kernels compiled by `windfall-aco` on the card, for example `/usr/local/malum-gpu/polaris/windfall-amdgpu client-run fill.paco --check fill-buffer`. Metal apps reach the card through pectin's `WindfallMetal.bundle`, a compute-only Metal device that `install` puts in `/Library/GPUBundles`: `MTLCopyAllDevices` lists it once `start` has run, as `cd /usr/local/malum-gpu/polaris && ./windfall-metal-test --system` shows (blits, then compute kernels compiled from Metal source by Apple's front end and `windfall-aco`'s compiler). It is headless and removable, so it is never the default device, and WindowServer gets none: WindowServer and the VGA output still use Malum's renderer. Apple's own programs load the bundle only from a payload packed after it was built, because `astra-pack` puts its CDHashes in the trust cache; rebuild the payload whenever you rebuild the bundle.

The GPU also reaches 256 MiB of host RAM below 4 GiB, since its addresses have 40 bits and macOS's RAM lies higher. `astra-machine` picks this window from Linux's memory map (`GPU_DMA_PA`), and the loader refuses to boot unless UEFI leaves it free. The kext turns bus mastering on only if the GPU's SMMU passes DMA through untranslated, and maps the window cached: the Altra's PCIe snoops the CPU's caches, once the kext clears the GPU's Enable No Snoop bit. `cd /usr/local/malum-gpu/polaris && ./host_dma.mac` checks it, with the desktop off the card (its renderer holds half the window).

Mesa's radeonsi, the GL and Gallium driver Linux uses for this card, also runs on macOS here: `ac_windfall_drm.c` gives it the kernel interface it expects, over the same accelerator. `build` makes `si_probe.mac`, which tests it, and `malum_gpud.macsi`, the desktop's renderer: Windfall's `renderer/`, on Mesa 26.3.3 without LLVM. radeonsi asks the kernel about the card at start, and macOS has no amdgpu to answer, so `astra-polaris record` saves amdgpu's answers once while Linux runs, in `build/polaris/DEVICE-REV.rec` (for example `67ef-cf.rec`).

After `install` and `start`, `cd /usr/local/malum-gpu/polaris && ./si_probe.mac /dev/null` clears and copies buffers and textures on the card, checks them from the CPU, and times a GPU copy. It runs as root, because it sets the card's tiling tables as amdgpu does. DCC compression and 2D tiling are off for now, since both still go wrong here; `AC_WINDFALL_DCC=1` and `AC_WINDFALL_2D=1` turn them back on. radeonsi's GTT buffers live in the host window (128 MiB per process, `AC_WINDFALL_GTT_MB`), so reading the GPU's results back runs at about 10 GB/s, against 78 MB/s from VRAM.

After `astra-polaris boot MALUM_GPU_SCANOUT=16 MALUM_GPU_SCANOUT_ONLY=1`, the boot job `local.malum-polaris` starts the card, sets the HDMI mode and starts WindowServer's renderer on radeonsi, drawing straight into the card's display buffers (GPU direct). It falls back to llvmpipe if the card doesn't start, and `start` then does nothing. Without `MALUM_GPU_SCANOUT_ONLY=1` the VGA output shows the desktop too, 30 times a second. `boot-off` goes back to llvmpipe at boot. The job's log is `/var/log/malum_polaris.log`.

`harness/astra-polaris desktop`, after `start`, switches the running renderer to radeonsi, and `desktop-off` switches it back to llvmpipe. Use these for tests only: after a switch, whatever the old renderer drew and WindowServer keeps (icons, glyphs, blurred backgrounds) comes up blank or garbled until it is drawn again. The boot job avoids this, because the card's renderer is the first one WindowServer meets.

The card's HDMI port can show the desktop too, a copy of the VGA picture. As root on macOS, in `/usr/local/malum-gpu/polaris`, run `./windfall-amdgpu modeset --hdmi` (the monitor's preferred mode from its EDID, and a test pattern), then `./windfall-amdgpu mirror`: the kernel then copies every change on the screen to the card as well as to the VGA. `./windfall-amdgpu mirror-off` stops it and `./windfall-amdgpu off` turns the output off. Both screens must have the same size for a full copy; the CPU moves every pixel. The firmware comes from Linux's `linux-firmware` and stays out of git.

Other Polaris 10 and 11 cards (RX 470/480/570/580/590, RX 460/560) should work the same way, but only the RX 460 and the RX 580 have run on the Astra so far; [docs/GPUS.md](docs/GPUS.md) lists them by PCI ID, with what is tested. pectin picks the firmware, golden registers and shader-engine count from the PCI ID, and refuses other chips, Polaris 12 (RX 540/550) included. After a swap, under Linux:

```bash
harness/astra-machine astra SERIAL USB GPU   # new IDs and BARs; compare the VRAM BAR with lspci -vv
harness/astra-polaris record                 # this card's recording, build/polaris/DEVICE-REV.rec
harness/astra-polaris build                  # firmware for both families
harness/astra-pack --macos --desktop
```

Then boot, `install` (which refuses if the card has no recording) and `start` as above.

The RX 6700 XT, the PRO W7700 and the RX 9070 XT need no recording: skip `record` for them. From macOS's next boot on the card draws the desktop: on its HDMI port and the VGA with `harness/astra-polaris boot MALUM_GPU_SCANOUT=16`, or on the VGA only with `harness/astra-polaris boot` alone. macOS offers the resolutions of the connected monitor. See [docs/GPUS.md](docs/GPUS.md#rx-6700-xt-navi-22-bring-up).

The PRO W7700 and the RX 9070 XT also encode and decode H.264 and HEVC video, for programs that use macOS's VideoToolbox, such as ffmpeg, OBS and HandBrake. After `install`, run `harness/astra-polaris video` once; it needs the Command Line Tools on macOS (below). From then on, `windfall video` starts a program that finds the card's encoder and decoder:

```bash
windfall video ffmpeg -hwaccel videotoolbox -i in.mp4 -c:v hevc_videotoolbox -b:v 8M -tag:v hvc1 out.mp4
windfall video /Applications/OBS.app/Contents/MacOS/OBS
```

[Windfall's guide](https://github.com/geerlingguy/windfall/blob/master/package/README.md) has the encoder names for OBS and HandBrake. Programs started any other way still encode on the CPU. `harness/astra-polaris video-off` removes it. The service's log is `/var/log/windfall_video.log`.

Sound over the card's HDMI or DisplayPort works on the RTX PRO 6000, the RTX A2000 and the RTX A4000, heard on a DisplayPort monitor on 2026-12-29. Other cards are untested on the Altra. macOS gets a sound output while a monitor with speakers is connected. The kernel driver turns the card's HD Audio function on if the machine config has the card's DMA window; for a card that UEFI gives no addresses (the RTX PRO 6000 Blackwell), run `astra-machine` again first, which adds `GPU_SOUND_BARS`. Then run `harness/astra-polaris sound` with macOS up (it needs the Command Line Tools), and `astra-pack` and boot the new payload: macOS loads the plug-in only if the payload lists it. `harness/astra-polaris sound-off` removes it. The service's log is `/var/log/windfall_audio.log`.

`harness/astra-polaris menu` puts [Windfall's icon](https://github.com/geerlingguy/windfall/blob/master/package/README.md#the-icon-in-the-menu-bar) in the menu bar, the same app as on a Raspberry Pi 5. It shows the card and whether it runs, and its load and temperature while the menu is open. Run it once after `install`, with macOS up; it needs the Command Line Tools. The icon then opens at every login. `harness/astra-polaris menu-off` removes it.

llama.cpp runs on the card through `WindfallMetal.bundle` (as root on macOS, after `start`). Building it needs Apple's Command Line Tools, which `softwareupdate` installs without an Apple ID, and cmake:

```bash
touch /tmp/.com.apple.dt.CommandLineTools.installondemand.in-progress
softwareupdate -i "Command Line Tools for Xcode 27.3-27.3"   # the label softwareupdate -l shows
python3 -m pip install --user cmake && export PATH=$HOME/Library/Python/3.9/bin:$PATH
git clone https://github.com/ggml-org/llama.cpp && cd llama.cpp
git apply /path/to/malum/windfall/metal/llama.cpp/ggml-metal-device.patch
cp /path/to/malum/windfall/metal/llama.cpp/mul_mm_gcn.metal ggml/src/ggml-metal/kernels/
cmake -B build -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF && cmake --build build -j32 --target llama-bench llama-simple
GGML_METAL_DEVICE_NAME="RX 460" GGML_METAL_SIMDGROUP_REDUCTION=1 GGML_METAL_SIMDGROUP_MM=1 GGML_METAL_NO_RESIDENCY=1 \
GGML_METAL_MUL_MM_GCN=1 \
  ./build/bin/llama-bench -m MODEL.gguf -ngl 99
```

`GGML_METAL_SIMDGROUP_MM=1` turns on the matrix-matrix kernels, about 5× faster on prompts, and `GGML_METAL_MUL_MM_GCN=1` a faster multiply written for these cards. [docs/BENCHMARKS.md](docs/BENCHMARKS.md#gpu-rx-580-against-rx-460) compares the RX 580 with the Altra's CPU.

## Built-in Intel I210 Ethernet port

macOS can use the Astra's own 1 Gb/s port (Intel I210) instead of the USB adapter, or beside it. Apple's driver runs it, and macOS sees it as a normal Ethernet adapter. It is off until the machine config names the port; `machines/astra.conf` in this repo does.

1. In the Astra's Linux, find the port. Ours is `0003:05:00.0`:

   ```bash
   lspci -Dnn | grep 8086:1533
   ```
2. On your computer, add that address to step 3's command, after the GPU (`''` without one), then build and boot the payload as before:

   ```bash
   harness/astra-machine astra 51IF300SFQH1 0003:04:00.0 0004:01:00.0 0003:05:00.0
   ```

**It worked if** System Settings > Network lists "Ethernet Adapter (en1)" with an address, or `ssh root@astra-macos ipconfig getifaddr en1` prints one. That address differs from the USB adapter's, so change `HostName` in `~/.ssh/config` if you unplug the adapter.

It received 30 GB at 117 MB/s without an error, where the USB adapter has to stay at 20 MB/s for large downloads. Sending reaches the same speed, but only 70 to 95 MB/s when a program writes in small pieces. It has had two clean boots, and it recovers by itself when the cable is pulled and put back. The boot argument `altra_i210=0` hides the port. How it works and what was tested: [docs/I210.md](docs/I210.md).

## SFP28 25 Gb/s ports

The Astra's two SFP28 ports (Broadcom BCM57414) have a driver of ours, because macOS has none. It reached 9.4 Gb/s each way over a 10 Gb/s switch, and 17.9 Gb/s from one port to the other with 25 Gb/s links. Both ways at once, it sends 9.1 and receives 9.2 Gb/s over that switch. It is off until the machine config names the ports; `machines/astra.conf` in this repo does.

1. In the Astra's Linux, find the ports. Ours are `0002:03:00.0` and `0002:03:00.1`:

   ```bash
   lspci -Dnn | grep 14e4:16d7
   ```
2. On your computer, add both to step 3's command, after the I210 (`''` without one), then build and boot the payload as before:

   ```bash
   harness/astra-machine astra 51IF300SFQH1 0003:04:00.0 0004:03:00.0 0003:05:00.0 0002:03:00.0,0002:03:00.1
   ```
3. Plug in a cable. macOS lists the ports in System Settings > Network and asks for their addresses; in the first boot, only once a user had logged in. If they aren't there, have it look for new ports:

   ```bash
   ssh root@astra-macos networksetup -detectnewhardware
   ```

**It worked if** System Settings > Network lists "Ethernet SFP28 1" with an address, or `ssh root@astra-macos ipconfig getifaddr bnxt0` prints one. The boot argument `altra_sfp=0` turns the driver off. Design, limits and what to test: [docs/SFP28.md](docs/SFP28.md).

## Test loop

```bash
harness/astra-build                     # build the loader on the Astra → build/efi/
harness/astra-pack [OPTIONS]            # translate the kernel and pack payload.bin → build/efi/
harness/astra-cycle NAME ARTIFACT_DIR   # boot once → log serial → power-cycle → wait for Linux (off/on if it stays away)
harness/astra-screenshot OUT.png        # save what the VGA screen shows, through the BMC
```

`ARTIFACT_DIR` (normally `build/efi`) replaces the contents of `EFI/malum/`. `astra-pack` passes its options to `pack_altra.py`: `--with-ramdisk` boots Apple's restore ramdisk in single-user mode, `--nvme-root` boots the Base System on the NVMe the same way, `--macos` boots the full system, `--cpus=N` starts 1 to 128 CPUs (default: all the machine has; above 32 the kernel's per-CPU arrays are moved, and above 64 some work is slower, see [docs/KERNEL.md](docs/KERNEL.md#beyond-32-m11)), `--pset-split=N` puts the CPUs from N on in a second processor set to test that part with 64 or fewer, `--ticket-patch` changes the kernel's locks as for 128 CPUs, to test that with 65 to 127, `--ram=GIB` gives macOS 8 to 508 GiB (default 256; more is less tested, see [docs/HARDWARE.md](docs/HARDWARE.md#open-questions)), `--screen` puts the console on the VGA screen (typing stays on serial; see it with `harness/astra-screenshot`), `--extra-args='...'` adds XNU boot arguments, and `--watch` makes the EL2 stub print where XNU is. With one CPU it does so many times a millisecond at first, then every 5 s, then resets the machine; with several, a spare CPU asks each of XNU's once after 200 s and again 45 s later, so it takes up to 127. Without a `payload.bin`, the loader prints the board inventory.

To use the shell, start `astra-cycle` with a `DONE_REGEX` that matches your last command's output, and type with `harness/astra-console-send 'COMMAND'` once the prompt is in the log. The default pattern power-cycles as soon as the prompt appears.

Each run writes `logs/NAME-YYYYMMDD-HHMMSS.log`. Pieces: `astra-power`, `astra-console-log`, `astra-console-send`, `astra-boot`, `astra-wait-linux`. Results go in [docs/BRINGUP-LOG.md](docs/BRINGUP-LOG.md); frame rates, frame times and latency also go in [docs/METRICS.md](docs/METRICS.md).

## License

GPL-3.0-or-later, except code linked into Apple's kernel or processes, which is MIT. See [LICENSING.md](LICENSING.md) for dependencies and clean-room rules. Malum is MIT (© cam396). The picture in `machines/astra/`, from Jeff Geerling's photo and made into an icon with help from [Cosmo](https://github.com/Cosmo), is CC BY-SA 4.0 and contains the System76 logo, by System76, Inc., from [system76/thelio](https://github.com/system76/thelio), recolored to white ([full notice](machines/astra/LICENSE.md)). All company and product names and logos are trademarks of their owners; this project is not affiliated with or endorsed by System76, Ampere or Apple. macOS itself is not included; you supply your own IPSW.
