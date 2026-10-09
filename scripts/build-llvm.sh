#!/usr/bin/env bash
# Cross-build LLVM's libraries for the PS4 (static, X86 target only) into $PS4_SYSROOT/llvm, for
# RPCS3's PPU and SPU recompilers (3rdparty/llvm: X86, Core, ExecutionEngine, MCJIT, Passes).
# The version matches the host's clang/llvm-tblgen 21.1.8, so the host tblgen is used instead of
# building a native one.
#
#   scripts/build-llvm.sh            configure (once) + build + install
#   scripts/build-llvm.sh setup      reconfigure from scratch
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
TC="$HERE/../toolchain"
source "$TC/env.sh"
need cmake ninja curl

LLVM_VER=21.1.8
SRC="$PSB/src/llvm-project-$LLVM_VER.src"
BLD="$PSB/build/llvm"
PREFIX="$PS4_SYSROOT/llvm"
JOBS="${JOBS:-16}"
unset PKG_CONFIG_PATH CFLAGS CXXFLAGS LDFLAGS CPPFLAGS

if [ ! -d "$SRC/llvm" ]; then
    mkdir -p "$PSB/src"
    tarball="$PSB/src/llvm-project-$LLVM_VER.src.tar.xz"
    [ -f "$tarball" ] || curl -fL --retry 5 --retry-all-errors -o "$tarball" \
        "https://github.com/llvm/llvm-project/releases/download/llvmorg-$LLVM_VER/llvm-project-$LLVM_VER.src.tar.xz"
    tar -xJf "$tarball" -C "$PSB/src" "llvm-project-$LLVM_VER.src/"{llvm,cmake,third-party}
fi

# PS4: the FreeBSD kernel underneath, but none of the FreeBSD userland headers LLVM's FreeBSD paths
# use: take LLVM's generic Unix paths there (scripts/patch-llvm-ps4.py, idempotent).
python3 "$HERE/patch-llvm-ps4.py" "$SRC"

if [ "${1:-}" = setup ] || [ ! -f "$BLD/build.ninja" ]; then
    rm -rf "$BLD"
    # PS4_TRY_LINK: configure checks link real PS4 executables, so Linux-only functions musl's
    # libc.a declares aren't taken as present.
    cmake -G Ninja -S "$SRC/llvm" -B "$BLD" \
        -DCMAKE_TOOLCHAIN_FILE="$TC/ps4-deps.cmake" \
        -DPS4_TRY_LINK=ON \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" \
        -DCMAKE_POLICY_VERSION_MINIMUM=3.5 \
        -DLLVM_HOST_TRIPLE=x86_64-unknown-freebsd12 \
        -DLLVM_DEFAULT_TARGET_TRIPLE=x86_64-unknown-freebsd12 \
        -DLLVM_TARGETS_TO_BUILD=X86 \
        -DLLVM_TARGET_ARCH=X86 \
        -DLLVM_TABLEGEN=/usr/lib/llvm-21/bin/llvm-tblgen \
        -DLLVM_NATIVE_TOOL_DIR=/usr/lib/llvm-21/bin \
        -DLLVM_BUILD_TOOLS=OFF -DLLVM_INCLUDE_TOOLS=OFF -DLLVM_BUILD_UTILS=OFF -DLLVM_INCLUDE_UTILS=OFF \
        -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF \
        -DLLVM_INCLUDE_DOCS=OFF -DLLVM_BUILD_RUNTIME=OFF -DLLVM_INCLUDE_RUNTIMES=OFF \
        -DLLVM_ENABLE_PROJECTS= -DLLVM_ENABLE_RUNTIMES= \
        -DLLVM_ENABLE_RTTI=OFF -DLLVM_ENABLE_EH=OFF -DLLVM_ENABLE_THREADS=ON \
        -DLLVM_ENABLE_ZLIB=OFF -DLLVM_ENABLE_ZSTD=OFF -DLLVM_ENABLE_LIBXML2=OFF \
        -DLLVM_ENABLE_TERMINFO=OFF -DLLVM_ENABLE_LIBEDIT=OFF -DLLVM_ENABLE_LIBPFM=OFF \
        -DLLVM_ENABLE_CURL=OFF -DLLVM_ENABLE_HTTPLIB=OFF -DLLVM_ENABLE_FFI=OFF \
        -DLLVM_ENABLE_BINDINGS=OFF -DLLVM_ENABLE_OCAMLDOC=OFF -DLLVM_ENABLE_PLUGINS=OFF \
        -DLLVM_ENABLE_PIC=ON -DLLVM_BUILD_LLVM_DYLIB=OFF -DLLVM_LINK_LLVM_DYLIB=OFF \
        -DLLVM_ENABLE_ASSERTIONS=OFF -DLLVM_ENABLE_WARNINGS=OFF -DLLVM_ENABLE_BACKTRACES=OFF \
        -DLLVM_ENABLE_CRASH_OVERRIDES=OFF -DLLVM_ENABLE_UNWIND_TABLES=ON \
        -DLLVM_USE_INTEL_JITEVENTS=OFF -DLLVM_USE_PERF=OFF -DLLVM_USE_OPROFILE=OFF \
        -DLLVM_ENABLE_Z3_SOLVER=OFF -DLLVM_HAVE_LIBXAR=OFF \
        -DHAVE_SYSEXITS_H=0 -DHAVE_MALLINFO=0 -DHAVE_MALLINFO2=0 -DHAVE_PTHREAD_GETNAME_NP=0 \
        -DHAVE_PTHREAD_SETNAME_NP=0 -DHAVE_PTHREAD_GET_NAME_NP=0 -DHAVE_PTHREAD_SET_NAME_NP=0 \
        -DHAVE_SBRK=0 -DHAVE_BACKTRACE=0 -DBacktrace_FOUND=OFF
fi
# All component libraries (the tools are off); RPCS3 picks what it needs through LLVMConfig.cmake.
ninja -C "$BLD" -j"$JOBS" ${KEEP_GOING:+-k 0} install
ls "$PREFIX/lib" | head -80
du -sh "$PREFIX"
