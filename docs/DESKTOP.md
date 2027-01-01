<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
# The desktop

How macOS draws the desktop and apps here, and what to run after a change. For graphics cards, see [USING-A-GPU.md](USING-A-GPU.md).

## After a change

Run `astra-desktop` again whenever the Metal plug-in or the renderer changes: macOS only loads the exact builds that `astra-pack --desktop` trusted, and the screen stays black with an older plug-in. When that plug-in can draw OpenGL windows, `astra-pack` also adds the boot argument `malum_opengl=1`, which puts OpenGL on the card; `--extra-args=malum_opengl=0` leaves OpenGL on the CPU. The renderer logs to `/var/log/malum_gpud.log`.

`astra-desktop` also turns off three of the user's agents that spin forever without an Apple Account here, about 6 CPUs between them: `imagent`, `axassetsd` and `intelligenceflowd`. To turn one back on, run `sudo launchctl enable user/501/com.apple.imagent` on macOS and log in again.

## About This Mac

About This Mac, System Settings and System Information show a picture of the Thelio Astra, which `astra-desktop` installs with `harness/astra-picture`. For another machine, put a square 1024-pixel PNG through `machines/make-icns.py` into `machines/NAME/picture.icns`, with a `LICENSE.md` beside it whose `> ` line becomes the bundle's copyright notice; without one, macOS keeps its generic picture. `harness/astra-picture remove` brings that back. The line with the cores and the clock comes from the payload, but the small About This Mac window reads a copy that `astra-desktop` saves for the user: run it again after changing `--cpus`, the language or the region.

## Safari and OpenGL

Safari runs JavaScript with JavaScriptCore's JIT: Malum's EL1 shim emulates the instructions it uses that the Neoverse N1 lacks. Older images had a `local.malum-nojit` login agent and a locked reopen list instead; `astra-desktop` removes both. Without `malum_opengl=1`, OpenGL uses Apple's software renderer, because Apple's OpenGL-on-Metal layer rejects our older Metal plug-ins.

The plug-in itself is in `/System/Library/CoreServices/CoreTypes.bundle/Contents/Library/org.malum.gpu`, on the writable Data volume, with a link in `/Library/GPUBundles` where Metal looks. WebKit's sandbox doesn't let Safari's GPU process load code from `/Library/GPUBundles`, so without this Safari draws pages on the CPU. Safari draws WebGL on the card too. A web page whose shader never ends can freeze the whole desktop, because nothing resets the card; to turn WebGL off, run `sudo touch /Library/GPUBundles/malum-no-webgl` and open Safari again.

## Apps' windows and icons

Apps get Metal too: `astra-desktop` also installs `local.malum-appgpud`, which starts one renderer per app, running as `nobody`, and logs to `/var/log/malum_appgpud.log`. Every app gets a Metal device unless `/Library/GPUBundles/malum-apps` exists; then only the programs named in it do, one name per line or separated by spaces (for example `iconservicesagent Finder Dock`). Apps left out draw nothing where CoreAnimation renders in their own process, such as Activity Monitor's process list, so use it only for debugging.

A new build of the desktop's renderer gets its shaders before it is installed: `astra-desktop` compiles those for every kind of draw seen on this Mac so far, about 20 s. An app's renderer compiles the shaders of new draws on eight helper threads before drawing, and keeps them in `/usr/local/malum-gpu/appcache`.

With that cache empty, many app icons take longer than RenderBox waits (5 s), and icon services keeps a grid placeholder for them. So `astra-desktop` also installs `local.malum-iconwarm`. Once per renderer build, after the login, it draws every app's icon until no new shaders appear (a few minutes), then draws each app's icon once more on its own (the Apps icon alone takes longer than 5 s among the others), clears the Dock's own icon cache, and has icon services and the Dock draw them again. It logs to `/var/log/malum_iconwarm.log`. To draw the icons again by hand, run this as root on macOS:

```bash
rm -rf "$(sudo -u astra getconf DARWIN_USER_CACHE_DIR)com.apple.iconservices" /Library/Caches/com.apple.iconservices.store
killall -9 iconservicesd; killall -9 iconservicesagent
```
