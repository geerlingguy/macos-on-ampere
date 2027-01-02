<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Setup

From a fresh Linux install to the macOS desktop, by hand. Each step says where to run it: **on the Astra** (its Linux) or **on your computer**, which can be any Linux computer on the same network. If you use Claude Code, see also [docs/CLAUDE-CODE.md](CLAUDE-CODE.md); nothing here needs it.

Three computers appear below: the Astra, its BMC (power control and serial console), and your computer, which our logs call `astra-jump`.

The scripts and boots below have all run on the Astra, but nobody has followed this page from a fresh install yet, and a few of its one-line commands are new. If a step fails, please open an issue. Times come from the [bring-up log](BRINGUP-LOG.md); steps without one haven't been timed.

## What you need

- **The machine:** An Ampere Altra or Altra Max with one socket and UEFI, Secure Boot off. Only the Thelio Astra with 128 cores has been tested; [docs/HARDWARE.md](HARDWARE.md#another-ampere-system-m10) lists what another one must have, and [other chips](HARDWARE.md#other-altra-chips). macOS gets 256 GiB of RAM, or all of it if there is less, unless you pass `--ram=GIB` to `astra-pack` (8 or more).
- **A drive for Linux:** With Ubuntu 26.04 for arm64. It builds everything, holds the loader and is the way back after a failed boot. The macOS image alone is 25.6 GB and gets unpacked beside it; allow 100 GB.
- **A second NVMe for macOS:** 500 GB or more (the partitions take 415 GiB). **The scripts erase all of it.** One drive for both won't do: `astra-install` writes a new partition table, the setup expects fixed partition numbers, and the scripts refuse a drive that Linux uses.
- **A USB network adapter:** With the ASIX AX88179 chip (`0b95:1790`), the only one this repo has a macOS driver for. SSH, and so the desktop setup, needs it. The board's I210 port works too, with Apple's driver, but the first setup was only done over this adapter: see [I210.md](I210.md#turn-it-on). Its Broadcom ports [work too](SFP28.md#turn-it-on).
- **A serial console and power control:** The Astra's BMC does both. For other ways, see [Without this BMC](HARNESS.md#without-this-bmc).
- **Your computer:** Linux, on the same network as the Astra and its BMC. It must be a second computer, because the Astra reboots during the steps. Ours is a Raspberry Pi 5. A Mac hasn't been tried; see [Your computer](HARNESS.md#your-computer).
- **The macOS restore image:** `UniversalMac_27.2.1_26B131_Restore.ipsw`, 25.6 GB, from Apple (step 5). No other version works: the patches are addresses in this kernel.
- **A GPU (optional):** One of the AMD or Nvidia cards in [GPUS.md](GPUS.md), with a monitor. Without one, the CPU draws the desktop on the BMC's VGA.

## 1. Prepare Linux on the Astra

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

## 2. Set up your computer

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

## 3. Describe the machine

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

## 4. Build and try the loader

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

## 5. Get the macOS files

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

## 6. Try macOS without touching a drive

Before erasing anything, boot Apple's restore ramdisk to a shell. On your computer:

```bash
harness/astra-pack --with-ramdisk       # translates the kernel on the Astra and writes build/efi/payload.bin
harness/astra-cycle ramdisk build/efi
```

**It worked if** the result is 0 and the end of the log (`logs/ramdisk-*.log`) shows a `root#` prompt, about half a minute after XNU starts. If it hangs instead, `harness/astra-power cycle` brings Linux back. Compare the log with the [bring-up log](BRINGUP-LOG.md).

## 7. Install macOS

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

## 8. Boot macOS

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

## 9. The desktop

With Linux running, on the Astra, install what the software renderer ([malum/altra-gpu](../malum/altra-gpu/README.md)) needs:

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

## 10. A GPU (optional)

Give `astra-machine` the card's address (step 3) first. The card then draws the desktop on its own port, and apps get Metal on it. These steps are for AMD cards; for an Nvidia card, [add one more](#an-nvidia-card).

With Linux running, on the Astra:

```bash
sudo apt install -y libdrm-dev lld-21 zstd linux-firmware
```

On your computer:

```bash
harness/astra-polaris record            # Polaris cards only, such as the RX 460 and RX 580; once per card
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
harness/astra-polaris boot MALUM_GPU_SCANOUT=16   # the desktop on the card's port, and on the VGA too
```

**It worked if** the desktop is on the card's monitor, and `/var/log/malum_polaris.log` on macOS says `WindowServer's renderer runs on the card`. `harness/astra-polaris boot-off` undoes it. [USING-A-GPU.md](USING-A-GPU.md) has the details, and what to do after swapping cards.

### An Nvidia card

The payload needs a machine config made with that card in the slot. Run `astra-polaris install` and `boot` while an AMD card is in: `install` stops with an Nvidia card, because it finds no AMD one. Without an AMD card, copy `windfall-amdgpu`, `WindfallMetal.bundle` and the rest of `build/polaris` to macOS by hand, as `rtxa2000-1` in the [bring-up log](BRINGUP-LOG.md) did. Then:

```bash
harness/astra-nvidia build
harness/astra-nvidia install   # from the next boot on
```

**It worked if** `/var/log/malum_polaris.log` says `WindowServer's renderer runs on the Nvidia card`. If the card doesn't start or its renderer keeps crashing, the CPU draws the desktop. `harness/astra-nvidia remove` undoes it.

### An Intel Arc B-series card

Only Metal compute so far: the CPU draws the desktop. Make the machine config with the card in the slot, and have the files of an AMD card's steps above on macOS once (`astra-polaris install` and `boot`, with an AMD card in). Then:

```bash
harness/astra-polaris build && harness/astra-intel build
harness/astra-pack --macos --desktop    # trusts the new Metal bundle
harness/astra-intel install             # on the running macOS; from the next boot on the card starts
```

`/var/log/malum_intel.log` on macOS says how the card's start went. `harness/astra-intel remove` undoes it.
