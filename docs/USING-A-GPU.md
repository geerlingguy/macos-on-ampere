<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# Using a graphics card

How to run a card on the Astra once [setup, step 10](SETUP.md#10-a-gpu-optional) is done. Which cards work: [GPUS.md](GPUS.md).

## The desktop on the card, from boot

Run one of these with macOS up, then restart macOS:

```bash
harness/astra-polaris boot MALUM_GPU_SCANOUT=16                             # the card's monitor and the VGA
harness/astra-polaris boot MALUM_GPU_SCANOUT=16 MALUM_GPU_SCANOUT_ONLY=1    # the card's monitor only
harness/astra-polaris boot                                                  # the VGA only
harness/astra-polaris boot-off                                              # back to the CPU
```

The boot job `local.malum-polaris` starts the card, sets the monitor's mode and starts WindowServer's renderer on radeonsi, drawing straight into the card's display buffers (GPU direct). It falls back to llvmpipe if the card doesn't start, and `start` then does nothing. The job's log is `/var/log/malum_polaris.log`.

macOS offers the resolutions of the connected monitor. If a Polaris card drops off the bus under load, add `GFX_INIT_ARGS="--power-limit 110"`.

**Several monitors:** add `MONITOR=any` to get a desktop on each one. It works with two monitors on the Radeon Pro W5500 and the RX 9070 XT (`w5500-displays-6`, `rx9070-displays-2`); what is left is in [Windfall issue 355](https://github.com/geerlingguy/windfall/issues/355).

## Swapping cards

Under Linux, after the swap:

```bash
harness/astra-machine astra SERIAL USB GPU   # new IDs and BARs; compare the VRAM BAR with lspci -vv
harness/astra-polaris record                 # Polaris cards only: build/polaris/DEVICE-REV.rec
harness/astra-polaris build                  # firmware for both families
harness/astra-pack --macos --desktop
```

Then boot, `install` (which refuses if a Polaris card has no recording) and `start`. The Radeon Pro W5500, the RX 6700 XT, the PRO W7700 and the RX 9070 XT need no recording: skip `record` for them. An Nvidia card has [its own step](SETUP.md#an-nvidia-card).

Other Polaris 10 and 11 cards (RX 470/480/570/580/590, RX 460/560) should work the same way, but only the RX 460 and the RX 580 have run on the Astra so far; [GPUS.md](GPUS.md) lists them by PCI ID, with what is tested. Windfall picks the firmware, golden registers and shader-engine count from the PCI ID, and refuses other chips, Polaris 12 (RX 540/550) included.

## Video encoding and decoding

The PRO W7700 and the RX 9070 XT encode and decode H.264 and HEVC video, for programs that use macOS's VideoToolbox, such as ffmpeg, OBS and HandBrake. After `install`, run `harness/astra-polaris video` once; it needs the [Command Line Tools](#llamacpp) on macOS. From then on, `windfall video` starts a program that finds the card's encoder and decoder:

```bash
windfall video ffmpeg -hwaccel videotoolbox -i in.mp4 -c:v hevc_videotoolbox -b:v 8M -tag:v hvc1 out.mp4
windfall video /Applications/OBS.app/Contents/MacOS/OBS
```

[Windfall's guide](https://github.com/geerlingguy/windfall/blob/master/package/README.md) has the encoder names for OBS and HandBrake. Programs started any other way still encode on the CPU. `harness/astra-polaris video-off` removes it. The service's log is `/var/log/windfall_video.log`.

## Sound

Sound over the card's HDMI or DisplayPort works on the RTX PRO 6000, the RTX A2000 and the RTX A4000, heard on a DisplayPort monitor on 2026-12-29. Other cards are untested on the Altra. macOS gets a sound output while a monitor with speakers is connected. The kernel driver turns the card's HD Audio function on if the machine config has the card's DMA window; for a card that UEFI gives no addresses (the RTX PRO 6000 Blackwell), run `astra-machine` again first, which adds `GPU_SOUND_BARS`. Then run `harness/astra-polaris sound` with macOS up (it needs the Command Line Tools), and `astra-pack` and boot the new payload: macOS loads the plug-in only if the payload lists it. `harness/astra-polaris sound-off` removes it. The service's log is `/var/log/windfall_audio.log`.

## The icon in the menu bar

`harness/astra-polaris menu` puts [Windfall's icon](https://github.com/geerlingguy/windfall/blob/master/package/README.md#the-icon-in-the-menu-bar) in the menu bar, the same app as on a Raspberry Pi 5. It shows the card and whether it runs, and its load and temperature while the menu is open. Run it once after `install`, with macOS up; it needs the Command Line Tools. The icon then opens at every login. `harness/astra-polaris menu-off` removes it.

## llama.cpp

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

`GGML_METAL_SIMDGROUP_MM=1` turns on the matrix-matrix kernels, about 5× faster on prompts, and `GGML_METAL_MUL_MM_GCN=1` a faster multiply written for these cards. [docs/BENCHMARKS.md](BENCHMARKS.md#gpu-rx-580-against-rx-460) compares the RX 580 with the Altra's CPU.

## How it works

With a GPU in the machine config, macOS lists the card (System Information shows "AMD Radeon RX 460 Graphics" for the RX 460) and the kext publishes Windfall's `WindfallAccelerator` for it. The boot argument `altra_gpu=0` leaves the card alone. The Astra's UEFI doesn't post the Polaris cards, so they need Windfall's tools once per boot. `astra-polaris build` makes them on the Astra's Linux, and `install` and `start` put them on macOS and run them ([setup, step 10](SETUP.md#10-a-gpu-optional)).

`start` runs `windfall-amdgpu post` (the VBIOS's ASIC_Init) and `gfx-init` (firmware through the SMU, then the GFX ring for the kernel), leaving the memory clock to power management. For steady benchmark numbers, hold that clock at its top level until the next boot with `windfall-amdgpu clocks --mclk-level max`: short jobs otherwise finish before the clock rises.

Any user can then run Metal kernels compiled by `windfall-aco` on the card, for example `/usr/local/malum-gpu/polaris/windfall-amdgpu client-run fill.paco --check fill-buffer`. Metal apps reach the card through Windfall's `WindfallMetal.bundle`, a compute-only Metal device that `install` puts in `/Library/GPUBundles`: `MTLCopyAllDevices` lists it once `start` has run, as `cd /usr/local/malum-gpu/polaris && ./windfall-metal-test --system` shows (blits, then compute kernels compiled from Metal source by Apple's front end and `windfall-aco`'s compiler). It is headless and removable, so it is never the default device, and WindowServer gets none: WindowServer and the VGA output still use Malum's renderer. Apple's own programs load the bundle only from a payload packed after it was built, because `astra-pack` puts its CDHashes in the trust cache; rebuild the payload whenever you rebuild the bundle.

The GPU also reaches 768 MiB of host RAM below 4 GiB, since its addresses have 40 bits and macOS's RAM lies higher. `astra-machine` picks this window from Linux's memory map (`GPU_DMA_PA`), and the loader refuses to boot unless UEFI leaves it free. The kext turns bus mastering on only if the GPU's SMMU passes DMA through untranslated, and maps the window cached: the Altra's PCIe snoops the CPU's caches, once the kext clears the GPU's Enable No Snoop bit. `cd /usr/local/malum-gpu/polaris && ./host_dma.mac` checks it, with the desktop off the card.

### The desktop renderer

Mesa's radeonsi, the GL and Gallium driver Linux uses for AMD cards, also runs on macOS here: `ac_windfall_drm.c` gives it the kernel interface it expects, over the same accelerator. `build` makes `si_probe.mac`, which tests it, and `malum_gpud.macsi`, the desktop's renderer: Windfall's `renderer/`, on Mesa 26.3.3 without LLVM. radeonsi asks the kernel about the card at start, and macOS has no amdgpu to answer. For a Polaris card, `astra-polaris record` saves amdgpu's answers once while Linux runs, in `build/polaris/DEVICE-REV.rec` (for example `67ef-cf.rec`). For newer cards, `gfx-init` writes the description itself.

After `install` and `start`, `cd /usr/local/malum-gpu/polaris && ./si_probe.mac /dev/null` clears and copies buffers and textures on the card, checks them from the CPU, and times a GPU copy. It runs as root, because it sets the card's tiling tables as amdgpu does. DCC compression and 2D tiling are off for now, since both still go wrong here; `AC_WINDFALL_DCC=1` and `AC_WINDFALL_2D=1` turn them back on. radeonsi's GTT buffers live in the host window (128 MiB per process, `AC_WINDFALL_GTT_MB`), so reading the GPU's results back runs at about 10 GB/s, against 78 MB/s from VRAM.

### Switching and copying, for tests

`harness/astra-polaris desktop`, after `start`, switches the running renderer to radeonsi, and `desktop-off` switches it back to llvmpipe. Use these for tests only: after a switch, whatever the old renderer drew and WindowServer keeps (icons, glyphs, blurred backgrounds) comes up blank or garbled until it is drawn again. The boot job avoids this, because the card's renderer is the first one WindowServer meets.

The card's HDMI port can show the desktop too, a copy of the VGA picture. As root on macOS, in `/usr/local/malum-gpu/polaris`, run `./windfall-amdgpu modeset --hdmi` (the monitor's preferred mode from its EDID, and a test pattern), then `./windfall-amdgpu mirror`: the kernel then copies every change on the screen to the card as well as to the VGA. `./windfall-amdgpu mirror-off` stops it and `./windfall-amdgpu off` turns the output off. Both screens must have the same size for a full copy; the CPU moves every pixel.
