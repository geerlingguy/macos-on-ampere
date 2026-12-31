#!/bin/bash
# SPDX-License-Identifier: MIT
# Build malum_gpud, the software GPU daemon, for macOS. Runs on arm64 Linux, without Apple's SDK.
# usage: build.sh WORKDIR [si]
#   si: instead, si_probe.linux, which tests an AMD GPU under Linux's amdgpu and records its replies (astra-polaris record)
# The desktop's radeonsi renderer is Windfall's (windfall/renderer/build.sh).
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
wf="$(cd "$here/../windfall" && pwd)" # radeonsi winsys, patches and tests, air_stitch and IOKit.tbd
metal=$wf/renderer/metal # the daemon's source, shared with the Pi 5
mkdir -p "$1"
W=$(cd "$1" && pwd)
mode=${2:-macos}

mesa_commit=a2ca0acb9f3a830e9fb5d7063d753c3e8b71a8d1
air_commit=14c2b4894156ecd74c9a6cb4854db53e2a293688
llvm=21.1.8
llvm_sha=4633a23617fa31a3ea51242586ea7fb1da7140e426bd62fc164261fe036aa142
libdrm_tag="libdrm-2.4.133"
libdrm_commit=cb4669afe87470752643f46c81bddb45b0db48e4
zig=ziglang-0.17.1-py3-none-manylinux_2_17_aarch64.manylinux2014_aarch64.musllinux_1_1_aarch64.whl
zig_sha=b7c5f02fccd40f89b999ee16a1f5ddced56e6182370f8affe494bcf8a28cf07e

libs="src/compiler/air/libair.a src/gallium/drivers/llvmpipe/libllvmpipe.a src/gallium/drivers/softpipe/libsoftpipe.a
src/gallium/auxiliary/libgallium.a src/gallium/winsys/sw/null/libws_null.a src/compiler/nir/libnir.a
src/compiler/libcompiler.a src/util/libmesa_util.a src/util/libmesa_util_simd.a src/util/blake3/libblake3.a
src/c11/impl/libmesa_util_c11.a src/util/libxmlconfig.a"
options="-Dbuildtype=release -Dgallium-drivers=llvmpipe,softpipe -Dvulkan-drivers= -Dplatforms= -Dglx=disabled
-Degl=disabled -Dgbm=disabled -Dopengl=false -Dgles1=disabled -Dgles2=disabled -Dllvm=enabled -Ddraw-use-llvm=true
-Dvideo-codecs= -Dzstd=disabled -Dzlib=enabled -Dshader-cache=enabled -Dvalgrind=disabled -Dlibunwind=disabled"

cd "$W"
# Each patched tree keeps a sum of what it was made from, written last: without it, the tree isn't done
# Windfall's patches for the AIR front end, in the order and choice of its renderer/test/test_app_copies.sh (llvmpipe too)
air_patches=("$wf"/radeonsi/{air,air-textures,air-index,air-linked-args,air-compare,air-levels,air-depth,air-swizzle,air-copies,air-results,air-aspects,air-provoking,air-clip,air-functions,air-constants,air-raster-order,air-bicubic,air-texture-buffers,air-tiles,air-thread-order,air-tensors,air-streams,air-rays,air-reflection,air-features,air-antialiasing,air-imageblocks,air-tessellation,air-commands,air-mesh,air-layers,air-handles,air-numbers,air-tables,air-corners,air-slots,air-games,air-grids,air-conformance,air-apps,air-set-arrays,air-matrices,air-srgb,air-extent,air-getbytes,air-exact,air-indexes,air-local-buffers,air-edges}.patch)
air_sum() { { echo "$air_commit"; cat "${air_patches[@]}"; } | sha256sum; }
mesa_sum() { { echo "$mesa_commit loop-entries-1"; cat "$wf/radeonsi/mesa.patch"; } | sha256sum; }
# patch_mesa DIR: Mesa's own files as at mesa_commit, with mesa.patch applied. Rewrites only the files that change,
# so ninja rebuilds only those
patch_mesa() {
  rm -f "$1/.mesa.patch.sha"
  git -C "$1" checkout -q -f "$mesa_commit"
  git -C "$1" clean -fdq -e /src/compiler/air # files that the old patch added
  git -C "$1" apply "$wf/radeonsi/mesa.patch"
  # A loop with several entries needs its path variable, as in Windfall's radeonsi/build.sh
  perl -0pi -e 's/bool need_var = !\(is_domminated/bool need_var = level->irreducible || !(is_domminated/ or die "nir_lower_goto_ifs.c: need_var not found\n"' "$1/src/compiler/nir/nir_lower_goto_ifs.c"
  mesa_sum > "$1/.mesa.patch.sha"
}
# fetch_air DIR: DarwinTV's AIR front end into DIR, with air_patches applied
fetch_air() {
  mkdir -p "$1"
  for f in air2nir.c air_bitcode.c air_bitcode.h air_intrinsics.c air_layout.c air_metal.c air_metal.h air_metallib.c \
           air_module.c air_module.h air_print.c air_private.h air_to_nir.c meson.build nir_air.h; do
    curl -fsS -o "$1/$f" "https://raw.githubusercontent.com/elkir0/darwintv/$air_commit/tools/gpu/air/$f"
  done
  for p in "${air_patches[@]}"; do patch -s -d "$1" -p1 < "$p"; done
  air_sum > "$1/.air.patch.sha"
}
if [ ! -d mesa ]; then
  rm -rf mesa.new # from a run that was interrupted
  git clone -q --filter=blob:none --no-checkout https://gitlab.freedesktop.org/mesa/mesa.git mesa.new
  patch_mesa mesa.new
  fetch_air mesa.new/src/compiler/air
  mv mesa.new mesa
fi
# A patch or commit changed, a run was interrupted, or the tree predates the check: from the pristine files again
if ! mesa_sum | cmp -s - mesa/.mesa.patch.sha; then
  git -C mesa diff --quiet HEAD || git -C mesa diff HEAD > mesa.before.diff # in case it was edited by hand
  patch_mesa mesa
fi
if ! air_sum | cmp -s - mesa/src/compiler/air/.air.patch.sha; then
  rm -rf mesa/src/compiler/air.new && fetch_air mesa/src/compiler/air.new
  rm -rf mesa/src/compiler/air && mv mesa/src/compiler/air.new mesa/src/compiler/air
fi

# As in Windfall's renderer/test/test_app_copies.sh: a hint from air-draws.patch, which this front end leaves alone
grep -q fragment_same mesa/src/compiler/air/air_metal.h ||
  perl -0pi -e 's/^\tunsigned primitive;/\tint fragment_same;\n$&/m or die "air_metal.h: no primitive\n"' mesa/src/compiler/air/air_metal.h

includes="-I$metal/rwa -I$metal -I$wf/compiler -Imesa/src/compiler/air"
for d in include src src/gallium/include src/gallium/auxiliary src/gallium/winsys/sw src/gallium/winsys \
         src/gallium/drivers src/compiler src/compiler/nir; do includes+=" -Imesa/$d"; done

# compile BUILD CC OUT SOURCE...: the daemon's own files, with the defines Mesa was built with
compile() {
  local b=$1 cc=$2 out=$3 defs f; shift 3
  defs=$(ninja -C "$b" -t commands src/gallium/drivers/llvmpipe/libllvmpipe.a | awk '/lp_screen.c.o/ && !n++' |
         grep -oE "'-D[^']*'|-D[^ ']+" | grep -v PACKAGE_VERSION | sort -u | tr '\n' ' ')
  for f in "$@"; do
    eval "$cc $defs -DTARGET_ALTRA=1 '-Drwa_dispatch_from(kernel, buffer, at)=0' '-Drwa_same_pass(device)=(void)0' '-Drwa_targets_done(device)=(void)0' '-Drwa_threaded(on)=(void)0' '-Drwa_clock_mark(device, i)=(void)0' '-Drwa_clock_read(device, i)=(uint64_t)0' '-Drwa_sent_bytes()=(uint64_t)0' -Drwa_buffer_in_changed=rwa_buffer_in_part '-Drwa_draw_from(render, buffer, at)=0' '-Drwa_compute_reaches(kernel)=1' '-Drwa_render_reaches(render, fragment)=1' '-Drwa_compute_copies_bytes(kernel)=0' '-Drwa_picture_create(device)=NULL' '-Drwa_picture_begin(picture, texture)=-1' '-Drwa_picture_wait(picture, bytes, stride, why, size)=-1' '-Drwa_picture_end(picture)=(void)0' -DGALLIUM_LLVMPIPE -DGALLIUM_SOFTPIPE $includes -I$b/src -I$b/src/util \
      -I$b/src/compiler -I$b/src/compiler/nir -I$b/src/gallium/auxiliary -O2 -g -std=gnu11 -w -fno-math-errno \
      -fno-trapping-math -fno-sanitize=all $llvm_headers -c '$f' -o '$out/$(basename "$f" .c).o'"
  done
}

si_libs=" src/gallium/drivers/radeonsi/libradeonsi.a src/gallium/winsys/amdgpu/drm/libamdgpuwinsys.a
src/gallium/winsys/radeon/drm/libradeonwinsys.a src/amd/compiler/libaco.a src/amd/common/libamd_common.a
src/amd/addrlib/libaddrlib.a src/gallium/auxiliary/libgalliumvl.a src/amd/vpelib/liblibvpe.a.a src/amd/gmlib/liblibgm.a.a
src/amd/lanczoslib/libliblanczos.a.a src/util/libparson.a"
for g in 6 7 8 9 10 103 11 115 117 12 13; do si_libs+=" src/gallium/drivers/radeonsi/libradeonsi_gfx$g.a"; done
if [ "$mode" = si ]; then
  # Mesa needs a newer libdrm than Ubuntu's; built here, linked by rpath
  if [ ! -f drm/lib/libdrm_amdgpu.so ]; then
    rm -rf libdrm; git clone -q --depth 1 -b "$libdrm_tag" https://gitlab.freedesktop.org/mesa/libdrm.git
    [ "$(git -C libdrm rev-parse HEAD)" = $libdrm_commit ]
    meson setup libdrm/b libdrm -Dprefix="$W/drm" -Dlibdir=lib -Damdgpu=enabled -Dradeon=disabled -Dintel=disabled \
      -Dnouveau=disabled -Dvmwgfx=disabled -Dfreedreno=disabled -Dvc4=disabled -Detnaviv=disabled -Dexynos=disabled \
      -Domap=disabled -Dtegra=disabled -Dcairo-tests=disabled -Dman-pages=disabled -Dvalgrind=disabled -Dtests=false \
      > drm-setup.log
    ninja -C libdrm/b install > drm-build.log
  fi
  b=hostsi
  options=${options/-Dgallium-drivers=llvmpipe,softpipe/-Dgallium-drivers=llvmpipe,softpipe,radeonsi -Damd-options=}
  libs+=$si_libs
  link="-L$W/drm/lib -Wl,-rpath,$W/drm/lib -ldrm_amdgpu -ldrm -lelf"
  # shellcheck disable=SC2086
  [ -f $b/build.ninja ] || PKG_CONFIG_PATH=$W/drm/lib/pkgconfig meson setup $b mesa $options > $b-setup.log
  # shellcheck disable=SC2086
  ninja -C $b $libs > $b-build.log || { grep -m20 -E "error|FAILED" $b-build.log; exit 1; }
  mkdir -p ${b}obj
  # si_probe.linux: tests radeonsi, and with AC_DRM_RECORD=FILE records amdgpu's replies for ac_windfall_drm.c
  si_defs=$(ninja -C $b -t commands src/gallium/drivers/radeonsi/libradeonsi.a | awk '/si_pipe.c.o/ && !n++' |
            grep -oE "'-D[^']*'|-D[^ ']+" | grep -v PACKAGE_VERSION | sort -u | tr '\n' ' ')
  eval "clang $si_defs -DSI_RECORD -Imesa/include -Imesa/src -Imesa/src/gallium/include -Imesa/src/gallium/auxiliary \
    -Imesa/src/gallium/drivers -Imesa/src/compiler -Imesa/src/compiler/nir -Imesa/src/amd/common -Imesa/src/amd -Imesa/src/util -Imesa/include/drm-uapi -I$b/src \
    -I$b/src/util -I$b/src/compiler -I$b/src/compiler/nir -I$b/src/amd/common -I$b/src/gallium/drivers/radeonsi -I$W/drm/include -I$W/drm/include/libdrm \
    -O1 -g -std=gnu11 -w -c '$wf/radeonsi/test/si_probe.c' -o ${b}obj/si_probe.o"
  wraps="-Wl,--wrap=ac_query_gpu_info"
  for f in query_info read_mm_registers query_hw_ip_count query_hw_ip_info query_firmware_version query_uq_fw_area_info \
    query_gpu_info query_heap_info query_sensor_info query_video_caps_info get_marketing_name query_sw_info \
    query_pci_bus_info query_has_vm_always_valid; do wraps+=" -Wl,--wrap=ac_drm_$f"; done
  # shellcheck disable=SC2046,SC2086
  clang++ ${b}obj/si_probe.o $wraps -Wl,--start-group $(printf "$b/%s " $libs) -Wl,--end-group \
    $(llvm-config-21 --libs) $link -lz -lexpat -ldl -lm -lpthread -o si_probe.linux
  ls -l si_probe.linux
  exit
fi

if [ ! -x zig/ziglang/zig ]; then
  curl -fL -sS -O "https://files.pythonhosted.org/packages/py3/z/ziglang/$zig"
  echo "$zig_sha  $zig" | sha256sum -c --quiet
  python3 -m zipfile -e "$zig" zig
  chmod +x zig/ziglang/zig
fi
mkdir -p bin pc zlib
# Zig's default for macOS has instructions that the Altra's cores lack
for t in cc c++; do printf '#!/bin/sh\nexec %s/zig/ziglang/zig %s -target aarch64-macos.15.0 -mcpu=apple_m1-rcpc_immo-sha3 "$@"\n' "$W" $t > bin/mac-$t; done
for t in ar ranlib; do printf '#!/bin/sh\nexec %s/zig/ziglang/zig %s "$@"\n' "$W" $t > bin/mac-$t; done
# Mesa's shader cache needs zlib: macOS's own, with the host's headers
cp "$wf/radeonsi/libz.tbd" /usr/include/{zlib,zconf}.h zlib/
printf 'Name: zlib\nDescription: zlib\nVersion: 1.2.12\nCflags: -I%s/zlib\nLibs: -L%s/zlib -lz\n' "$W" "$W" > pc/zlib.pc
# stands in for the cross-built llvm-config, which can't run here
cat > bin/mac-llvm-config <<L
#!/bin/bash
for a in "\$@"; do case "\$a" in
  --version) echo $llvm;;
  --includedir) echo $W/llvm-project-$llvm.src/llvm/include;;
  --cppflags|--cflags|--cxxflags) echo "-I$W/llvm-project-$llvm.src/llvm/include -I$W/llvm/include -D__STDC_CONSTANT_MACROS -D__STDC_FORMAT_MACROS -D__STDC_LIMIT_MACROS";;
  --libdir) echo $W/llvm/lib;;
  --bindir) echo $W/bin;;
  --ldflags) echo "-L$W/llvm/lib";;
  --libs|--libnames|--libfiles) llvm-config-21 --link-static --libs aarch64 bitwriter bitreader engine mcjit mcdisassembler core executionengine scalaropts transformutils instcombine native passes asmparser ipo orcjit coroutines | tr '\n' ' ';;
  --system-libs) echo "-lm";;
  --has-rtti) echo YES;;
  --shared-mode) echo static;;
  --components) llvm-config-21 --components;;
  --targets-built) echo AArch64;;
  --build-mode) echo Release;;
  --assertion-mode) echo OFF;;
esac; done
L
chmod +x bin/*

if [ ! -f llvm/lib/libLLVMCore.a ]; then
  curl -fL -sS -o llvm.tar.xz "https://github.com/llvm/llvm-project/releases/download/llvmorg-$llvm/llvm-project-$llvm.src.tar.xz"
  echo "$llvm_sha  llvm.tar.xz" | sha256sum -c --quiet
  tar xf llvm.tar.xz "llvm-project-$llvm.src"/{llvm,cmake,third-party}
  cmake -G Ninja -S "llvm-project-$llvm.src/llvm" -B llvm -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=Darwin \
    -DCMAKE_SYSTEM_PROCESSOR=arm64 -DCMAKE_C_COMPILER="$W/bin/mac-cc" -DCMAKE_CXX_COMPILER="$W/bin/mac-c++" \
    -DCMAKE_ASM_COMPILER="$W/bin/mac-cc" -DCMAKE_AR="$W/bin/mac-ar" -DCMAKE_RANLIB="$W/bin/mac-ranlib" \
    -DCMAKE_OSX_SYSROOT= -DCMAKE_OSX_ARCHITECTURES= -DLLVM_TARGETS_TO_BUILD=AArch64 -DLLVM_TARGET_ARCH=AArch64 \
    -DLLVM_HOST_TRIPLE=arm64-apple-darwin24 -DLLVM_DEFAULT_TARGET_TRIPLE=arm64-apple-darwin24 \
    -DLLVM_TABLEGEN="$(command -v llvm-tblgen-21)" -DLLVM_ENABLE_ZLIB=OFF -DLLVM_ENABLE_ZSTD=OFF \
    -DLLVM_ENABLE_LIBXML2=OFF -DLLVM_ENABLE_LIBEDIT=OFF -DLLVM_ENABLE_LIBPFM=OFF -DLLVM_BUILD_TOOLS=OFF \
    -DLLVM_INCLUDE_TOOLS=OFF -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF \
    -DLLVM_INCLUDE_UTILS=OFF -DLLVM_INCLUDE_DOCS=OFF -DLLVM_ENABLE_RTTI=ON -DLLVM_ENABLE_BINDINGS=OFF > llvm-setup.log
  ninja -C llvm > llvm-build.log || { grep -m20 -E "error|FAILED" llvm-build.log; exit 1; }
fi

cat > cross.ini <<I
[binaries]
c = '$W/bin/mac-cc'
cpp = '$W/bin/mac-c++'
objc = '$W/bin/mac-cc'
objcpp = '$W/bin/mac-c++'
ar = '$W/bin/mac-ar'
ranlib = '$W/bin/mac-ranlib'
strip = 'llvm-strip-21'
llvm-config = '$W/bin/mac-llvm-config'
pkg-config = 'pkg-config'
[properties]
pkg_config_libdir = '$W/pc'
needs_exe_wrapper = true
[host_machine]
system = 'darwin'
subsystem = 'macos'
kernel = 'xnu'
cpu_family = 'aarch64'
cpu = 'arm64'
endian = 'little'
I
# shellcheck disable=SC2086
[ -f mac/build.ninja ] || PKG_CONFIG_LIBDIR=$W/pc meson setup mac mesa --cross-file cross.ini $options \
  -Dshared-llvm=disabled -Dexpat=disabled -Dxmlconfig=disabled > mac-setup.log
# shellcheck disable=SC2086
ninja -C mac $libs > mac-build.log || { grep -m20 -E "error|FAILED" mac-build.log; exit 1; }
mkdir -p macobj
llvm_headers="-I$W/llvm-project-$llvm.src/llvm/include -I$W/llvm/include"
compile mac bin/mac-cc macobj mesa/src/compiler/air/air_metal.c "$metal"/rwa/malum_{gpud,appd}.c "$wf/compiler/air_stitch.c"
# shellcheck disable=SC2046,SC2086
bin/mac-c++ macobj/{malum_gpud,malum_appd,air_stitch,air_metal}.o $(printf 'mac/%s ' $libs) llvm/lib/*.a -Lzlib -lz \
  "$wf/radeonsi/IOSurface.tbd" "$wf/radeonsi/CoreFoundation.tbd" -o malum_gpud
# llvmpipe names its shader cache after the binary's time: make that a function of what compiles shaders (Mesa,
# its patch, LLVM), so a rebuild of our own code keeps the cache; the shaders' own keys cover the IR we feed it.
touch -d "@$((0x$(cat "$wf/radeonsi/mesa.patch" <(echo "$mesa_commit $llvm") | sha256sum | cut -c1-7)))" malum_gpud
ls -l malum_gpud
