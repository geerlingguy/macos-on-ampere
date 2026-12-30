# How fast the desktop feels

Small programs that measure the same things on the Astra and on an unmodified Mac: how soon an app's window appears, how soon the screen answers an input, how smoothly it moves, and what starting a program or passing a message costs. None of them needs a change to macOS or our drivers.

## Run it on a Mac

1. Install the Command Line Tools (`xcode-select --install`) and copy this folder to the Mac.
2. Set the monitor to 60 Hz, better at 3840x2160 like the Astra's. A ProMotion display at 120 Hz shows up to twice the pictures.
3. In System Settings > Privacy & Security, allow Terminal under **Accessibility** (to move the mouse and type) and under **Screen & System Audio Recording** (to see when the picture changes). Quit Terminal and open it again.
4. Close all other apps, then run `./run.sh all` in Terminal and leave the mouse and keyboard alone for about 8 minutes. Results go to `results/DATE-TIME`.
5. Take both permissions away again.

`build`, `small` and `launch` need no permission. `input` and `pictures` check theirs first and stop with a message if it is missing; they never ask for it. Anything they are started from must have the permission: over SSH that is `sshd-keygen-wrapper`, and every later SSH session would have it too, so use Terminal.

| Part | What it measures | Permission |
|---|---|---|
| `run.sh small` ([small.c](small.c)) | Starting programs, opening files, a pipe and a Mach message there and back; medians | none |
| `run.sh launch` ([launch.m](launch.m)) | From the request to open an app to its first window, ten apps, twice each. Not until its contents are complete. Skips apps that already run, so Terminal is left out when it starts the test | none |
| `run.sh input steps\|keys\|menus BUNDLE_ID` | From one move of a held window, one key or one menu click to the next new picture | both |
| `run.sh input drag\|resize\|scroll BUNDLE_ID` | New pictures a second, and gaps, over 8 s of motion | both |

`keys` types into the app's front window, so give it an empty TextEdit document (`all` opens one). `menus` clicks at x = 130 in the menu bar, a menu of Finder; the last number changes that.

## What depends on our driver

The Astra's numbers for input and motion come from its own graphics driver: a trace of `windfall-nvidia` at the moment it gives the card a new picture. No Mac has that. [pictures.m](pictures.m) is the nearest thing that works without it: ScreenCaptureKit reports each changed picture and when the display shows it.

- The two aren't the same moment. The driver's time is before the monitor's refresh and `pictures.m`'s is at the refresh, so expect up to 17 ms more at 60 Hz from `pictures.m`.
- The driver can count two pictures in one refresh; ScreenCaptureKit can't show more than the display does.
- For a fair comparison, run `pictures.m` on both. **It hasn't run on the Astra yet**, nor has `input.m` in this form: both permissions are the owner's to give. They are built there, and `result.py` is checked with made-up times.

A driver's own trace still fits in: `PICTURES="COMMAND" ./run.sh input ...` uses any program that prints a time (nanoseconds since 1970) for each new picture.

## The Astra's results

Ampere Altra Max, 128 cores at 3.0 GHz, RTX A4000, macOS 27.2.1, 3840x2160 at 60 Hz over DisplayPort, payload 3bd1e8a7, 2026-12-30.

| `small`, median of two runs | Astra | Mac |
|---|---|---|
| `posix_spawn` of `/usr/bin/true` | 2.76, 2.72 ms | |
| `fork` and exit | 1.53, 1.49 ms | |
| Smallest Swift program | 3.23, 3.13 ms | |
| Smallest AppKit program | 90, 88 ms | |
| `stat` / `open` and `close` | 8.2 / 16.0 us | |
| Pipe there and back, two processes | 9.7, 9.7 us | |
| Mach message there and back, two threads | 11.4, 11.6 us | |
| Page fault, 16 KiB | 1.7, 1.6 us | |
| `usleep(1000)` | 1.26, 1.26 ms | |

| `launch`, first / second start | Astra | Mac |
|---|---|---|
| System Settings | 1.98 / 1.80 s | |
| Safari | 1.77 / 1.52 s | |
| TextEdit | 0.97 / 0.82 s | |
| Calculator | 1.11 / 1.16 s | |
| Terminal | 0.80 / 0.79 s | |
| Activity Monitor | 1.70 / 1.78 s | |
| Maps | 1.52 / 1.18 s | |
| Chess | 2.15 / 1.74 s | |
| Photos | 0.70 / 0.75 s | |
| App Store | 0.97 / 0.59 s | |

| `input`, by the driver's trace, two runs | Astra | Mac (`pictures.m`) |
|---|---|---|
| One move of a held window, median (worst) | 31, 31 ms (73) | |
| Key in TextEdit | 22, 22 ms (94) | |
| Finder menu | 175, 170 ms (268) | |
| Dragging TextEdit | 95, 99 pictures/s, 89–93% of refreshes with a new one | |
| Resizing TextEdit / Safari, one run | 53 / 55 pictures/s | |
| Scrolling Safari | 77, 62 pictures/s, 79–95% of refreshes | |
| Scrolling a Finder list | 46, 47 pictures/s, 65–78% of refreshes; 46 to 75 in 22 more runs | |

The input and motion rows are from runs `quiet1` and `quiet3`, `small` and `launch` from `desk-1` ([bring-up log](../../docs/BRINGUP-LOG.md)).
