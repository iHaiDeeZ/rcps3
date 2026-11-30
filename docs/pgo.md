# Profile-guided build

The emulator's own C++ - the RSX thread's FIFO reader and draw path, the Vulkan backend, the lv2 system calls, the
SPU channel and MFC code, the port's runtime - compiled with the counts of a real run: the compiler inlines more
where it is hot, puts the blocks of a function in the order they run and the hot functions next to each other. It
does **not** touch the recompiled game code (what RPCS3's LLVM recompilers make of PPU and SPU programs at run time),
nor the prebuilt LLVM and Mesa libraries.

Three steps: an instrumented build that counts, a training run on the console, and the build that uses the counts.
A package can carry the plain build next to the profile-guided one (its *twin*), so that both are measured on one
install - see "Comparing two builds" below.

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

The boot trace says `pgo: this is the instrumented build ...`, the hook's `info` says `build instrumented`. It runs
slower (v02.91: Tekken 6's menu 48 instead of 51-52 fps, its Practice fight 31 instead of 41, inFamous' title 5.7
instead of 7.4; Grand Theft Auto IV's game scene, which waits on recompiled SPU code, the same 6-7): it is for the
training run only. A dump is 7.6 MB (394,000 counters of 53,700 functions) and takes half a second.

## 2. The training run

With the instrumented package installed and RPCS3 running:

    python tools/pgo_train.py 192.168.0.90 <folder for the profiles>

About 30 minutes: Tekken 6 (menu, Practice fight), inFamous (title), Grand Theft Auto IV (game scene), Sonic the
Hedgehog, Tekken Tag Tournament 2 (demo fight), Devil May Cry 4 - each started, played into its scene, dumped
(`pgo-dump <scene>`) and fetched before the next start: a game start is a new process, and the counts are the
process's. `PGO_TRAIN_VERBOSE=1` prints every 5 s report (the timeline of each start). Then, on the PC:

    llvm-profdata-21 merge -o ~/rpcs3-build/pgo/rpcs3.profdata <folder>/*.profraw

`llvm-profdata-21 show --detailed-summary --topn=40 <profdata>` says what the profile calls hot. It is also a map of
the emulator's own busiest loops, whatever is done with it.

## 3. The optimised build

    bash scripts/configure-rpcs3.sh -DPS4_PGO=use -DPS4_PGO_DATA=$HOME/rpcs3-build/pgo/rpcs3.profdata
    bash scripts/build-rpcs3.sh -k 0

**The normal build folder (`~/rpcs3-build/build/rpcs3`) is configured this way since 2026-11-30**: the build that
ships is the profile-guided one, and nothing extra is needed for a new version. Every object depends on the profile
and ninja does not know it: after a new profile, `ninja -C ~/rpcs3-build/build/rpcs3 -t clean` first. A plain build
(for a twin, below) gets a folder of its own:

    RPCS3_BUILD=~/rpcs3-build/build/rpcs3-plain bash scripts/configure-rpcs3.sh -DPS4_PGO=
    RPCS3_BUILD=~/rpcs3-build/build/rpcs3-plain bash scripts/build-rpcs3.sh -k 0

`PS4_PGO=use` is `-fprofile-use` with LLVM's defaults changed where they would cost what the training run did not
reach - what one game never enters (a texture format, a system call, the PPU interpreter) is another game's every
frame:

| option | LLVM's default with a profile | here |
|---|---|---|
| `-mllvm -pgso=false` | code that is not hot is compiled for size | compiled as before, -O3 |
| `-mllvm -inline-cold-callsite-threshold=250` | a call the training run never made is inlined only if tiny (45) | -O3's plain threshold |
| `-mllvm -inlinecold-threshold=250` | the same for a function it never entered | -O3's plain threshold |
| `-mllvm -disable-vp=true` | looks for value sites (indirect call targets, memcpy sizes) | none, as in the counting build - without it every function with an indirect call is reported as a stale profile |

(Each `-mllvm <option>` is written `"SHELL:-mllvm <option>"` in the CMake file: CMake drops a repeated `-mllvm`.)

What the profile then adds: more inlining where it is hot, the blocks of a function in the order they run, and - by
the linker script - the hot functions in one piece. With a profile clang names the section of a hot function
`.text.hot.` and of one the training run never or hardly entered `.text.unlikely.`; the script's single rule for all
of `.text` would have left each where its object file is, spread over 100 MB. `PS4_PGO=use` orders them as GNU ld
does: unlikely, exit, start-up, hot (between `__text_hot_start` and `__text_hot_end`), the rest.

`PS4_PGO_USE` is defined: the boot trace says `build: profile-guided`, the hook's `info` `build profile-guided`
(`plain` for a build without a profile).

Functions that changed since the training run are compiled without their counts, and the build log names each
(`hash mismatch`, see "When to train again" below). Back to a build without the profile: `-DPS4_PGO=` at configure.

A function's name in the cold part says nothing by itself: `rsx::thread::ps4_fifo_fast` is in `.text.unlikely`
because it is inlined into `rsx::thread::run_FIFO`, which is hot, and the copy left over is never called.

## Comparing two builds: the twin

Frame rates differ from start to start by more than a careful optimisation gains, and an install between two
measurements makes it worse. So a package can carry two executables built from the same source:

    RPCS3_VERSION=XX.YY RPCS3_TWIN=~/rpcs3-build/build/rpcs3-plain bash scripts/package-rpcs3.sh

`eboot.bin` is `RPCS3_BUILD`'s (what the PS4 starts), `eboot-twin.bin` is `RPCS3_TWIN`'s (the package grows by its
116 MB). The hook's

    boot-exe twin <path>        (boot-exe main <path>, or boot-exe <executable> <path>)

starts a game as `boot-direct` does, in the twin: the restart is `sceSystemServiceLoadExec` with that file instead of
`/app0/eboot.bin`. The boot trace says which build runs (`build: plain | the package has a twin executable ...`), and
so does `info`. The symbols of both are kept (`~/rpcs3-build/oelf/v<version>-<build>.elf`; `tools/ps4hook.py`
picks the running one's for `top`).

Both run the same compiled game code: the PPU and SPU object caches are keyed by the code and the settings, not by
the executable. Only the keys that find an SPU object before LLVM's passes (`spu-obj-early`) hold the build, so the
first start of a game in either executable takes the 25 s longer that the first start on a new version takes.

    python tools/ab_twin.py 192.168.0.90 <rounds> <scene> [scene ...]

starts both in turn (main, twin, then twin, main in the next round), plays each into the scene and takes the 5 s
reports there; at the end the means of either build's starts and the difference. Scenes: `infamous` (title, 10,000
draws: the RSX thread at its limit), `tekken` (Offline Mode menu, Practice fight), `sonic` (the first 3D scene). About
2.5 minutes a start for inFamous, 3.5 for Sonic, 4.5 for Tekken 6.

## What it is worth (v02.92, base PS4, 2026-11-30)

Plain twin against the profile-guided build, two rounds each (the starts, the threads and what was not measured:
[hook.md](hook.md), "A profile-guided build"):

| scene | plain | profile-guided | |
|---|---|---|---|
| inFamous, title (10,200 draws) | 7.30 fps | 8.68 fps | +19% |
| Sonic the Hedgehog, first 3D scene (1,069 draws) - not in the training | 27.8 | 34.7 | +25% |
| Tekken 6, Practice fight | 38.3 | 43.1 | +12% |
| Tekken 6, Offline Mode menu | 51.5 | 53.1 | +3% |

The more of a scene's frame is the RSX thread, the more it gains; the RSX thread's busy share falls by up to 14
points and the PPU main thread becomes the busiest or nearly so.

## The profile in use

The dumps, all taken with v02.91, are in `out/pgo/raw/` of the repository folder (not in git): Tekken 6, inFamous,
Grand Theft Auto IV, Sonic the Hedgehog, Tekken Tag Tournament 2 (two starts: loading only, and title with demo
fight), Devil May Cry 4 (start-up and a static screen) and the game list.

- **v02.92** was built with `rpcs3-v02.91-no-sonic.profdata` - Sonic's dump left out on purpose, as the test of a
  game the build was not trained on (94.9 billion counts; a block is hot from 464,279 on: 4,399 of 393,669).
- **Every build after it** uses `~/rpcs3-build/pgo/rpcs3.profdata` = `rpcs3-v02.91-all.profdata`, all eight dumps
  (copies of both in `out/pgo/`): the normal build folder is configured `PS4_PGO=use` with it.

**When to train again.** A function that changed since the training run is compiled without its counts, and the
build log says so, once per function: `function control flow change detected (hash mismatch)`
(`grep -c "hash mismatch" ~/rpcs3-build/logs/<build log>`; 2 after v02.92's changes to ps4_main.cpp). A handful in
start-up or hook code means nothing; when functions of the RSX path, the Vulkan backend or the lv2 calls show up
there, install an instrumented build and run the training again.
