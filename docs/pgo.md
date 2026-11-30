# Profile-guided build

The emulator's own C++ - the RSX thread's FIFO reader and draw path, the Vulkan backend, the lv2 system calls, the
SPU channel and MFC code, the port's runtime - compiled with the counts of a real run: the compiler lays the hot
paths out in a row, inlines where it is hot and stops spending space where it is cold. It does **not** touch the
recompiled game code (what RPCS3's LLVM recompilers make of PPU and SPU programs at run time), nor the prebuilt LLVM
and Mesa libraries.

Three steps: an instrumented build that counts, a training run on the console, and the build that uses the counts.

## 0. Once: the profiling runtime

clang's instrumented code needs compiler-rt's profile runtime. For the PS4 only the part that keeps the counters and
writes them into a buffer is built (`scripts/build-pgo-runtime.sh` -> `$PS4_BUILD_ROOT/sysroot/lib/libps4_profile.a`):
the runtime's own file code, start-up hook and exit handler are left out, the port writes the buffer itself.

Sources: `compiler-rt-21.1.8.src.tar.xz` from the LLVM release the compiler is
(<https://github.com/llvm/llvm-project/releases/tag/llvmorg-21.1.8>; 2.6 MB), `lib/profile` and `include/profile`
unpacked to `~/rpcs3-build/dl/compiler-rt-21.1.8/compiler-rt-21.1.8.src/`.

    bash scripts/build-pgo-runtime.sh

## 1. The instrumented build

In its own build folder, so the normal one stays as it is:

    export RPCS3_BUILD=~/rpcs3-build/build/rpcs3-pgo
    bash scripts/configure-rpcs3.sh -DPS4_PGO=generate
    bash scripts/build-rpcs3.sh -k 0
    RPCS3_VERSION=XX.YY bash scripts/package-rpcs3.sh

`PS4_PGO=generate` (toolchain/ps4-love-style.cmake): `-fprofile-generate -mllvm -disable-vp=true` on everything the
RPCS3 build compiles (edge counters only: instrumented code calls nothing, so the allocator and the signal handlers
can be instrumented like the rest), the profile's sections kept inside `.data` by the linker script (as orphans
create-fself would cut them off), the runtime linked in, and `PS4_PGO_GENERATE` defined: the hook gets

| command | |
|---|---|
| `pgo-dump [name]` | writes the counts so far to `/data/rpcs3/pgo/<name>.profraw` (`rpcs3` without a name) |
| `pgo-reset` | sets the counters to zero |

The boot trace says `pgo: this is the instrumented build ...`. It runs slower; it is for the training run only.

## 2. The training run

With the instrumented package installed and RPCS3 at its game list:

    python tools/pgo_train.py 192.168.0.90 <folder for the profiles>

About 25 minutes: Tekken 6 (menu, Practice fight), inFamous (title), Grand Theft Auto IV (game scene), Sonic the
Hedgehog, Tekken Tag Tournament 2 (demo fight), Devil May Cry 4 - each started, played into its scene, dumped
(`pgo-dump <scene>`) and fetched before the next start: a game start is a new process, and the counts are the
process's. Then, on the PC:

    llvm-profdata-21 merge -o ~/rpcs3-build/pgo/rpcs3.profdata <folder>/*.profraw

## 3. The optimised build

The normal build folder, configured once with the profile; every later build uses it:

    unset RPCS3_BUILD
    bash scripts/configure-rpcs3.sh -DPS4_PGO=use -DPS4_PGO_DATA=$HOME/rpcs3-build/pgo/rpcs3.profdata
    bash scripts/build-rpcs3.sh -k 0

Functions that changed since the training run are compiled without their counts (clang says so only with
`-Wprofile-instr-out-of-date`, which the build switches off); a new training run is due when much of the hot code has
changed. Back to a build without the profile: `-DPS4_PGO=` at configure.
