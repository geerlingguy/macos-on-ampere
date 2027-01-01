# The Astra's two SFP28 ports

The board has a Broadcom BCM57414 (`14e4:16d7`) with two 25 Gb/s SFP28 ports. macOS 27.2.1 has no driver for it, so the kext has one: `malum-kext/eth_bnxt_altra.cpp`, `malum-kext/bnxt.hpp` and `malum-kext/eth_list_altra.cpp`. It gives macOS the interfaces `bnxt0` and `bnxt1`.

**State: it works (`sfp28-9`, 2026-12-26).** 9.4 Gb/s each way, one at a time, to another machine over a 10 Gb/s switch, and up to 17.9 Gb/s between the two ports with 25 Gb/s links. Both ways at once it sends 9.1 and receives 9.2 Gb/s over the switch, as Linux does. [Results](#results).

## Turn it on

The driver is off until the machine config names the ports; `machines/astra.conf` in this repo does.

1. In the Astra's Linux, find the ports. Ours are `0002:03:00.0` and `0002:03:00.1`:

   ```bash
   lspci -Dnn | grep 14e4:16d7
   ```
2. On your computer, add both to [step 3](SETUP.md#3-describe-the-machine)'s command, after the I210 (`''` without one), then build and boot the payload as before:

   ```bash
   harness/astra-machine astra 51IF300SFQH1 0003:04:00.0 0004:03:00.0 0003:05:00.0 0002:03:00.0,0002:03:00.1
   ```
3. Plug in a cable. macOS lists the ports in System Settings > Network and asks for their addresses; in the first boot, only once a user had logged in. If they aren't there, have it look for new ports:

   ```bash
   ssh root@astra-macos networksetup -detectnewhardware
   ```

**It worked if** System Settings > Network lists "Ethernet SFP28 1" with an address, or `ssh root@astra-macos ipconfig getifaddr bnxt0` prints one. The boot argument `altra_sfp=0` turns the driver off.

## Why our own driver

- **Apple has none.** The chip's ID is in none of the 868 property lists of 26B131's system volume, nor in the kernelcache. Apple's drivers for PCI network cards name chips from Intel (`AppleEthernetE1000`, `IXGBE`, `IXL`), Mellanox (`MLX5`), Realtek and Aquantia, and older 1 Gb/s Broadcom ones.
- **A card would avoid it.** `AppleEthernetIXL` names Intel's XXV710, a 25 Gb/s SFP28 chip, and `MLX5` Mellanox cards. Neither has been tried here.

## Limits

- **The PCIe link can get stuck at 5 GT/s x4,** 16 Gb/s before overhead, too slow for even one port. It did from 17:35 UTC on 2026-12-24, the first boot with the RX 9070 XT; the chip itself offered no more (`LnkCap` 5GT/s). Cutting the wall power for 2 minutes brought back 8 GT/s x4 (2026-12-26, log `sfp28-smartplug-2-20261226-115033`), with the card still in. Starts through the BMC, which leave standby power on, didn't help. The cut also wiped the BMC's accounts. Cause unknown. **Don't reset the bus** (`reset_subordinate` on `0002:00:03.0`): the chip was gone until a power cycle. Check the speed before a test, in Linux: `sudo lspci -vvs 0002:03:00.0 | grep LnkSta:`.
- **Both ports together: about 31.5 Gb/s at best,** with the link at 8 GT/s x4. The chip could do x8. That is enough for one port at full speed, not for both at once.
- One receive queue per port, handled by one CPU, which copies every frame. It hasn't filled a 25 Gb/s link yet. Several streams in both directions at once don't reach Linux's speed ([below](#both-directions-at-once)).
- The driver doesn't change link settings. The firmware brings the link up by what the card's flash says, so a cable or module it doesn't like stays down, and the log shows `module status`.
- If the firmware stops answering, the port stays off until the next boot.

## How it works

- **Polled.** No PCIe interrupt reaches XNU here ([HARDWARE.md](HARDWARE.md#open-questions), question 8). One thread per port looks for frames: all the time for 1 ms after the last one, then every 1 ms, or every 20 ms without a link. A second one asks the firmware for the link once a second.
- **Setup is by commands to the card's firmware:** reset, rings, address filter. Requests go to BAR 0, answers come by DMA; doorbells are in BAR 2.
- **Fixed buffers.** 2048 receive buffers of 10 KB and 4 MB for sending, per port. Frames are copied, so no mbuf waits for the card.
- **The card does checksums** and cuts large TCP sends (up to 64 KB) into frames. MTU up to 9000.
- **A large send of one segment goes out as an ordinary frame.** XNU sometimes asks for a large send for data that fits in one segment. The card sends such a frame with an IP checksum of 0 and only the start of TCP's, so the receiver drops it (`sfp28-8`, seen in a recording on the other machine).
- **Joined TCP frames.** Frames of a connection that follow each other reach XNU as one packet of up to 16 KB, 11 full ones at MTU 1500 (`malum-kext/tcp_join.hpp`), because XNU's one input thread per port was the limit. While frames come in numbers, the polling thread waits 12 µs between looks, so there is something to join. It works (`sfp28-4`). `altra_sfp_join=0` in the boot arguments turns it off.
  - Only plain data frames are joined: checksums found right, nothing set but ACK and PSH, and the same acknowledgment, window and options.
  - Not at MTU 9000, where two frames don't fit in 16 KB, and not while a bridge or `tcpdump` listens to everything.
  - `netstat -I bnxt0` counts a joined packet as one.
  - If macOS forwards packets (Internet Sharing from `bnxt0`), joined ones are probably too large for the other side. Not tested; turn joining off for that.
- **A send thread per port.** XNU's one input thread per interface also sends, and with several streams both ways it is full. When 16 or more packets are sent in about 1 ms, a thread of the driver's takes over copying them for the card, from a queue of up to 1024 packets or 4 MB. It keeps one more core busy until nothing has been sent for 1 ms; then it sleeps, and the stack's threads send again. When the queue stays full for 1.5 ms, the stack is told so and the frame is dropped (`transmit ring full`). `altra_sfp_send=0` in the boot arguments turns it off.
- **Listed for macOS.** configd makes a network service from an `IONetworkInterface` object only, so `eth_list_altra.cpp` publishes one per port, below an object for the controller with its MAC address and link. They only describe the port. The method is Malum's for the Pi's port (`eth_registry.cpp`). The names, "Ethernet SFP28 1" and "Ethernet SFP28 2", come from `IOLocation`. It works (`sfp28-3`). In that first boot the services appeared, and `bnxt0` got its address, only once a user had logged in; macOS has saved them since, and whether a later boot has them before login isn't tested. macOS puts the new ports first in its service order, so the default route goes over `bnxt0` when it's connected. If listing fails, the ports still work, and the log says `not listed as a network port`.
- **DMA** goes past the SMMU, which must be off or in bypass; if it isn't, the driver says so and leaves the card alone. It turns No Snoop and relaxed ordering off, as for the NVMe drive and the GPU.

Offsets, values and the order of commands are facts from FreeBSD's `sys/dev/bnxt/bnxt_en` (Broadcom's own driver, BSD-2-Clause) at `5ef002b0a2e9`; the code is new.

## Results

`sfp28-2`, 2026-12-26, `iperf3` 3.22.2, 10 s per run. The cable is a 5 m passive copper one (`SFP-H25G-CU5M`).

`bnxt0` to another machine through a switch, link at 10 Gb/s, MTU 1500, 1 stream. The address came by DHCP; 300 of 300 pings.

| Test | Astra sends | Astra receives | Retransmits (Astra / other machine) |
|---|---|---|---|
| plain | 9.15 Gb/s | | 33 / |
| `--reverse` | | 9.19 Gb/s | / 527 |
| `--bidir` | 1.64 Gb/s | 7.08 Gb/s | 7 / 528 |
| `--bidir`, again | 3.19 Gb/s | 5.79 Gb/s | 2 / 2,309 |
| `--bidir -P 4` | 2.92 Gb/s | 3.04 Gb/s | 4 / 7,122 |

Cable from one port to the other, both links at 25 Gb/s (`bnxt-loop.sh`). The Astra does the work of both ends, and pf rewrites every packet's address.

| Test | `bnxt0` to `bnxt1` | `bnxt1` to `bnxt0` | Both at once |
|---|---|---|---|
| MTU 9000, 1 stream | 14.0 Gb/s | 16.4 Gb/s | 8.60 + 7.37 |
| MTU 9000, 4 streams | 17.9 Gb/s | 17.3 Gb/s | 7.49 + 7.24 |
| MTU 1500, 1 stream | 5.66 Gb/s | 5.41 Gb/s | 1.33 + 2.02 |
| MTU 1500, 4 streams | 4.32 Gb/s | 4.73 Gb/s | 2.42 + 1.23 |

- The interfaces counted no errors or drops, macOS found no bad TCP checksums, and the driver logged no missed frames or full transmit ring. In the 17.9 Gb/s run, 2,501,431 packets left `bnxt0` and 2,501,433 arrived on `bnxt1`, so the 1,003 retransmits there weren't frames lost on the way.
- `kernel_task` used about 2 CPUs to the switch, and 2 to 4 between the ports.
- The link came back by itself each time the cable was moved.
- **Not finished:** the SHA-256 comparison. The copies between the ports were too slow for the test's time limit; of one, 2.04 of 2.15 GB arrived, all of it right.

### Both directions at once

`iperf3 --bidir` for 10 s to the same machine, MTU 1500, 1 stream, all on 2026-12-26:

| System | Astra sends | Astra receives | Retransmits (Astra / other machine) |
|---|---|---|---|
| Linux | 8.83 Gb/s | 9.16 Gb/s | 4 / 543 |
| Linux, again | 8.80 Gb/s | 9.15 Gb/s | 7 / 544 |
| Linux, one channel, no GRO | 9.26 Gb/s | 5.32 Gb/s | 42 / 4,916 |
| macOS (`sfp28-3`) | 2.12 Gb/s | 5.26 Gb/s | 1 / 478 |
| macOS, `rcvq_burst_limit` 32768 | 2.14 Gb/s | 4.02 Gb/s | 1 / 61 |
| macOS with joined frames (`sfp28-4`) | 6.25 Gb/s | 9.27 Gb/s | 4 / 499 |
| macOS with joined frames, again | 6.61 Gb/s | 9.37 Gb/s | 5 / 75 |
| macOS, one-segment sends fixed (`sfp28-9`), average of 5 | 9.11 Gb/s | 9.20 Gb/s | 11 to 24 / 52 to 2,683 |

Before joining (`sfp28-3`):

- XNU has one input thread per interface. `dlil_input_bnxt0` used 2.99 s of CPU in a sample of about 3 s, so it was full. TCP's sending code ran on it in about 41 of 301 samples, our `output()` included.
- The polling thread wasn't full: it was waiting or looking for frames in 182 of 301 samples.
- XNU dropped nothing: `ifi_iqdrops` stayed 0, and there was no `burst limit` message. A longer queue (`net.link.generic.system.rcvq_burst_limit`) didn't help.

With joined frames (`sfp28-4`):

- `dlil_input_bnxt0` used 64% of a core. Received packets averaged about 11 KB, or 7.5 frames; 14 KB with `--reverse`.
- One way: 9.40 Gb/s out and 9.38 in. 300 of 300 pings, 0.98 ms on average.
- 11.8 GB received at 9.40 Gb/s had no wrong byte. The sender repeats one 128 KiB block, so this wouldn't show a whole block lost or repeated.
- `--bidir -P 4` got only 6.04 Gb/s out and 5.86 in, with 3,508 retransmits by the other machine (2.92 and 3.04 before joining, Linux 9.18 and 9.33).
- The driver missed 22 frames (`polled too late`), once, while `spindump` ran.

Why sending stopped at about 6.4 Gb/s (`sfp28-5` to `sfp28-8`):

- In nearly every connection, one or two frames of exactly one full segment were lost in the first 50 ms: 14 of 47 in ten captures. TCP took that for congestion, left slow start at a window of about 0.6 MB, and needed 3 to 4 s to grow it.
- A recording on the other machine had all 14, with an IP checksum of 0 and TCP's unfinished. They were large sends of one segment.
- Not the cause: the route's remembered values, socket buffers, RACK, tail loss probes, NewReno, IP IDs, and LRO on the other machine.
- With the fix (`sfp28-9`), ten captures of 1 s lost 1 of 521 such frames in the first 50 ms, in a burst of 475 lost segments. Three of the ten had a later loss with 4 MB in flight and were slower in that second (3.0, 3.0 and 6.8 Gb/s, else 8.8 to 9.2). Where those are lost isn't known.
- Four streams each way, with the send thread and without, in Gb/s sent + received, 10 s each. Runs of one line are from one boot. LRO is a setting of the other machine's card.

  | Run | Without | With |
  |---|---|---|
  | `sfp28-7`, LRO on (3 runs each) | 3.80 + 4.30 | 5.23 + 6.04 |
  | `sfp28-8`, LRO on (3 runs each) | 5.75 + 5.82 | 7.08 + 7.08 |
  | `sfp28-8`, LRO off (2 and 3 runs) | 6.61 + 6.31 | 8.29 + 8.26 |
  | `sfp28-9`, LRO on, one-segment sends fixed (5 runs) | | 7.43 + 7.21 |

  The input thread is full in both cases. Linux gets 9.18 + 9.33.
- IPv6, one run each: 9.25 Gb/s out, and 6.38 out with 9.02 in at once.

## Tested without the Astra

`cd malum && python3 -m unittest tests.test_bnxt tests.test_tcp_join tests.test_pack_altra`

`test_tcp_join` runs anywhere with a C++ compiler: random interleaved connections with lost, odd and damaged frames, every byte and header compared. The rest needs an arm64 Linux host, or `aarch64-linux-gnu-g++` and `qemu-aarch64`. The whole driver runs against `tests/bnxt_model.cpp`, which plays the card, the cable and macOS's network stack:

- Both ports at once, thousands of frames each up to MTU 9000, TCP and UDP over IPv4 and IPv6, large sends; every TCP byte and checksum compared.
- Bad frames, no mbufs, both rings full, the cable pulled and put back.
- Each setup command refused, one not answered, the firmware dying, an SMMU that is on.

The model comes from the same FreeBSD source as the driver, so it can't show a misreading of it, and it says nothing about speed.

## To check on the Astra

Steps 1 to 4 and 7 passed in `sfp28-1` and `sfp28-2`, and step 8 in `sfp28-3`, except for the `listed` lines, which the CPUs' start messages overwrote, and an address after a cable pull. Step 9 passed in `sfp28-4`, except for a SHA-256 copy. The speeds of step 5 are [above](#results), except for a second 25 Gb/s machine and 30 GB copies. Record each boot in [BRINGUP-LOG.md](BRINGUP-LOG.md).

1. In Linux, describe the machine again with the ports, as [above](#turn-it-on), and look at `git diff machines/astra.conf`. Expected, from `m0-run1`: `SFP_REGS_PA` `0x200000210000,0x200000200000` and `SFP_BELLS_PA` `0x200000100000,0x200000000000`.
2. **Without a cable:** boot as usual and look for these lines. They show that the firmware answers, and takes the rings:

   ```
   [ALTRA-SFP] id 0x16d714e4 command ... BAR0 0x200000210000 BAR2 0x200000100000
   [ALTRA-SFP] bnxt0 xx:xx:xx:xx:xx:xx          the MAC address Linux shows for enP2s3f0np0
   [ALTRA-SFP] bnxt0: chip ..., firmware ..., rings reserved: ...
   ```

   A failure names its step: `bnxt0: receive ring failed (command 0x50: error 0x2)`. Error `0xfffe` means no answer. No link line is expected, since the link starts down.
3. `ifconfig bnxt0` shows the MAC address. The USB adapter, I210, NVMe and GPU still work.
4. **With a cable** to another 25 Gb/s machine: `link up 25000 Mbit/s`, then an address, and 300 pings without a loss.
5. Copy 30 GB each way and compare SHA-256, at MTU 1500 and 9000. Measure with `iperf3`, 1 and 4 streams, each port alone and both together, and the same from Linux on the Astra. Look for `frames missed` and `transmit ring full` in the log.
6. Pull the cable for 30 s and put it back.
7. Without a second 25 Gb/s machine: an SFP28 cable from one port to the other, and `altra-setup/bnxt-loop.sh`, which makes macOS send its own traffic over the cable. Both ends then share the Astra's CPUs.
8. The log has `bnxt0: listed` and `bnxt1: listed`. `networksetup -listallhardwareports` shows both ports with their MAC addresses, and System Settings > Network shows them. With a cable, `bnxt0` gets its address without a command, also after a restart and after pulling the cable. `ioreg -l` and `system_profiler SPNetworkDataType` finish. The I210 is still `en1`.
9. Joined frames: `iperf3` plain, `--reverse` and `--bidir` at MTU 1500, against the [numbers above](#both-directions-at-once), with `dlil_input_bnxt0`'s CPU time; 300 pings; a large copy each way with SHA-256; and the same `--bidir` with `altra_sfp_join=0` if the numbers leave doubt.

## Next, if needed

- Packets larger than 16 KB, from several mbufs, which would also join frames at MTU 9000. More receive queues wouldn't take work off XNU's input thread.
