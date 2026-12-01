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

    python tools/ab_twin.py 192.168.0.90 <rounds> <scene> [scene ...] [--exe <executable> ...]

starts both in turn (main, twin, then twin, main in the next round; with `--exe`, the executables named: `main`,
`twin`, or a test build's name, see below), plays each into the scene and takes the 5 s reports there; at the end
the means of every build's starts and the difference to the first. Scenes: `infamous` (title, 10,000
draws: the RSX thread at its limit), `tekken` (Offline Mode menu, Practice fight), `sonic` (the first 3D scene). About
2.5 minutes a start for inFamous, 3.5 for Sonic, 4.5 for Tekken 6. The same build repeats to 0.2-0.3% in Tekken 6's
fight, 0.5-1% in Sonic's scene and Tekken 6's menu, up to 2.5% in inFamous' title: what is to be seen decides the
scene.

## Test builds without an install

`boot-exe` takes any executable on the console, and the PS4 loads one from `/data` as it loads the package's (found
on v02.92: `/data/rpcs3/exe/plain.bin` started inFamous, `info` said `build plain`). So a build under test is
uploaded, not installed - with v02.92 or later installed:

    export RPCS3_BUILD=~/rpcs3-build/build/rpcs3-x1
    bash scripts/configure-rpcs3.sh -DPS4_PGO=use -DPS4_PGO_DATA=$HOME/rpcs3-build/pgo/rpcs3.profdata \
        -DPS4_BUILD_LABEL=split-tsp \
        "-DPS4_EXTRA_COMPILE_OPTIONS=-fsplit-machine-functions;SHELL:-mllvm -enable-ext-tsp-block-placement=1"
    bash scripts/build-rpcs3.sh -k 0
    python tools/push_exe.py 192.168.0.90 split-tsp rpcs3-x1        (to /data/rpcs3/exe/split-tsp.bin)
    python tools/push_exe.py 192.168.0.90 base rpcs3                (the build to compare it with)
    python tools/ab_twin.py 192.168.0.90 2 tekken sonic --exe base --exe split-tsp
    python tools/push_exe.py 192.168.0.90 --remove base split-tsp

- `PS4_BUILD_LABEL` is the name the build gives itself in the boot trace and in `info` (`build split-tsp`), so a
  comparison says which executable ran; `PS4_EXTRA_COMPILE_OPTIONS` are its own compile options (a CMake list, an
  option with an argument as one `SHELL:` entry).
- A test executable uses the installed package's `/app0` (version.txt, icons, system modules) and all of
  `/data/rpcs3`: it differs from an installed build only in where its file is. Compare two uploaded executables
  rather than an uploaded one with the installed one.
- Nothing stays switched: a start from the PS4's menu is the installed build, and so is a game started from the game
  list after a test run (that restart uses `/app0/eboot.bin`).
- Remove the executables afterwards (117 MB each).
- From Git Bash a console path as a bare argument is rewritten (`/data/...` becomes `C:/Program Files/Git/data/...`):
  give `--exe` a name, not a path, or set `MSYS_NO_PATHCONV=1`.

### Settings for one start (v02.94)

Some settings only take effect at a game's start (Multithreaded RSX, the SPU block size, the PPU and SPU decoders),
and a game may have a custom config that is the user's. From v02.94 a start can carry settings of its own without
any config file being touched:

    /data/rpcs3/test-settings.txt        Video/Multithreaded RSX = true
                                         Core/SPU Block Size = Mega          (paths as in config.yml, "#" comments)

The next game start reads the file and **deletes it**, applies the lines on top of the game's own settings (global
config, custom config or database entry) and says so in the trace (`test settings: Video/Multithreaded RSX = true
for this start (the game's own: false)`) and in the hook's `info` (`test settings ...`). While that game runs
nothing saves settings - the home menu's changes of that run are not written - and when it stops the settings are
the game's own again (taken back in the emulator's stop callback, so after the hook's `quit` too - the first test
build took them back only on a stop that asked to quit RPCS3, and `info` kept naming them at the game list).
A file left behind by a script that died can only reach the one next start.

    python tools/ab_setting.py 192.168.0.90 2 sonic "Video/Multithreaded RSX = true" --exe causes --sample

starts the game in turn with its own settings and with the given ones (same executable both times), plays it into
the scene as `ab_twin.py` does and prints the frame rate, the threads' busy shares and the trace's submit lines;
`--sample` also runs the sampler for 32 s per start and fetches its log. It ends by removing the file and quitting
the game. The executable has to be v02.94 or newer (an older one ignores the file - the script sees it in `info`
and does not count the start).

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

## Cold-code splitting, block placement and link-time optimisation (test builds, base PS4, 2026-11-30)

Three builds from the same source and the same profile (all eight dumps), run from `/data/rpcs3/exe` on an installed
v02.92, two rounds each (`tools/ab_twin.py ... --exe`):

| scene | profile-guided ("base") | + split + ext-TSP ("split-tsp") | + ThinLTO ("lto") |
|---|---|---|---|
| Sonic the Hedgehog, 3D scene (1,069 draws) | 34.65 fps (one start; the other took another way) | 34.99, 34.99 (**+1.0%**) | 38.58, 38.58 (**+10.3%** over split-tsp) |
| Tekken 6, Practice fight | 42.59, 41.85 | 42.50, 43.10 (+1.4%) / 42.88, 42.09 | 43.42, 43.11 (**+1.9%**) |
| Tekken 6, Offline Mode menu | 52.78, 52.35 | 53.18, 53.40 (+1.4%) / 53.13, 52.05 | 53.58, 53.57 (**+1.9%**) |

(split-tsp was measured twice: against base, and an hour later against lto.)

- **`-fsplit-machine-functions` and ext-TSP block placement: about +1%**, the same sign in every scene part but no
  larger than what two starts of one build differ by in Tekken 6. The hot piece halves (1,359 -> 652 KiB; 4,907
  functions have a `.cold` part in `.text.split.*`).
- **ThinLTO: +10% where the emulator's own code is the limit, +2% where the game's main thread is.** In Sonic the
  PPU main thread goes from 85% to 93% busy with it (the RSX thread stays at 89-90%); in Tekken 6's fight the RSX
  thread falls from 84% to 76% while the main thread stays at 84-85%. Text shrinks from 75.0 to 72.9 MB, the
  executable from 117.4 to 113.8 MB. A build takes 7.5 minutes instead of 5.
- lld 21 (which ThinLTO needs: PacBrew's lld 12 cannot read clang 21's bitcode) lays the segments out as lld 12 does,
  `check-oelf` passes, and the PS4 loads the result.
- Three of 24 starts took a wrong turn (Tekken 6's fight left after 40 s; Sonic's blind presses in another scene,
  once in each of two builds): `ab_twin.py` counts only reports whose draws are the scene's.

**All of it is in the build that ships from here on**: `PS4_PGO=use` now includes the splitting and the block
placement, and `-DPS4_LTO=thin` adds ThinLTO:

    bash scripts/configure-rpcs3.sh -DPS4_PGO=use -DPS4_PGO_DATA=$HOME/rpcs3-build/pgo/rpcs3.profdata -DPS4_LTO=thin
    bash scripts/build-rpcs3.sh -k 0

`configure-rpcs3.sh` passes LLVM 21's `ld.lld-21`, `llvm-ar-21` and `llvm-ranlib-21` with it and configures the
folder from scratch when the tools change (a build folder remembers its linker outside the cache, and that wins over
`-D`). The linker gets the profile options again (`--lto-O3 -mllvm -pgso=false ...`), since the optimiser runs there,
and keeps its work in `<build folder>/thinlto-cache`. Such a build calls itself `profile-guided+lto`. The normal build
folder is configured this way, and **v02.93 is that build** (package 120,127,488 bytes, md5
d984b0d01b880a9cf38ed596eaade4bb, on both consoles; one executable, no twin). Before it was packaged its executable
ran Sonic's scene from `/data/rpcs3/exe`: 38.52 fps, as the `lto` test build (38.58), nothing alarming in the trace.

**v02.94** (2026-12-01) is the same build of the newer source (package 120,127,488 bytes, md5
b369cdb391052e561b9dd79f5f3c2d16; built in 138 s - 83 objects, the rest out of the ThinLTO cache). It was not run
before it was packaged (docs/hook.md, the crash of 2026-12-01). The build log has 24 lines of functions without
their profile; two were there in v02.93 (the remote control's command handler and `main`), the rest came with the
changes since: `VKGSRender::flush_command_queue` (its busiest block ran 10.1 million times in the training run -
the submit-cause counters), `spu_thread::push_snr` (4.0 million - the `spu-wake-seq` switch),
`VKGSRender::on_access_violation` (277,000), `fs::file`'s constructor (125,000), `ps4_fg::submit` (108,000), the
hook's command runner, and start-up code. The profile in use has 108.7 billion counts and calls a block hot from
526,771 on: the busiest of the new ones is 0.009% of the counts. Nothing to train again for.

**A folder keeps its configuration** (since 2026-12-01). `configure-rpcs3.sh` without a `-DPS4_LTO` argument used
to take that for "no LTO" and configure the folder from scratch - `rebuild-rpcs3.sh`, which runs a bare configure,
would have turned the normal folder into a plain build without a word. Now a missing argument means "as the folder
is" (`-DPS4_LTO=` asks for none), `rebuild-rpcs3.sh` gives a new normal folder (its `clean`, or a first build) the
shipping configuration when the profile is there and prints `PS4_PGO` / `PS4_LTO` after the build, and
`package-rpcs3.sh` says which build it packages, with a note when it is not the profile-guided + ThinLTO one.

**v03.00** (2026-12-01; package md5 cb46856226b1ffefbb6509970a06c318) is v02.94's source with LLVM's linker
patched and a change to the port's allocator (docs/hook.md, "Out of memory in a first compile"). No function lost
its profile through it - after a first version that cost `malloc`, `calloc`, `realloc` and `memalign` theirs
**without a line in the build log**. Two things that version taught:

- **The log's "hash mismatch" lines are not the whole list.** For the port's files (`port/*.cpp`) none appeared,
  although four functions were compiled without their counts. The object says it for certain - it is bitcode in a
  ThinLTO build: `llvm-dis-21 <object>.obj -o x.ll`, and a function's `define` line carries `!prof` (kept) or
  `!annotation` pointing at `!{!"instr_prof_hash_mismatch"}` (lost). Check the hot functions of a changed file
  that way, whatever the log says.
- **A callee can be part of its caller's branch count.** The compiler folds small functions, and every static
  function with exactly one caller, into the caller before it counts branches. `overflowAlloc` is such a
  function (one copy per allocation call); giving it a second caller took it out of all four callers, and their
  control flow no longer matched the profile. A change next to hot code goes into a function with several
  callers (which was never folded in), or stays in a straight line.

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
