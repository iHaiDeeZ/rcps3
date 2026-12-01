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
# -DPS4_LTO=thin (link-time optimisation, docs/pgo.md) needs LLVM 21's linker and archiver in place of
# PacBrew's LLVM 12 ones, which cannot read clang 21's bitcode.
# Without a -DPS4_LTO argument the build folder keeps what it was configured with. The normal folder is the
# profile-guided + ThinLTO build that ships, and a bare "configure-rpcs3.sh" (scripts/rebuild-rpcs3.sh runs one)
# took the missing argument for "no LTO": it configured the folder from scratch, as a plain build - a package
# built after that would have been slower without a word, by 14% in Tekken 6's fight and 28% in Sonic's scene
# (docs/pgo.md's figures for the plain build against the one that ships). Found 2026-12-01, before it cost one.
LTO=""
case " $* " in
    *" -DPS4_LTO=thin "*) LTO=thin ;;
    *" -DPS4_LTO="*) LTO="" ;;
    *)
        if [ -f "$BUILD/CMakeCache.txt" ]; then
            LTO="$(sed -n 's/^PS4_LTO:[A-Z]*=//p' "$BUILD/CMakeCache.txt")"
        fi ;;
esac
TOOLS=()
if [ "$LTO" = thin ]; then
    TOOLS=(-DCMAKE_LINKER=/usr/bin/ld.lld-21 -DCMAKE_AR=/usr/bin/llvm-ar-21 -DCMAKE_RANLIB=/usr/bin/llvm-ranlib-21)
fi
# A build folder remembers its linker and archiver outside the cache (CMakeFiles/<version>/CMake*Compiler.cmake),
# and that wins over -D: when they change, the folder is configured from scratch (its objects are rebuilt anyway).
if [ -f "$BUILD/CMakeCache.txt" ]; then
    want=0; [ ${#TOOLS[@]} -gt 0 ] && want=1
    has=0; grep -qs 'set(CMAKE_LINKER "/usr/bin/ld.lld-21")' "$BUILD"/CMakeFiles/*/CMakeCXXCompiler.cmake && has=1
    if [ "$want" != "$has" ]; then
        echo "configure-rpcs3: the linker and archiver change - configuring $BUILD from scratch"
        rm -rf "$BUILD/CMakeCache.txt" "$BUILD/CMakeFiles"
    fi
fi
ps4_cmake -S "$SRC" -B "$BUILD" -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$HERE/../toolchain/ps4-rpcs3.cmake" \
    "-DCMAKE_PROJECT_rpcs3_INCLUDE=$HERE/../toolchain/ps4-love-style.cmake" \
    -DPS4_PAID="${PS4_PAID:-0x3800000000000035}" \
    -DPS4_MESA_SOURCE="$PS4_BUILD_ROOT/src/mesa" \
    -DPS4_MESA_BUILD="$PS4_BUILD_ROOT/build/mesa" \
    -DLLVM_DIR="$SYSROOT/llvm/lib/cmake/llvm" \
    -DZLIB_ROOT="$SYSROOT" -DCURL_DIR="$SYSROOT/lib/cmake/CURL" \
    "${TOOLS[@]}" "$@"
