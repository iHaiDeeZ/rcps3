#!/usr/bin/env bash
# The profiling runtime for a profile-guided build (clang -fprofile-generate), for the PS4.
#
# compiler-rt's lib/profile, the parts that collect the counters and write them into a buffer:
# the port writes that buffer to a file itself (hook "pgo-dump", rpcs3/ps4/ps4_main.cpp), so
# the runtime's own file code, its start-up hook and its exit handler are left out
# (InstrProfilingFile.c, InstrProfilingRuntime.cpp; the port defines __llvm_profile_runtime).
#
# Source: compiler-rt-<version>.src.tar.xz of the LLVM release the compiler is (clang --version),
#   https://github.com/llvm/llvm-project/releases/download/llvmorg-21.1.8/compiler-rt-21.1.8.src.tar.xz
# unpacked (lib/profile and include/profile are enough) to $PS4_BUILD_ROOT/dl/compiler-rt-21.1.8/.
# The raw profile's version (INSTR_PROF_RAW_VERSION) has to be the compiler's.
# (-U__ORBIS__: InstrProfilingUtil.h gives __ORBIS__ its own getenv/setenv/fork stubs, Sony's SDK
# having none; OpenOrbis' headers declare them.)
#
#   build-pgo-runtime.sh   ->  $PS4_BUILD_ROOT/sysroot/lib/libps4_profile.a
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/../toolchain/env.sh"
VER="${COMPILER_RT_VER:-21.1.8}"
SRC="${COMPILER_RT_SRC:-$PSB/dl/compiler-rt-$VER/compiler-rt-$VER.src}"
OUT="$PSB/build/pgo-runtime"
[ -f "$SRC/lib/profile/InstrProfilingBuffer.c" ] || { echo "no compiler-rt sources at $SRC (see the head of this script)" >&2; exit 1; }
mkdir -p "$OUT"
rm -f "$OUT"/*.o
FILES="InstrProfiling InstrProfilingBuffer InstrProfilingInternal InstrProfilingMerge InstrProfilingNameVar
       InstrProfilingVersionVar InstrProfilingValue InstrProfilingWriter InstrProfilingPlatformLinux"
# InstrProfilingPlatformLinux.c writes the binary's build ID into the profile when <elf.h> has
# NT_GNU_BUILD_ID, through __ehdr_start and _DYNAMIC - which the PS4 link (its own linker script)
# does not define. Included first, with the macro taken away again, the file builds its stub.
printf '#include <elf.h>\n#include <link.h>\n#undef NT_GNU_BUILD_ID\n' > "$OUT/no_build_id.h"
for f in $FILES; do
    extra=()
    [ "$f" = InstrProfilingPlatformLinux ] && extra=(-include "$OUT/no_build_id.h")
    # shellcheck disable=SC2086
    "$PS4_CC" $PS4_BASE_FLAGS -isystem "$PS4_SYSROOT/include" -O2 -march=btver2 -fvisibility=hidden \
        -DCOMPILER_RT_HAS_ATOMICS=1 -U__ORBIS__ -I"$SRC/include" -I"$SRC/lib/profile" "${extra[@]}" \
        -c "$SRC/lib/profile/$f.c" -o "$OUT/$f.o"
done
rm -f "$PS4_SYSROOT/lib/libps4_profile.a"
"$PS4_AR" rcs "$PS4_SYSROOT/lib/libps4_profile.a" "$OUT"/*.o
echo "built $PS4_SYSROOT/lib/libps4_profile.a:"
"$PS4_AR" t "$PS4_SYSROOT/lib/libps4_profile.a" | tr '\n' ' '; echo
