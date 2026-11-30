#!/usr/bin/env bash
# Configure RPCS3 for PS4 (rpcs3): the core without Qt, the PS4 frontend (rpcs3/ps4), Vulkan on
# Mesa's RADV/GNM, LLVM 21 from the sysroot. Run through ~/rpcs3 (no space in the path).
#   configure-rpcs3.sh [extra cmake args...]
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/ps4-env.sh"
SRC="${RPCS3_SRC:-$PS4_BUILD_ROOT/src/rpcs3}"
BUILD="${RPCS3_BUILD:-$PS4_BUILD_ROOT/build/rpcs3}" # RPCS3_BUILD: another build folder (the instrumented build of docs/pgo.md)
SYSROOT="$PS4_BUILD_ROOT/sysroot"
export PS4_SYSROOT="$SYSROOT"
export PKG_CONFIG_LIBDIR="$SYSROOT/lib/pkgconfig"
unset PKG_CONFIG_PATH
ps4_cmake -S "$SRC" -B "$BUILD" -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$HERE/../toolchain/ps4-rpcs3.cmake" \
    "-DCMAKE_PROJECT_rpcs3_INCLUDE=$HERE/../toolchain/ps4-love-style.cmake" \
    -DPS4_PAID="${PS4_PAID:-0x3800000000000035}" \
    -DPS4_MESA_SOURCE="$PS4_BUILD_ROOT/src/mesa" \
    -DPS4_MESA_BUILD="$PS4_BUILD_ROOT/build/mesa" \
    -DLLVM_DIR="$SYSROOT/llvm/lib/cmake/llvm" \
    -DZLIB_ROOT="$SYSROOT" -DCURL_DIR="$SYSROOT/lib/cmake/CURL" \
    "$@"
