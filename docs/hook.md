# The hook (RPCS3 for PS4 v02.33+)

A command port into the running emulator: TCP 9520 on the console, one text command per line,
every reply ends with a line holding only `.`. Modelled on Dolphin for PS4's JIT Lab hook.

On when `/data/rpcs3/hook.txt` exists at start, or with Miscellaneous > `PS4 Hook: true` in
`config.yml`. Off by default: anyone on the network could drive the emulator through it.

Client: `tools/ps4hook.py` (Python 3, Windows or WSL). Console address: `--ip` or `PS4_IP`.

```
python tools/ps4hook.py --ip 192.168.0.90 status         # latest perf / rsx / submit / audio lines
python tools/ps4hook.py threads                           # every thread's CPU time in the last 5 s report
python tools/ps4hook.py top rsx                           # where the RSX thread's time goes, by function
python tools/ps4hook.py jit main_thread 30                # the recompiled PPU functions the main thread runs most
python tools/ps4hook.py gaps 30                           # what limits the game, and where that thread's time goes
python tools/ps4hook.py bench 30                          # averages: fps, speed, per-thread busy, RSX per-frame work
python tools/ps4hook.py ab all 30 2                       # every PS4 optimization on vs off, 2 rounds of 30 s phases
python tools/ps4hook.py ab async-present 30 2             # one optimization on vs off
python tools/ps4hook.py press cross                       # controller input (on top of the player's)
python tools/ps4hook.py                                   # interactive; "help" lists the commands
```

## Commands (on the console)

| Command | What |
| --- | --- |
| `info` | version, build (`plain`, `profile-guided`, `instrumented`: v02.92+, [pgo.md](pgo.md)), game, console (`PS4 Pro, Boost Mode on (CPU 2.08 GHz)`: model, Boost Mode, measured CPU clock), profiler, optimizations |
| `status` | the latest `perf:`, `rsx:`, `rsx work:`, `submits:`, `gpu waits:`, `audio:`, `sync:` lines |
| `threads` | every thread at 1% CPU or more in the latest 5 s report |
| `watch [s]`, `trace [n]`, `mark <text>` | trace lines as they come / the last ones / a marker |
| `profiler on\|off` | the sampler (each sampled thread ~500 times a second: RSX, offloader, every PPU and SPU thread, cellAudio) |
| `samples [thread] [n]` | the latest samples by kind: `e` RPCS3 code (ELF address), `j` recompiled code (PPU/SPU function), `s` system library |
| `jit [thread] [n]` | the recompiled PPU/SPU functions each thread ran most |
| `ppu`, `spu` | the emulated threads: state, address |
| `gpu` | GPU busy share and where queue submissions spend their time, since the last ask |
| `audio` | cellAudio counters (late game audio blocks, silence mixed, buffer fill) and the PS4 audio output's |
| `opt [<name>\|all on\|off]` | the PS4 optimizations; `all off` = the upstream code paths (also Home menu > Settings > Advanced > PS4 Optimizations) |
| `cfg <path> [= <value>]`, `cfg-save` | any setting by its config.yml path (Audio settings take effect at once); write config.yml |
| `press`, `hold`, `release`, `stick`, `pad`, `screenshot`, `boot`, `boot-direct`, `quit`, `wait` | as in remote.txt |
| `boot-exe twin\|main\|<executable> <path>` | as `boot-direct`, in the package's second executable (`/app0/eboot-twin.bin`: the same source built another way), the first, or a path (v02.92+): two builds compared on one install, [pgo.md](pgo.md) |
| `pgo-dump [name]`, `pgo-reset` | the instrumented build only (v02.91): write the counts to `/data/rpcs3/pgo/<name>.profraw` / set them to zero |
| `boost-tip` | the PS4 Pro Boost Mode tip, now, on any console (to look at it; v02.35+) |
| `prio <name> <n>` | running threads whose name starts with `<name>` (`_` = space) to priority n: 256 highest .. 767 lowest (v02.37+). Measured on v02.60 (hang.log): the PPU, SPU, RSX and offloader threads run at 700 (the system's application priority, not 650), RSX Recorder 650, audio/input 600, RSX Flip 450. Never put the SPU threads above the PPU threads: Tekken 6's SPURS kernels then starve the main thread (fight 38 -> 29 fps at 650, 6 fps at 640) |
| `sched fifo\|rr\|spu\|test` | the scheduling policy of the running threads, live (v02.73+; new threads follow): FIFO (the PS4's default: a thread keeps its core until it blocks or a higher priority comes), round robin for every thread (threads of one priority take turns), round robin for the emulated SPU threads only; `test` measures how long a round robin slice is (two threads on one core, 2 s per policy, `sched test:` lines in the trace; at the game list). At start: SPU threads round robin from v02.74 (`/data/rpcs3/sched-fifo.txt`: FIFO, `sched-rr.txt`: all round robin) |
| `precise-sleep on\|off` | the running game's short usleeps on the high-resolution timer or the kernel's 1 ms tick, live (v02.44+; at start: `/data/rpcs3/precise-sleep-<title ID>`) |
| `rsx-skip <first> <last>`, `rsx-skip off` | leave those draws (numbered from 0 in each frame) out of every frame: `rsx-skip 0 99999` = the frame rate with no RSX draw work at all, i.e. the most any RSX speed-up can give |
| `stacks [name\|all] [n]` | host stacks of the threads whose name starts with `<name>` (`_` = space), n rounds 100 ms apart (v02.42+): which code a thread the profiler doesn't sample is in. Frames are relative to `.text`: name them with the build's ELF (`ps4hook.Symbols`) |
| `probe [s] [us] [all]` | what the RSX thread, the PPU threads and the SPU threads do at the same moments, sampled on the console at a high priority every ~us (default 10 s, 1000 us, jittered; `all` = every PPU thread, else the ones a frame may wait on) -> `/data/rpcs3/probe.txt`; read it with `tools/probe.py` (v02.59+). From v02.60 it also logs every PPU thread lv2 wakes: who woke it and from which object |
| `peek <addr> [bytes]` | guest memory as big-endian words (default 256 bytes), e.g. the code a thread waits in (v02.60+). Before v02.71 never on video memory (0xC0000000-0xCFFFFFFF): pages the RSX caches have locked kill the app |
| `peek-spu <id> <addr> [bytes]` | an SPU thread's local storage as big-endian words (id as `spu` prints it; v02.66+): the code an SPU loops in. `peek` cannot show it, local storage is not readable guest memory |
| `heap` | every heap now (v02.67+): bytes in use, the largest block the main heap and each overflow heap can still give (found by trying), the thread arenas and compiler arenas carved out of the main heap, the largest free direct block; v02.68 adds what the idle compiler arenas can give |
| `repeat on\|off` | draw-stream repeat statistics, an "rsx repeat:" line every 5 s while on (v02.62+): per draw, whether its register writes, its vertex and index data and its fragment program's code are the same as the same draw of the frame before. Costs fps while on (it hashes all vertex data on the RSX thread) |

PS4 optimization switches added in v02.37 (`opt <name> on|off`, `ab <name>`): `fifo-fast-read` (a
packet's first argument read with its header when it is in the same IO page and before a PUT value
already read) and `fifo-lean-loop` (a packet's registers without the per-register frame-capture and
flattener checks). Tekken 6 sends ~95 packets a draw, most of them one register each.

v02.38: `audio-stretch-wait` - with time stretching on and Disable Sampling Skip off (PS4 defaults v14),
cellAudio waits up to 8 periods (43 ms) for the game's sound instead of 2, and takes a port for quiet
for 16 periods instead of 340 ms. Games whose sound engine runs with their frame loop (Tekken 6: only
55-60% of the periods had game audio at 36 fps, the rest played as silence) now sound slower when the
game is slow, not broken up. The `audio:` line's "blocks" is the periods mixed with game audio (1875 per
10 s is real time). Home menu > Settings > Video: Frame Skip, frames drawn / skipped (fewer frames
drawn = less RSX work; the game still runs every frame).

v02.40: `audio-smooth-stretch` (time stretching's speed from a 250 ms average, 5% steps) and an adaptive
"Only When RSX Is Behind" frame skip (one frame skipped after every N drawn, N = 8 down to 1, chosen
from the RSX thread's load every 16 frames).

v02.41: `vk-threaded-record` - Vulkan commands are recorded on a worker thread, `RSX Recorder`, instead of
the RSX thread (Mesa's vk_cmd_queue copies each vkCmd* call; the worker replays them into RADV). Read once
when the device is created: switch it with `/data/rpcs3/no-vk-threaded-record.txt` and a restart, not
live. The `vk record:` line (in `status`): calls queued, segments, submits that waited for the worker
and how long, calls made directly (commands the queue can't copy), errors. Measured on a base PS4,
Tekken 6 menu scene (~580 draws): 46.5 -> 51.0 fps, RSX thread draw time 2.0 -> 0.5 ms a frame, the
recorder ~17% of a core; Practice fight (~763 draws) 44 fps.

v02.42: `fifo-fast-path` - plain RSX method packets are read straight from FIFO memory in one tight loop
(handlers get the FIFO state they expect). Tekken 6 menu scene (~600 draws, base PS4): 50.6 -> 51.5 fps
(+1.6%, both rounds); the FIFO's share of the RSX thread 16.6% -> 14.2%. The RSX Recorder takes 512 calls
per segment (was 128). The "(unnamed)" thread at ~13% in `threads` while profiling was the profiler's own
sampler (named "Profiler" from v02.43).

v02.43: `submit-no-dma-sync` - the RSX thread no longer waits for the offloader to finish everything queued
(including the previous queue submit) before closing a command buffer; the submit is queued behind the
offloader's copies anyway. `submit-done-throttle` - sceGnmSubmitDone at most every 12 ms instead of after
every submit: `gpu` now shows sceGnmSubmitCommandBuffers and sceGnmSubmitDone apart (v02.42: the pair took
0.5 ms a submit in the menu, 1.3 ms in a fight, while the GPU was 17-21% busy).

Measured on a base PS4 (v02.42, Tekken 6): the menu is limited by the PPU main thread (86% busy; frame
skip took the RSX thread 91% -> 87% and the frame rate stayed 51); a heavy Practice fight (937 draws,
37.7 fps) by the chain of PPU main thread (69%, waiting on event queues and conditions), SPU jobs (6
kernels ~55% each) and the RSX thread (92%): frame skip, Max SPURS Threads 4/5/6 and a higher priority for
the RSX and main threads changed nothing measurable. All threads together use ~583% of the 7 cores.

v02.44: precise sleeps (`precise-sleep-<title ID>`) are decided by a timer check at priority 256 (median
of 21): with a game started together with the app the check ran while the game loaded (200 us -> ~5.7 ms)
and precise sleeps were never used. Per-game PPU -O2: `ppu-o2-<title ID>.txt`.

Tekken 6 on a base PS4 (v02.44, all measured live on .90):

| Scene | Normal | No RSX draw work (`rsx-skip 0 99999`) | Then limited by |
| --- | --- | --- | --- |
| Main menu, OFFLINE MODE (~600 draws) | 51-52 fps (RSX 91%, PPU main 85%) | 55.8 fps | PPU main thread 88% |
| Practice fight, neon rooftop (~770 draws) | 42.5 fps (RSX 94%, PPU main 69%) | 50.6 fps (half the draws skipped: 49.3) | PPU main 77% + SPU 350% |

No change from: precise sleeps (menu +1%, fight 0; the main thread polls with usleep(100) ~190/s and the
NU::Draw thread ~670/s, but the frame doesn't wait on those polls), PPU -O2 (main thread 87% -> 83.5%,
same fps), spu-opt (same SPU load), frame skip, Max SPURS Threads 4/5/6, priority 620 for the RSX and main
threads, Disable Vertex Cache, submit-no-dma-sync, submit-done-throttle. sceGnmSubmitCommandBuffers takes
~444 us per call (same at the 4-draw title screen) on the offloader. The most an RSX speed-up can give
Tekken 6 on a base PS4 is +8% in the menu and +19% in fights; past that the PPU/SPU side limits.

v02.45/46: `fifo-thread on|off` (hook/remote; `/data/rpcs3/fifo-thread.txt` at game start; off by default) - the
RSX thread split in two: an "RSX FIFO" thread reads the command stream (packets, jumps/calls/returns, PUT, IO
addresses, semaphore acquires) into a 4 MiB ring and the RSX thread runs the methods from it, publishing GET
itself; a "fifo thread:" line every 5 s. It renders correctly (v02.46; v02.45 stopped at the first wrap of the
game's command ring), but on a base PS4 it is slower: Tekken 6 menu 47.1 vs 47.9 fps, Practice fight (~850
draws) 33.8 vs 34.8 fps. The RSX thread does less (93% -> 87%), but its draw work gets ~5% slower per frame and
the new thread takes ~33% of a core: with ~6 of the 7 cores busy, the extra thread and the ring passing between
cores cost more than the FIFO decoding it removes. Kept as an experiment, off.

v02.47: an "rsx draw:" line every 5 s (also in `status`) - the Vulkan draw path's ms per frame in parts. Tekken 6
menu (base PS4): vertex upload 2.38, texture lookups 1.78, pipeline analysis 1.41, program 1.35 ms a frame.
The profile (inclusive): draws ~60% of the RSX thread, the FIFO fast path's own loop ~14%.

v02.48: `fifo-reg-table` - the FIFO fast path reads one byte per register (handler bit, state-signal class: 16
KiB) instead of the 128 KiB handler and 64 KiB signal tables; `fp-memo-fast` - the fragment program memo tries
the entry used last first and compares only its instruction slots (Tekken 6 patches constants before nearly
every draw); the RSX Recorder's allocator takes a short path for the common case. Measured live on .90 (3 rounds
of 25 s per switch): menu (~611 draws, PPU-limited) `fp-memo-fast` +1.4% fps (50.0 -> 50.7, RSX time per draw
-1.2%), `fifo-reg-table` no change; Practice fight (city stage, ~884 draws, RSX thread 96%: RSX-bound) 38.8 fps,
`fp-memo-fast` +0.2% (RSX per draw -0.3%), `fifo-reg-table` +0.2% (-0.7%). In that fight 163 of 818 fragment
program changes a frame missed the memo and 270 program lookups a frame needed a search.

v02.49: `vp-memo-fast` - the vertex program the memo finds is not copied again when it is the current one;
`fp-memo-big` - the fragment program memo has 1024 entries instead of 256; a new fragment memo entry is made in
one pass. New lines in `status` (every 5 s): "rsx memo:" (program changes known / the current one, fragment
misses by kind, texture memo outcomes and invalidations) and "rsx fifo:" (fast path calls and packets, what
stopped each call, packets left to the normal path). Measured live on .90: menu `fp-memo-big` RSX time per draw
-1.5% (fps flat: PPU-limited), `vp-memo-fast` -0.5% (+0.3% fps); Practice fight on Lightning Storm (stage select:
one step right of random; ~855 draws, 37.8 fps) `fp-memo-big` +0.8% fps (-1.9% per draw), `vp-memo-fast` +0.6%
(-0.6%). The new lines showed: fragment memo misses 51 -> 0 a frame in the menu (7 in the fight); 85% of vertex
program changes are the current program again; the 128-slot texture memo missed 162 (menu) / 238 (fight) lookups a
frame on slots another texture had taken; the FIFO fast path runs ~38K (menu) / 56K (fight) packets a frame of ~1.4
registers each, and the normal path still ~2500 / 4500, mostly after fast-path stops at its 64-packet limit (each
followed by one normal packet) and at PUT (16 normal packets when nothing was done).

v02.50/51: `fifo-fast-resume` - after the fast path the normal path takes nothing when it stopped at its packet
limit, the arguments left of a packet as before, otherwise only the command it stopped at; `texture-memo-big` - 1024
texture memo slots instead of 128. `allocs on|off`, `allocs [n]` (v02.51): the RSX thread's heap allocations per
second and the call sites with the most (addresses relative to .text; scratchpad `allocsyms.py` names them).
Measured (v02.51, .90): menu `fifo-fast-resume` RSX time per draw -1.1% (normal-path packets 2493 -> 1380 a frame),
`texture-memo-big` no change (its misses became "stale": textures used once between two invalidations); fight on
Lightning Storm (38.2 fps, RSX thread ~89%) `fifo-fast-resume` +0.2% fps (-0.4% per draw), `texture-memo-big` +0.1%
(-0.4%). `allocs` in the menu: 10,800 RSX-thread allocations a second, ~7,000 of them offloader jobs (each vertex copy
handed to the RSX Offloader allocated a queue node, freed by the offloader into the RSX thread's heap arena).

v02.52: `offload-ring` - offloader jobs through a ring of 1024 preallocated slots instead of the allocating queue;
`fifo-fast-put` - the FIFO fast path reads PUT again itself at the last PUT it read (it stopped there ~1400 times a
frame in the menu, each time handing a command to the normal path); `texture-memo-keep` - the texture memo is no
longer forgotten when samplers are marked dirty with the texture cache unchanged (the frame's end): a remembered
texture is used only while the cache's update tag is unchanged, and everything that could make it wrong (new
sections, invalidations including memory drawn to as a render target, flushes, blits) moves that tag. Measured
(.90): RSX-thread allocations 10,800 -> 3,900 a second (`allocs`); menu `offload-ring` RSX time per draw -1.1%
(vertex upload -0.25 ms a frame), `fifo-fast-put` -0.3% (+0.4% fps; PUT re-reads found more only ~40 times a frame:
the rest of the normal path's packets are the RSX thread catching up with the game), `texture-memo-keep` -0.2% (the
texture cache's tag moves at least once a frame anyway); fight `offload-ring` +0.5% fps (median 37.6 vs 37.5, -0.6%
per draw, vertex upload -0.22 ms; a first 3-round run read -1.1% from two outlier windows while the fight's draw
count drifted from ~845 to ~895 - the A/B needs 4+ rounds there).

v02.53: `vp-write-range` - a transform program write away from the current vertex program's instructions no longer
marks it changed (Tekken 6 writes into transform program memory before nearly every draw; ~440 of ~520 vertex
program "changes" a frame in the menu were the current program, each a whole-program compare, a memo lookup and a
reload of all transform constants); `program-memo-states` - up to 4 compiled programs remembered per ucode, one per
state it was used with: a draw whose state differs from the last one finds its program without searching the
program cache. "rsx memo:" counts those finds. Measured (.90): `program-memo-states` works - program-cache
searches 90 -> 6 a frame (menu), 189 -> 15 (fight); menu RSX time per draw -1.3% (program -0.13 ms a frame), fight
program -0.18 ms a frame but fps within noise (median 37.0 vs 37.2, 4 rounds). `vp-write-range` changed nothing:
the vertex program "changes" were not writes beside the program but the same program loaded again, which an
upstream bug marked as changed (next).

v02.54: `vp-upload-compare` - transform program uploads (nv4097.cpp set_transform_program): the fast check read
two FIFO words as one big-endian u64 (word0 << 32 | word1) and compared it with the same two words stored swapped,
read as a native u64 (word1 << 32 | word0) - equal only when both words were, so nearly every upload of an unchanged
program marked the vertex program changed and the full compare never ran. The halves are swapped before comparing.
Measured (.90): vertex program changes 514 -> 77 a frame (menu), ~782 -> 132 (fight); menu RSX time per draw -1.6%
(analysis -0.20, vertex constants -0.18 ms a frame; fps flat, PPU-limited); fight on Lightning Storm +0.9% fps
(median 38.4 vs 38.0, 4 rounds), -2.5% per draw (analysis -0.29, vertex constants -0.30 ms a frame).

Where the draw-path round (v02.47-54) left Tekken 6 on a base PS4: menu draw path 10.9 -> 9.4 ms a frame, RSX time
per draw 29.8 -> 28.3 us, fps ~51 (unchanged: the PPU main thread, ~86%, limits it; no RSX draw work at all gave
55.8); Lightning Storm fight draw path 15.2 -> 13.4 ms a frame, RSX time per draw 28.3 -> 26.8 us, fps 37.8 -> 38.5,
with ~6 of the 7 cores busy (six SPURS kernels ~60% each, PPU main ~66%, RSX ~88%). Each further draw-path change
now buys ~0.5-1.5% of RSX time and fractions of a percent of fps.

SPU side (v02.54 profile, Lightning Storm fight): each SPURS kernel thread is ~44% blocked (a channel read: waiting for
work, no CPU), ~49% in the game's recompiled SPU code (the same ~10 functions on all six: real job work, not polling)
and ~8% in RPCS3 (DMA transfers 2.3%, vm::writer_lock 2%, memcpy). LLVM compiles for the Jaguar (btver2). The PPU main
thread is blocked ~37% of the time: event queues, conditions, timed waits, and 8% of its waits in vm::passive_lock -
stopped by a vm::writer_lock. Without TSX, an SPU PUTLLC (atomic 128-byte store) that changes several 16-byte parts
takes vm::writer_lock, which stops every running PPU thread and spins until all have.

v02.55: "spu:" line (status): PUTLLC per second by how it was done (data unchanged, SPURS area, one 16-byte part,
several parts under the writer lock or the light path, failed) and vm::writer_lock per second by SPU/RSX/PPU/other
with the time to get it. `spu-putllc-light` (off by default: `opt spu-putllc-light on`) - with reservations not
accurate, several changed parts are written under the reservation's lock and the SPU's range lock instead of the
writer lock (a PPU plain store to the line in that moment is not excluded, as already with one changed part).
Measured (.90): Tekken 6 does ~22,000 PUTLLC a second; 2,900 (menu) / 5,600 (fight) a second took the writer lock,
~5 us each to get - every one a stop of all running PPU threads. With `spu-putllc-light` those are 0 and the failure
rate is unchanged (~300 a second); fight on Lightning Storm +1.1% fps (39.32 vs 38.90, median 39.4 vs 38.8, 4
rounds), menu +2.0% (52.26 vs 51.22, median 52.0 vs 51.4) - the first change to move the menu, which the PPU main
thread paces. Stable through ~9 minutes of live switching in both scenes.

v02.56: `spu-putllc-light` on by default (`opt spu-putllc-light off` for the upstream writer lock).

v02.57: `texture-memo-range` - the texture memo keeps a remembered texture across texture cache changes elsewhere in
memory. The texture cache now logs each change with the memory it touched (a section's protection or dirty flag
changing, its image made, swapped in place or released, its range set, and every update of the cache's tag, now with
the range it covers); a remembered lookup - which found its section at the texture's own address - is used again when
no change since touched that address range, instead of only while nothing at all changed. "rsx memo:" adds the
lookups kept that way ("across changes elsewhere") and the texture cache's changes per frame ("of all memory" = a
change logged without a range, which forgets everything). Measured (.90): Tekken 6 changes the texture cache ~22
times a frame, never for all memory; stale lookups 151 -> 9 a frame (menu), 184 -> 10 (fight); the texture lookups
part 1.94 -> 1.61 ms a frame (menu), 2.71 -> 2.24 ms (fight); RSX time per draw -1.4% in the menu (fps flat: the
PPU main thread paces it) and -1.7% in the Lightning Storm fight, +0.4% fps there (median 38.2 vs 38.0, 5 rounds).
The switch takes the last free bit of the 32-bit switch mask.

v02.58: a second word of optimization switches (`opt` lists and switches them like the others). `texture-memo-full` -
with a texture's lookup remembered, its whole setup is remembered too: the descriptor with its format and view (also
the format-cast view made when the fragment program reads the unit without bx2) and its sampler, which the memo holds
with a reference of its own. A draw binding the texture again takes all of it from memory instead of working out the
sampler's parameters and looking the sampler up in the sampler cache. "rsx memo:" counts those ("with their whole
setup"). Measured (.90): nearly every remembered texture now comes with its whole setup (365 of 365 a frame in the
menu, 600 of 626 in the fight); the texture part of the draw path 1.62 -> 1.20 ms a frame (menu), 2.30 -> 1.69 ms
(fight); RSX time per draw -2.0% in the menu (fps flat, PPU-paced) and -2.5% in the Lightning Storm fight, +0.5% fps
there (38.58 vs 38.37, median 38.6 vs 38.4, 5 rounds). With v02.57 the fight's texture part went 2.71 -> 1.69 ms a
frame (-1 ms), but its fps only ~+1%: the RSX thread is ~86% busy there and the frame waits on the PPU/SPU side for
much of the rest, so RSX-thread savings now turn into fps at a fraction of their size.

v02.59: `probe` - the RSX, PPU and SPU threads sampled together on the console (`tools/probe.py` prints each thread's
states, what the main thread does while the RSX thread waits and the other way round, the SPU threads running, and
the average frame from the RSX thread's flip). The RSX thread's waits are marked where they happen
(`ps4/ps4_rsx_wait.h`: semaphores, GPU fences, the RSX Recorder, the offloader). v02.60: the probe also logs every
PPU thread lv2 wakes (who woke it, from which object), the FIFO's PUT and read position, and `peek` reads guest memory.

What the Tekken 6 fight waits on (base PS4, Lightning Storm, ~38.5 fps = 26 ms a frame, all measured live):

- No RSX draw work at all (`rsx-skip 0 99999`) only reaches 42.2 fps; skipping 10/25/50% of the draws gives
  +1.0/+2.8/+5.4%. RSX-thread savings turn into fps at ~20%.
- The paused fight (same ~880 draws, no game logic) runs 43 fps with the RSX thread 95% busy; the live fight does the
  same ~22 ms of RSX work a frame in 26 ms.
- The frame, from the RSX thread's flip: the draw-request thread (NU::Draw::RequestManager) turns the frame into
  RSX commands in the first ~8 ms; the RSX thread draws until ~22 ms and then waits for the next frame; the main
  thread polls a SPURS event flag (a 16-bit mask, `usleep(100)` between tries, code at 0x2167b8) at 6-12 ms, runs,
  and from ~19 ms waits on an event queue. A SPURS kernel (SPU) sends that event ~25 ms after the flip; 0.13 ms later
  the main thread signals the draw-request thread (the condition both share), and the next flip follows ~1 ms after
  the SPU event. The frame is paced by the SPU jobs, not by the RSX or the PPU.
- The SPU threads ran at Tekken's custom config's limit (Max SPURS Threads 4) most of the time: exactly 4 running in
  72% of the samples. Live A/B (cfg, 4 rounds): 6 threads vs 4 +3.4% fps (38.77 vs 37.48, medians 38.8 vs 37.8);
  5 vs 6 +0.6% (noise). The game settings' "3 and 6 measured slower" was measured at v02.38, when the RSX thread
  was 97% busy - the limit has moved since.
- Precise sleeps (`precise-sleep on`) change nothing in the fight (39.35 vs 39.41 fps): the polls aren't what's late.
- SPU threads above the PPU threads are a trap: `prio SPU 650` (meant as "unchanged") put the SPURS kernels above the
  main and RSX threads (700) and the fight fell to ~29 fps; 640 nearly stopped it (6 fps, the perf monitor at 700 starved
  for minutes). Back at 700 it recovered at once.
- With Max SPURS Threads 5 (Tekken's config since then): the SPU event comes ~22.9 ms after the flip (was ~25.2), 5
  kernels run half the time, and the RSX thread is the limit again (busy 94.6%, 25.4 ms a frame - it now shares the
  7 cores with one more SPU thread). `rsx-skip` with 5 threads: 10/25/50% of the draws skipped +2.6/+5.3/+14%, all
  +20% (45.5 fps) - RSX savings pay about twice what they did with 4 threads.
- Where SPU job time goes (profiler, 6 kernels averaged; ~33% of their samples idle or held back by the thread limit):
  88% of the busy time is the game's recompiled SPU code (the hottest function, LS 0x04ff0, alone ~14%; the top
  three ~29%), ~9% RPCS3's DMA (do_dma_transfer 3.4% of all samples, list transfers 1.0, memcpy 0.9, MFC commands
  0.7), ~1.4% recompiled helpers. The SPURS kernels' idle back-off (SPUThread.cpp, `wait_for(200)`) never runs here:
  it counts SPU code being compiled (`g_spu_work_count`), not busy SPUs.
- SPU Block Size Giga vs Mega (Tekken's config, each from a fresh `boot-direct`, same fight, 60 s): 39.35 vs 39.45 fps -
  no gain. Giga's SPU kernels used ~4% less CPU a frame, but with 5 SPURS threads the fight is RSX-limited, so it
  doesn't show; Mega kept (RPCS3 calls Giga the riskier setting). Profiler on then off: 39.16 vs 39.45 (no lasting cost).
- Absolute fps differs between sessions by up to ~4% (37.8-38.7 in some sessions, 39.1-39.5 in others); how the app was
  started doesn't matter (a home-screen start measured the same way: 39.2, remote `boot-direct` restarts 39.1-39.45).
  Compare settings within one session (live A/B), or over several boots each.

v02.61: `vertex-offload-small` (on) - vertex data copies from 256 bytes on go to the RSX offloader thread (upstream only
over 3584 bytes). Measured (.90, Max SPURS Threads 5): vertex upload part -0.17 ms a frame in the menu and -0.20 ms in
the Lightning Storm fight, RSX time per draw -0.5% / -0.6%, fps flat (menu 50.9, fight 39.51 vs 39.48, 5 rounds). The
copies weren't most of the vertex upload part: what remains (~3.1 ms a frame in the fight) is the per-draw work around
them.

Tekken Tag Tournament 2 (BLUS31002, practice fight, .90, v02.61): Max SPURS Threads 5 vs 4 -3.3% fps (37.06 vs 38.34,
medians 37.0 vs 38.4, 5 rounds) - its fight is paced by the PPU main thread (81% busy, RSX thread 55%), so an extra SPU
thread only takes CPU from it. TTT2 keeps 4; the cap has to be tuned per game.

v02.62: `repeat` - how much of the draw stream repeats from frame to frame (Tekken 6, .90). Menu (580 draws): the same
as the same draw of the frame before - commands 28%, vertex+index data 43%, fragment code 71%, all three 23%. Lightning
Storm fight (850 draws): commands 17%, data 24%, fragment code 59%, all three 7% (8% anywhere in the frame before; 0.3 of
5.8 MiB of vertex data a frame). The game changes nearly every draw every frame: a cache that replays translated draws
has nothing to work with.

The same session's survey of the fight (v02.62, Max SPURS Threads 5, 39.4 fps):

- GPU 19% busy at the PS3's 1280x720. Resolution Scale 150 (1920x1080 inside, 1:1 on a 1080p TV; custom config, needs
  a game restart): 38.95 vs 39.37 fps (within session drift), GPU 27%, video memory 181 -> 219 MiB, picture clearly
  sharper, no glitches seen. sceGnmSubmitCommandBuffers (offloader thread, 2 a frame) 1.08 -> 2.56 ms a call.
- Threads (busy %): rsx 86, main 68, six SPURS kernels ~61 each, NU::Draw 28, RSX Offloader 22 (memcpy 8.5%, submits
  ~7%), RSX Recorder 13 (radv 11%), Pad Thread 7, cellAudio 5, bnus 4: ~590% of 700%.
- cellAudio: most of its work was SoundTouch's anti-alias FIR (FIRFilter::evaluateFilterMulti - RPCS3 builds SoundTouch
  with USE_MULTICH_ALWAYS, so stereo takes the generic loop). RPCS3 only changes the tempo, never the rate: the filter
  passes everything. v02.63: `audio-no-aa-filter` (on) turns it off.
- Pad Thread: 7% of a core at priority 600 (above the emulation), polling every 1 ms ("Input/Output/Pad handler sleep
  (microseconds)"; v02.63's `cfg` can address that section).
- The build is -O3 -march=btver2 without LTO; the heap and guest memory use 2 MiB pages where aligned, JIT code lives
  in system flexible memory in small pages.

v02.63 measured (.90, Tekken 6 fight, Resolution Scale 150, Max SPURS Threads 5; live A/Bs, 20 s a side):

- `audio-no-aa-filter`: cellAudio thread 5.0% -> 3.1% of a core, fps 39.75 -> 40.05 (+0.8%, 4 rounds); the "audio:"
  counters unchanged (1573-1607 blocks per 10 s, 0 late blocks).
- Controller polling (`cfg Input/Output/Pad handler sleep (microseconds) = N`): 1000 -> 2000 us +1.5% fps (5 rounds),
  1000 -> 4000 us +2.7% (4 rounds, every adjacent pair of rounds in favour), 4000 vs 2000 +0.3% (noise). Pad Thread 6.8%
  -> 5.0% -> 2.7% of a core. Left at 1000: the cost is not the polling itself but its heap use - every poll builds a
  24-entry std::unordered_map and frees it (~60 heap calls through the locked main heap; `stacks Pad_Thread 30` with
  the sleep at 0: 22 of 30 samples in malloc/free). The Pad Thread had no private heap arena: the port hands out 20,
  and Tekken 6's boot took them all before the game's threads existed (RSX.W1-7 pipeline compilers, RSX Worker 1-6,
  the RSX and audio threads, the main thread; the SPURS kernels got the six the RSX Workers gave back).
  v02.64: a private arena for the Pad Thread, 24 arenas.

v02.64 measured: the Pad Thread got its arena (and all six SPURS kernels one), but still used 7.0% of a core at 1 ms
polling (2 ms: 4.8%, fps +0.5 to +1.4%): the cost is not contention for the main heap's lock but each heap call
itself, ~1 us in this port (a blocking mutex around every mspace call, the heap check and the leak sampler's lookup
on every free). v02.65: the pad handler keeps its button map between polls (`ps4_kept_button_values`), so a poll makes
no heap call.

v02.65 measured: Pad Thread 7.0% -> 5.0% of a core at 1 ms polling (2 ms: 3.1%); what remains is Sony's scePadReadState
(21 of 30 `stacks` samples in the system library). Polling every 2 ms is still ~0.5-1.5% faster in the fight (40.93 vs
40.08 fps, 5 rounds; the same sign in every A/B since v02.63) - a setting, left at 1 ms. Buttons and sticks checked
through the remote input (the same code path as a real pad's values).

## Devil May Cry 4: an SPU thread that only analysed itself (found on v02.65, fixed in v02.66)

The first game of the survey of the other games. Its `_Multistream SPU` thread sat at 99% of a core, and from
76 s after the start the game had no sound (`audio: 0 blocks` in every report; `snddrv_ms_update_thread`
asleep). `stacks SPU[0x0000400] 30`: all 30 samples inside `spu_recompiler_base::analyse`. RPCS3.log: the same
three `SPU block is a loop` lines every 4.8 ms from that thread - 208 analyses a second, 81 KB of log a
second (96 MB after 20 minutes).

Cause: the port's own shuffle-mask speculation (v02.08, SPUHLE.cpp). A program's LQR-loaded SHUFB masks are
recorded at first run, compiled in as constants from the next boot on, and checked at the program's entry.
Two faults met:

- The rule that picked the loads took any LQR into a register that *some* SHUFB of the program used as its
  mask. MultiStream's program at 0x45c0 reads a state variable (0x2aba0) fifteen times into registers it
  later reuses for generated masks, and its bytes happened to look like a mask. It was recorded on one boot
  and compiled in on the next, where it had another value.
- The fallback for exactly that case never worked. It analysed the program again and left to the
  dispatcher, which ran the same build once more (the dispatcher's table and patched branches still pointed
  at it), whose check failed again. Tekken 6 had hit the same loop in v02.30 ("analyse() never returned";
  worked around then by not taking all-zero values).

v02.66:

- A failed check hands over to a build of the program without masks: `ps4_spu_spec_fail` builds it once from
  the program's own code (as the boot's precompilation does) and returns it, and the old build jumps to it
  from its entry every time it is still reached. `/data/rpcs3/spu-spec-failtest.txt` makes every check fail,
  to try the hand-over with any game (trace: `SPU spec: ... built again without them from its own code`).
- A load counts only if the value it loads reaches a SHUFB as the mask along the program's own code (both
  ways at conditional branches, past calls only in $80-$127), and never one the program stores to by
  address. Checked against the cached programs with the real function compiled on the PC
  (`scripts/spu-spec-test.py`): Tekken 6 keeps 489 of 541 loads in 51 programs (the dropped ones: a
  pointer-and-sizes record in 0x10830/0x10920 that was compiled in until now, values no mask rule had
  accepted, and masks picked by SELB before use), Devil May Cry 4 131 of 170 (0x45c0 keeps its two real
  masks, loses the variable).
- Records start anew in `ps4-spu-spec2.dat`: the first start of each game after the update runs without
  compiled-in masks and records them; from the second start on they are in. Compare SPU speed only from
  the second start.
- Hook `peek-spu`.

Read from the user's own Devil May Cry 4 session (status lines only; base PS4, v02.65, levels of mission 2):
22-39 fps with ~300 draws a frame, 60 in menus. The PPU main thread limits it: 82-89% busy, `Job Thread`
30-36%, RSX thread 49-59%, the SPURS kernel 15-20%, all threads together ~300% of 700%. 120 light stack
samples of the main thread: ~75% in recompiled game code (two hot areas), 12% asleep in `sys_timer_usleep`,
4% in `sys_event_queue_receive`, 2% in `ppu_ldarx`. `Accurate SPU Reservations` is on for this game (the
default; Tekken's settings turn it off): every changed SPU atomic store takes the lock that stops the PPU
threads - 3,500-5,000 a second in levels, 11,000 in a 39 fps scene, 100,000-215,000 in menus and at the
title (its one SPURS kernel runs three GETLLAR/PUTLLC pairs per scheduling pass, ~50,000 passes a second
when idle). Not yet measured properly: the one live A/B ran while the user was playing (38-40 fps either
way, scene not fixed), so it says nothing.

## Devil May Cry 4, continued: the heap, and why the mask fallback never worked (v02.67, v02.68)

v02.66 crashed 20 s into Mission 2's opening cutscene: `heaps full: overflow heap 1 ... 512 MiB`, 8 ms later `no direct
memory to spare for another overflow heap`, then `malloc(50008) failed` in the main thread's log call. v02.67 added the
means to see why (the overflow and failure lines name the thread, the request and its caller and say what every heap can
still give; a failed allocation also prints the live allocation sites; `logStack` covers the whole text, not its first
16 MiB; hook `heap`). What it showed on the same path:

- No memory hog. The 1 GiB main heap can give no block larger than 4 MiB from the game's first screen on, 4 KiB in the
  level, at 574-634 MiB "in use": the 24 thread arenas (10 MiB each) and the 7 compiler arenas (32 MiB each, idle once the
  boot's SPU compile is done) are carved out of it. Overflow heaps were mapped for a 235 KB request of the video decoder
  and a 26 KB one of the RSX thread and held 20 MiB.
- So in the crash the main thread's own 50 KB request mapped overflow heap 1 and that new heap could not serve it.
  dlmalloc's `create_mspace_with_base` ignores a failed lock creation, after which every allocation from the mspace fails
  silently; whether that is what happened is not proven (the run with diagnostics got a working 384 MiB heap).

v02.68: a request the main heap can't serve goes to an idle compiler arena before an overflow heap is mapped; a new
overflow heap or arena must pass a first allocation (its lock is tested and made again, a heap that still fails is given
back); the first overflow heap is 256 MiB (the 512 left the game ~200 MiB of direct memory).

The forced-failure test (`/data/rpcs3/spu-spec-failtest.txt`, v02.67) showed the v02.66 hand-over fail for every program:
`could NOT be built again`. Cause: an SPU thread's recompiler (`spu->jit`) is the quick one, `spu_fast`, and its
`compile()` returns the function a program already has - the LLVM builds are made by the background `SPUW.` workers. That
is also why the old fallback only ever analysed. v02.68 builds the plain version with an LLVM recompiler made for it.

Measured on v02.67 (base PS4):

- `Accurate SPU Reservations` off vs on in the paused level (100,000 SPU writer locks a second): main thread 28.5% vs
  28.6% busy, the SPURS kernel 73.5% both. Not a lever; the status line's "each stops every running PPU thread"
  overstates what a writer lock costs them.
- Mission 2 plaza, ~240-300 draws: 46-50 fps, main thread 79-80% busy and the limit. Its profile is flat: 46% recompiled
  game code with no function above 0.7%, 28% waiting, ~5% emulation (`ppu_lwarx`, `ppu_stwcx`, event queues).
- Audio: with the masks compiled in the `_Multistream SPU` thread keeps real time in menus (1875 blocks per 10 s) but
  not in levels (1623-1627; cellAudio slows the sound to 0.80x). The thread is 99% busy with real work: 85.7% recompiled
  SPU code (0x000f8 14.5%, 0x091e0 13.0%, 0x004f0 11.1%, 0x07b48 8.6%), `do_dma_transfer` 11.8%.

Prince of Persia: The Forgotten Sands (first start: ~10 minutes of PPU compiling) has the same `_Multistream SPU` thread
at 99%, and at its logos the RSX thread is 90% busy doing nothing: `probe` shows 94% of each frame in `wait semaphore
label 67` - `semaphore_acquire` spins there (no UMWAIT/MWAITX on this CPU). `/data/rpcs3/rsx-idle-sleep.txt` only covers
the FIFO-empty wait.

## v02.68 verified, and what the frame of Devil May Cry 4 waits on (v02.69)

v02.68 on the base PS4:

- Forced-failure test (`spu-spec-failtest.txt`): six programs `built again without them from its own code` in 3.5 s, the
  game ran on with sound (1819 audio blocks per 10 s). The hand-over works.
- Devil May Cry 4 through the mission load and cutscene that crashed v02.66: no overflow heap at all (`heap`: main heap
  can give 0-4 KiB, `idle compiler arenas: 7, the largest block one can give 16384 KiB`), 612 MiB of direct memory left
  free instead of 232.

`probe 8 1000 all` in that cutscene (40 fps, 558 draws): the RSX thread is busy 82% of the frame, and the main thread
is asleep for 24% of it in `sys_timer_usleep(30 us)` from three places, each sleep ~0.8 ms long - the kernel wakes
sleepers on its 1 ms tick. `precise-sleep on` (the high-resolution timer, until now only for games with a
`precise-sleep-<title ID>` file), live A/B on a still scene (a tutorial pop-up over the level, 320 draws) with the
frame cap lifted (`cfg Video/Vblank Rate = 240`, back to 60 afterwards): 62.3 -> 68 fps, +9%; at the cap the scene
reaches its 60 instead of 59.3. The audio update thread sleeps in `usleep(520)` the same way.

v02.69 (switches in the PS4 Optimizations table, all on):

- `precise-sleep`: for every game; `/data/rpcs3/precise-sleep-off-<title ID>` leaves one out. Tekken 6 was neutral
  with it (+0.2% in a fight on v02.59, +1% in the menu), Tekken Tag Tournament 2 has used it since v01.54. (v01.52 had
  found no gain in Devil May Cry 4: the RSX thread was several times slower then, and the waits were long anyway.)
- `rsx-wait-sleep`: the RSX thread's FIFO-empty wait sleeps 100 us at a time after 200 us for everyone (it was
  `/data/rpcs3/rsx-idle-sleep.txt`, present on the test console since v01.87), and so does `semaphore_acquire` - the
  wait Prince of Persia: The Forgotten Sands sits in for 94% of each frame at 90% CPU. Tekken 6's fight has no
  semaphore waits (`probe`: busy 94.6%, FIFO empty 4.2%, offloader 1.2%).
- `spu-inbox-wait`: MultiStream's SPU thread is 99% busy also when the game is silent because its main loop polls the
  inbound mailbox count (`rchcnt $3, RdInMbox; ceqi $2, $3, 1; brz $2, <the rchcnt>`; 11% of the thread's samples in a
  Devil May Cry 4 level, 47% at Prince of Persia's logos). The analyser's channel-loop pattern gives up on it
  (`Channel pattern breakage [51c cause=53] (read_pc=0x510)`); the LLVM recompiler now recognises the two plain shapes
  of such a loop itself and compiles the `rchcnt` as a wait for a message. Decided when a program is compiled.

v02.69 measured on the base PS4 (live A/B through `opt <name> off|on`, 12 s phases, 3-4 rounds):

| Scene | `precise-sleep` on vs off | `rsx-wait-sleep` on vs off |
|---|---|---|
| Devil May Cry 4, still pop-up scene, cap lifted (316 draws) | 68.4 vs 60.8 fps, **+12.4%** | 68.6 vs 69.0 (noise) |
| Tekken 6 main menu (~580 draws) | 50.9 vs 50.0, +1.9% | 51.7 vs 51.6; RSX thread 85% vs 93% busy |
| Tekken 6 practice fight (~840-900 draws) | 42.2 vs 41.9, +0.7% | 42.7 vs 42.7 |

- Devil May Cry 4's capped scenes now hold 60.0 (59.3 on v02.68); the fight in Tekken 6 ran 41.5-42.7 fps this session.
- `spu-inbox-wait`: `_Multistream SPU` 99% -> 84% busy at Devil May Cry 4's first screen and 86-89% in the level (the
  rest is real mixing), 99% -> 51% at Prince of Persia's logos; audio stays at real time (1875-1876 blocks per 10 s).
- `rsx-wait-sleep` on Prince of Persia's logos: RSX thread 90% -> 17% busy with the same 94.8% of each frame spent
  waiting for label 67; all threads together 149% (was ~425% with the first-run SPU compile, ~300% without).
- Prince of Persia's own threads (`TaskThread1/2`, `WorkerThread`, `Dare::StreamUpdater`) sleep 30-98% of a frame in
  usleeps under 2 ms: another game the precise sleeps are for.

Sound running ahead of the picture in Devil May Cry 4's cutscenes (reported on v02.69) is not from these builds: the
console's `patch_config.yml` has "Game speed 90% (with real-time speed)" on next to "Real-time game speed", so the game
runs at 0.90x by design while streamed audio plays at 1.0x. With only the real-time patch the cutscene clock follows real
time and stays with the sound.
The 90% patch was switched off on the test console after that (2026-11-28, `Enabled: false` in `patch_config.yml`).

## The other games on v02.69, and two that did not start (v02.70)

An automatic pass over the games on the test console (boot, wait for the compile threads, screenshot, `status`,
`threads`, `heap`, `probe 6 1000 all`; first screens and intro movies only):

| Game | State on v02.69 | Notes |
|---|---|---|
| Tekken Tag Tournament 2 | title, at its cap | heap 985 MiB in use |
| Sonic the Hedgehog | intro movie 60 fps | heap 1098 MiB in use (overflow heaps), 306 MiB of direct memory left |
| Prince of Persia: The Forgotten Sands | logos 30 fps | all threads together 149% (see above) |
| Dante's Inferno | intro movie 60 fps | two `Job Manager` SPU threads 93-95% busy; `Presentation` polls with `usleep(30)`: 5,000 precise sleeps a second, 41% of a core |
| Grand Theft Auto IV (1.00, disc) | dies 60 ms into `cellGcmInit` | `Dead FIFO commands queue state` |
| inFamous | never starts | `nothing running yet` |

Neither failure is from v02.69: Grand Theft Auto IV dies the same way with every PS4 optimization off
(`opt all off` sent right after the start).

**Grand Theft Auto IV 1.00.** The game calls an unnamed cellGcmSys function, 0xB70B4AD3: `_cellGcmInitBody` with a
fifth argument (`_cellGcmInitBody` itself is `li r7, 1` in front of the same body). The game passes
`(context, 0x100000, 0, NULL, 0)`. With the fifth argument 0, libgcm (read out of the running game with `peek`,
0x1aa0000 + 0x70c, 0x9a8, 0xcc0):

- ORs 0x10 into the system mode it gives `sys_rsx_context_allocate` (0x210 instead of 0x200),
- takes the address `sys_rsx_memory_allocate` returned - local memory, 0xC0000000 - as the command buffer's address
  instead of an IO address, and maps no IO for it (no `sys_rsx_context_iomap`),
- writes its first commands there (`begin` 0xC0001000), sets GET = PUT = 0x1000 (`sys_rsx_context_attribute` 0x001) and
  waits for the RSX to reach its reference command.

So FIFO positions are offsets into local memory. RPCS3 looks every FIFO position up in the IO table, found nothing
mapped at IO offset 0x1000 (`FIFO error: possible desync event (last cmd = 0xffffffff)`, 21 times in 63 ms) and gave up.
The game maps its whole 179 MiB heap at IO offset 0 right after `cellGcmInit`, so the two address spaces cannot be
merged. Upstream has the same failure (RPCS3 issues 14194 and 14888: version 1.00 does not boot, "needs the game
update"). v02.70: with system mode bit 0x10 the FIFO code translates positions through a table of local memory
(`fifo_local_iomap`, `fifo_iomap()` in RSXContext.h; `rsx: command buffer in video memory` in the boot trace).

**inFamous.** Its disc carries packages to install (`Found PKGDIR`). `Emulator::Load` asks the main thread to install
them and waits (`BlockingCallFromMainThread`) - and on the PS4 `Load` runs on the main thread, from the main thread's
own queue: the call it waited for was queued behind itself. v02.70: a call the main thread waits for runs at once (as
RPCS3's Qt front end does); the boot trace says `installing the game's package ...`. The screen stands still while
the package installs.

v02.70 on the base PS4, Grand Theft Auto IV 1.00:

- `rsx: command buffer in video memory (system mode 0x210)` in the boot trace, no FIFO error: `cellGcmInit` returns, the
  game maps its heap at IO offset 0 (`sys_rsx_context_iomap(io=0x0, ea=0x30000000, size=0xb300000)`), sets its display
  buffers (1280x720 at local 0x400000 and 0x784000) and tiles, and runs.
- Its own mandatory install ran to the end: the `Installer` thread copied 125 files, 3339 MiB, from the disc to
  `/data/rpcs3/dev_hdd0/game/BLUS30127/USRDIR` in ~2.5 minutes (30 fps, 276 draws a frame meanwhile), then it went on
  loading (174 draws a frame, 0.4-7 fps, heap 865 MiB with one overflow heap).
- The picture was black all the way (screenshots with brightness 0.0; a screenshot is the image the flip takes from the
  display buffer). **Cause: "Relaxed ZCULL Sync: true"**, which RPCS3's config database sets for this game (found by
  giving the game a custom config - that replaces the database's settings - with one setting at a time: Write Color
  Buffers, Multithreaded RSX, Shader Precision Low, MSAA Disabled, Asynchronous Texture Streaming, SPU XFloat Accurate,
  Sleep Timers As Host and Accurate ZCULL stats false each left the picture alone; changing settings with `cfg` in the
  running game told nothing, the choice is made when the renderer starts).
  With that setting and no `VK_EXT_conditional_rendering` (the PS4's GPU) conditional rendering is emulated in the vertex
  shader: every vertex program reads a predicate word and throws its vertex away when it is 0. With no conditional
  rendering in force the word bound is "CR + 4" of `m_cond_render_buffer`, all ones - but that buffer was only made when
  a game first used conditional rendering. Until then `load_program_env` bound a scratch buffer and read 4 bytes past
  what it had asked for: zeros here, so every draw was thrown away. God of War ran "without showing the game" for the
  same reason (v01.28; why the PS4 defaults have the setting off). The database turns it on for 272 games.
  v02.71: the buffer is made when the renderer starts.
- What the frame really was came from an RSX capture (`capture`, then `tools/rrcdump.py`): 276 draws, all inline vertex
  arrays (Tekken 6 has none) into an A8B8G8R8 surface shown as X8B8G8R8 - three full-screen artwork quads, a dimming
  quad and ~270 text glyphs, with valid textures (DXT1/DXT5 in local memory), fragment programs in a ring at local
  0x300000-0x400000 and the orthographic matrix at vertex constants 256-259. Nothing wrong in what the game sent.
  A capture pauses the emulation ("Press and hold the START button to resume"): `hold start`, 2 s, `release`.
- With default settings the game shows its install screen, the loading artwork, "Starting a new game..." and reaches the
  opening cutscene (533 draws a frame), slowly: ~5 minutes of loading and under 1 fps in the cutscene's first seconds,
  with the freeze watch firing (`the perf monitor has not finished a round for 25 s`). hang.log: the six SPU threads
  (five SPURS kernels and one more) at priority 700, two of them in `vm::writer_lock` under `spu_thread::do_putllc`
  (PUTLLC ~20,000/s, 8,300 of them with the writer lock that stops every PPU thread), two SPU compiler threads, and the
  game's main, render, audio and path threads: more runnable threads than cores under FIFO scheduling. The busy
  percentages of `threads` are not to be trusted in such a phase (7180% for one SPU thread: the monitor's own round was
  late). Open: `sched-rr.txt` and Max SPURS Threads for this game.
- **It installed its 3.3 GB again at every start.** After copying a file the game calls `sys_fs_utime` with the disc
  file's time and compares sizes and times at the next start. `fs::utime` ended in a C library call the PS4's kernel does
  not have (ENOSYS) and reported success. v02.71: libkernel's `utimes`, found with `sceKernelDlsym(0x2001, "utimes")`
  (a plain call reaches the C library's function of that name); `file times: libkernel utimes found` in the boot trace.

**`peek` on video memory killed the app (v02.70).** `peek 0xC0400000` - the display buffer - was a fault in the hook's
thread: the RSX caches lock the pages of render targets in the normal mapping of guest memory, and only emulated threads
get such a fault resolved. v02.71: `peek` reads through the second mapping (`vm::g_sudo_addr`), which is never protected
(what it shows there may be older than what the GPU holds).

v02.70, the rest:

- inFamous: `installing the game's package .../PKGDIR/PKG00/INSTALL.PKG (7 MiB) before it starts`, `installed` 0.33 s
  later (its digital manual, NPUO70223), then the first PPU compile (~7 minutes) and the title screen ("Press the Start
  Button" over the city) - with ~10,200 draws a frame at 1-2.4 fps while the SPU compilers were still at work, and the
  same stalls as above. Not yet measured after the compile.
- Devil May Cry 4 with the 90% speed patch switched off in `patch_config.yml`: `PAT: Applied patch` only for "Real-time
  game speed"; first screen at 60 fps.
- The hook client's `cmd` sends a command again when the connection drops before the reply: `boot-direct` booted twice
  (harmless; the test scripts now send it over a plain socket).

v02.71 on the console:

- File dates: `file times: libkernel utimes found (0x0)`, Grand Theft Auto IV's installed files carry their 2007-2008
  dates and the second start goes straight to the logos (no install screen).
- **Relaxed ZCULL Sync still gave no picture** - with the database's settings and with a custom config holding nothing
  but that setting. What is known: the logged vertex programs have the predicate test (`if (cr_predicate_value == 0)`
  on `layout(std430, set=0, binding=4) readonly restrict buffer EXT_Conditional_Rendering`); the captured frame has
  `SET_RENDER_ENABLE` = always and no report commands, so no conditional rendering is in force and the word bound is the
  "all ones" one; the driver's write scan (`RADV_PS4_SCAN=1` in `mesa-env.txt`) saw the fill submitted and not disabled.
  The word still reads 0 in the shader. Which part fails - the GPU-side 4-byte fill (`vkCmdFillBuffer`, a `DMA_DATA`
  with immediate data) or the 4-byte binding at offset 4 - is not found out. The PS4's driver cannot offer
  `VK_EXT_conditional_rendering` itself: the command processor hangs on `SET_PREDICATION`.
- v02.72 (in v02.73; v02.72 was never installed): each draw's parameters say whether the draw is under conditional
  rendering (`draw_parameters_t.reserved`, a field nothing wrote), and the vertex program looks at the predicate word
  only then - a draw outside conditional rendering no longer depends on that word. The "not in force" word now comes
  from a buffer the CPU wrote. `/data/rpcs3/cr-mode.txt` (one digit, read when the renderer starts) picks another way,
  to find the failing part on a console: `1` as upstream (word always read, the GPU-filled one), `2` always read, the
  CPU-written word at offset 0, `3` the same at offset 4, `0` no emulation (a draw under conditional rendering is drawn
  while its test is pending). Trace: `vulkan: Relaxed ZCULL Sync - conditional rendering is emulated in the vertex
  shader (mode 4)` and, once, `vulkan: the game draws under conditional rendering (...)`.

## Threads that never get a core: FIFO scheduling (found on v02.71, tools in v02.73)

The PS4 gives an app's threads the FIFO policy at priority 700: a thread keeps its core until it blocks or a thread
of a higher priority wants it. RPCS3's code assumes an operating system that takes the core away now and then: it has
waits that only spin (`vm::writer_lock` waits with `utils::pause()` until every PPU thread has acknowledged,
`rsx::dma_manager::sync()` until the offloader has caught up), and games bring their own (SPURS kernels polling for
work, PPU threads polling with short sleeps).

**Grand Theft Auto IV's loading, FIFO (v02.71).** From 240 s on: no frame, no queue submit, and no perf line for 20
minutes. Seven threads held the seven cores (four or five SPURS kernels "running", the streaming and audio PPU
threads); every other thread at 700 that had ever waited for anything stayed without a core - the perf monitor sat in
its 5 s sleep (`freeze: the perf monitor has not finished a round for 25 s (stuck in step 0)`), the freeze watch's
remedy (the SPU threads at the lowest priority for 10 s) let it finish two rounds, then it was gone again. **Not even
a restart worked**: `boot-direct` wrote `launch.txt` and called `sceSystemServiceLoadExec`, and for three and a half
minutes nothing happened (the hook's thread sits in that call, so the hook was gone too). `prio SPU 750` through
`/data/rpcs3/remote.txt` (the file remote's thread runs at 600) freed the cores and the app restarted at once.

**The same with round robin** (`sched-rr.txt`, the database's settings, first run with them: the SPU cache compiled
with seven workers at 80-90% while the logos ran at 30 fps): the loading screen at 22 fps for 80 s, the opening
cutscene from 296 s at 7-10 fps (440-1400 draws a frame), in the game 3.4-4 fps (2500 draws). A perf line every 5 s
throughout.

**What else costs there** (live A/Bs under round robin, `cfg` in the running game, 20 s a side, three rounds each;
the cutscene moves on, so the draw counts are given):

| setting | as the game ran | other value | result |
|---|---|---|---|
| Multithreaded RSX | true (RPCS3's config database, for this game) | false (the PS4 default) | 7.72 -> **10.21 fps** (563 / 602 draws): +32% |
| Accurate SPU Reservations | true (RPCS3's default) | false | 44,000-66,000 -> **0 writer locks a second**; 3.40 -> 3.77 fps at 2500 draws (+11%), 6.73 -> 8.34 in the cutscene (1035 / 829 draws) |
| RSX FIFO Fetch Accuracy | Atomic (RPCS3's default) | Fast | 9.12 -> 8.75 fps (594 / 636 draws): nothing |

- Multithreaded RSX: with it on, the RSX thread's profile was 59.2% `rsx::dma_manager::sync()` and 11.0%
  `VKGSRender::on_semaphore_acquire_wait()`, called from `texture_read_semaphore_release` - it spins until the
  offloader thread has run, and that thread has to get a core first. The PS4 defaults have had it off since v01.28
  (God of War); the database switches it back on for the games it lists.
- Accurate SPU Reservations: with it on, every SPU atomic store that changes data takes `vm::writer_lock`, which stops
  every running PPU thread (60,000-95,000 PUTLLC a second here, 4-5 us to get each lock). The port's lighter paths
  (`spu-putllc-light`) only run with it off.
- RSX FIFO Fetch Accuracy: the port's FIFO fast path only runs with Fast. Here it took 7,769 of ~34,000 packets a
  frame and stopped at a new PUT 4,511 times a frame - the game feeds the FIFO in small pieces.
- In the game the RSX thread is at 48%; SPURS kernels 2 and 3 are at 86-91%, 74% of that the game's own SPU code, and
  the game's render thread waits 89% of the time: its SPU jobs set the pace.

Of the games on the console only Tekken 6 has its own config with Accurate SPU Reservations false and RSX FIFO Fetch
Accuracy Fast (and Max SPURS Threads 5); every other game runs RPCS3's defaults for both.

**v02.73**: `sched fifo|rr|spu|test` (above), the perf monitor at priority 600 (above the emulation, so the numbers
keep coming), and `boot` / `boot-direct` / `quit` put the emulated SPU and PPU threads at the lowest priority first
(`threads: N SPU and N PPU threads at the lowest priority (a restart or shutdown follows)`). The default policy is
still FIFO. `tools/liveab.py <ip> <seconds> <rounds> "<command A>" "<command B>"` is the A/B used above.

Open: whether round robin - for all threads or for the SPU threads only - costs anything in games that run well under
FIFO (Tekken 6's fights have eight busy threads on seven cores), how long a slice is (`sched test`), and the three
settings above as defaults (the user's decision).

v02.73 on the console (base PS4):

- **Relaxed ZCULL Sync gives a picture**: Grand Theft Auto IV with the database's settings shows its logos and loading
  art (`conditional rendering is emulated in the vertex shader (mode 4)`). The other `cr-mode.txt` modes were not run.
- **A round robin slice is about 4 ms** (`sched test` at the game list: two threads on one core ran 240 turns each in
  2 s, 4.1 ms on average, 16 ms the longest). Under FIFO one of the two kept the core for 1.6-1.9 s.
- **Grand Theft Auto IV's loading under FIFO stands still again** (0 frames/s from about 240 s; six SPU threads and
  the audio PPU thread at 85-98%), and the perf monitor at 600 keeps reporting through it. `sched spu` in that state:
  20 frames/s in the same report, 30 in the next, then the loading screen at 21 and the cutscene.
- **What the modes cost where FIFO runs well** (Tekken 6, `tools/liveab.py`, 15 s a side, three rounds):

| scene | FIFO | round robin, all threads | round robin, SPU threads only |
|---|---|---|---|
| Offline Mode menu (~600 draws) | 52.3 / 52.0 fps | 50.5 (-3.4%) | 52.1 (the same) |
| Practice fight (~730 draws) | 41.7 / 41.4 fps | 39.6 (-5.1%) | **42.8 (+3.2%)** |

  Every single phase agrees (fight: 41.4-41.8 FIFO, 39.2-40.0 all, 42.7-42.9 SPU only). In Grand Theft Auto IV's
  loading and cutscene the two round robin modes were not told apart (the scene moves on: 8.45 against 7.55 fps at
  460 draws).
- `quit` in the Tekken 6 fight: `threads: 8 SPU and 27 PPU threads at the lowest priority (a restart or shutdown
  follows)`, and the app was back at the game list. A restart out of a standstill itself was not tried.

**v02.74**: round robin for the emulated SPU threads is the default (the user's decision after the numbers above).
`/data/rpcs3/sched-fifo.txt` starts with FIFO for every thread, `sched-rr.txt` with round robin for every thread;
`sched fifo|rr|spu` still switches live. The start of the trace says which:
`threads: the main thread has scheduling policy 1 ... | the emulated SPU threads round robin (the default)`.

**v02.75** (the user's decision): two of the three settings as defaults.

- Accurate SPU Reservations off, once, in the global config (`defaults v15: Accurate SPU Reservations off`, marker
  `/data/rpcs3/.defaults-v15`). A game that needs it gets it back in its custom config. Run so far only in Tekken 6
  and Grand Theft Auto IV.
- The config database's `Multithreaded RSX: true` (168 games) is left out on the PS4: `config database: applying the
  recommended settings for <ID> (its Multithreaded RSX: true left out: slower on the PS4)`. The global setting (off)
  decides; a custom config can still switch it on.

RSX FIFO Fetch Accuracy stays Atomic by default (no gain measured outside Tekken 6's own config).

v02.75 on the console (base PS4): `defaults v15: Accurate SPU Reservations off` and, for Grand Theft Auto IV,
`config database: applying the recommended settings for BLUS30127 (its Multithreaded RSX: true left out: slower on
the PS4)`. Grand Theft Auto IV against v02.74, same run (boot, 8 minutes, nothing pressed):

| part | v02.74 | v02.75 |
|---|---|---|
| loading screen (153 draws) | 20.6-21.8 fps | 23.8-24.8 fps (+14%) |
| cutscene, 440-490 draws | 7.8-9.0 | 8.0-9.2 (the same) |
| cutscene, ~1000 draws | 6.6-7.0 | 7.8-8.2 |
| SPU writer locks a second | 35,000-49,000 | 0 (`several parts: writer lock 0, light 5910`) |

The cutscene's start came 10 s earlier (306 s against 316 s). Tekken 6 (its own config, so nothing changed for it):
the Practice fight at ~1000 draws runs 37.7-39.3 fps, as on v02.74.

The recompiled PPU modules are built for the PS4's CPU: `PPU: LLVM: Loaded module ... -btver2.obj` in RPCS3.log
(LLVM's name for the Jaguar, MOVBE included; `Use LLVM CPU` is empty, the host is detected).

v02.74 on the console (base PS4): the trace's first lines say `the emulated SPU threads round robin (the default)`.
Grand Theft Auto IV with the database's settings and nothing else set: logos at 30 fps, the loading screen at 21
(236-306 s), the cutscene from 316 s at 7-9 fps (445-1059 draws); a perf report every 5 s, no freeze line, picture
there. Tekken 6, a Practice fight on a heavier stage than before (~1000 draws): 39.0 fps with the default against
37.5 after `sched fifo` (15 s a side, three rounds, every phase agrees: 38.9-39.2 against 36.8-38.0; +4%).

## Which PS4 (v02.35+)

RPCS3 identifies the console the way Crema and the recomp ports do: `sceKernelHasNeoMode` (a PS4 Pro),
`sceKernelIsNeoMode` (the Pro's own mode, only the `-neo` test package) and the CPU clock measured
with a chain of dependent adds (2.13 GHz Boost Mode measures ~2.08; 1.6 GHz measures ~1.59). A Pro
measured at 1.9 GHz or more has Boost Mode on. Boost Mode is the PS4's own setting (Settings >
System > Boost Mode), which an app can't change.

Shown in the Big Picture header (top right, with the version), the home menu (above the clock), the
performance overlay (Medium and High detail), RPCS3.log's header (`Console: ...`), boot-trace.log
(`console: ... - measured N MHz`) and `info`. A Pro with Boost Mode off gets a tip at the start of
Big Picture mode until the user answers No to "Show this at start next time?" (Miscellaneous >
`PS4 Pro Boost Mode Tip`; home menu: Settings > Advanced, on a Pro only).

## Performance overlay CPU lines (v02.36+)

RPCS3's overlay reads CPU use from other threads' CPU clocks and `times()`, which the PS4 doesn't
have (it showed 0.0%). On the PS4 the CPU Utilization lines come from the same 5 s per-thread report
as `threads`: PPU = every `PPU[...]` thread, SPU = every `SPU[...]` thread, RSX = `rsx::thread`,
Total = every thread at 1% or more, each as a share of the 7 cores (100% = all busy), as on a PC.
The thread count (High detail) is the app's live threads. The numbers change every 5 s.

`samples`/`jit`/`top` need the profiler on (`profiler on`, then a few seconds). Recompiled code is
named only when the hook was on from the start (it records every function the recompilers announce).
RPCS3's own code is named by `ps4hook.py` with `~/rpcs3-build/oelf/v<version>.elf`.

**Open, v02.75: a crash on `quit` out of Tekken 6's Practice fight** (once; the same `quit` went through on v02.73
and v02.74). RPCS3.log: `The game did not react to the exit request in time. Terminating manually...`, `All CPU
threads have been stopped`, and 270 ms later `Segfault reading location 0` at elf 0xf1aa8d =
`radv_amdgpu_cs_finalize` <- `radv_amdgpu_cs_grow` <- `radv_CmdDraw` (a draw while the emulation is being torn
down). Not reproduced, cause not found; whether the threads' demotion before `quit` (v02.73) plays a part is open.

## Survey of the games on the console (v02.75, base PS4, 2026-11-29)

Automatic: each game booted, six minutes, Start and Cross pressed in turn from 80 s on, a sample every 10 s (frame
rate, draws a frame, GPU busy, SPU writer locks, the busiest threads). Blind presses reach a game's menus at best -
only Sonic the Hedgehog got into the game itself. Scratch script: survey75.py.

| game | where it got | frames/s | draws | GPU | what is busy | limit |
|---|---|---|---|---|---|---|
| Sonic the Hedgehog (BLUS30008) | in the game (town, pause menu) | 28 | 1065 | 33% | rsx::thread 92%, main 27-66% | the RSX thread |
| Tekken Tag Tournament 2 | attract fights and menus | 35-41 in a fight (112-459 draws), 50-54 in the menu (352) | | 16-20% | main thread 80%, five SPURS kernels 61-63%, rsx 5x% | the game's main thread |
| Dante's Inferno | the story text screens | 60 | 260 | 25% | four `ears_job` SPU threads 81%, rsx 73% | none there (full speed) |
| inFamous | black screen with the title's scene behind it | 2.2-3.8 | 10,200 | 3-5% | main thread 67-76%, six SPURS kernels 50% (73-80% at the heaviest) | not found: neither the RSX thread nor the GPU is full |
| Devil May Cry 4 | logos, title (60 fps, 2-3 draws); at 190 s the process started again and compiled PPU modules to the end | | | | | not reached |
| Metal Gear Solid 4 | "NOW LOADING", PPU modules compiling all six minutes; `vm: reserved 768 MiB` again and again | 38 | 22 -> 4 | 2% | `MGS4_MAIN` SPU 99%, seven compile workers | not reached |
| Prince of Persia: The Forgotten Sands | "Corrupt Game Data" screen (the same on v02.69) | 30 | 10 | 8% | | does not start |
| Sonic's Ultimate Genesis Collection | **freezes 40 s after the start** (0 frames/s, 252 draws, black) | | | | | see below |

**Sonic's Ultimate Genesis Collection freezes with Accurate SPU Reservations off** - v02.75's new default.

Runs (base PS4, the game's own config = `Max LLVM Compile Threads: 3` only, nothing pressed unless said):

| build | setting | `spu-putllc-light` | result |
|---|---|---|---|
| v02.75 | off (default) | on | stands still about 30 s after the start, 4 runs of 4 (one with button presses) |
| v02.75 | off | off | frame rate gone at 30 s too; at 36 s `FATAL ... vm::writer_lock is being used without cpu_flag::wait set by the caller ... (PPU: cellSpursRemoveWorkload)`, app back at the game list |
| v02.75 | **on** (custom config) | - | plays: menus at 60 fps (6,067 SPU writer locks a second) |
| v02.76 | off | on | stands still, 2 runs of 2 |
| v02.76 | off | off | stands still, 2 runs of 2 |

So it is the setting, with the port's light store path or without it. **What v02.76 changed did not cure it** (see
below what it was), and the first write-up of this section, which blamed the light path, was wrong.

**The frozen state** (v02.76, hook `peek` / `peek-spu`; hang.log): the game's SPURS instance is at 0x30016e80, three
SPU threads (`CrCellSpursKernel0..2`), two workloads: 0 (only SPU 2 has a priority for it) and 1, a job chain
(`cellSpursCreateJobChainWithAttribute`; policy module 0x47a180, priorities {1, 1, 0, ...}: SPUs 0 and 1 only).

- `wklSignal1` = 0x4000: workload 1 is signalled. `spuIdling` = 07: all three SPUs idle, at pc 0x11a8 (the system
  service's wait for a change of the SPURS data). Nothing runs workload 1.
- `sysSrvMsgUpdateWorkload` = 0xfb, `sysSrvMessage` = 0xf8: SPUs 0 and 1 still owe the "update workload" message,
  but their message bits are gone - they will not look again. `wklStatus1[1]` = 04: only SPU 2 has taken workload 1 up.
- The kernel contexts (SPU local storage 0x100): SPUs 0 and 1 have `wklRunnable1` = 0x8000 (workload 0 only),
  SPU 2 0xc000 - but SPU 2's priority for workload 1 is 0.
- PPU side: `crTaskQueue` waits in `sys_semaphore_wait` (the job chain's shutdown, `wklF1[1].x28` = 2,
  `wklEvent1[1]` = 0x10), the main thread polls with `sys_timer_usleep`. MultiStream's audio workload keeps running
  (2,100 PUTLLC a second = 22 per audio period), so it is not a dead emulator - one workload is lost.

**What "Accurate SPU Reservations: false" is** (upstream code, not the port's):

- `cellSpurs.cpp`, the module's init function: `MFF_FORCED_HLE` instead of `MFF_PERFECT` for `cellSpursSetPriorities`,
  `AddWorkload`, `AddWorkloadWithAttribute`, `ShutdownWorkload`, `ReadyCountStore`, `SetPriority`, `TraceInitialize`,
  `WaitForWorkloadShutdown`, `RequestIdleSpu`, `RemoveWorkload`. A game that loads its own libsre (this one does:
  `ppu_loader: ** Exported module 'cellSpurs'` at 24.8 s) gets RPCS3's versions of these ten in the place of libsre's,
  the rest of libsre stays.
- `SPUThread.cpp`: a PUTLLC that writes back what was loaded succeeds without a look at the line; the SPURS data's two
  lines are stored without a compare; one changed 16-byte part is a compare-and-swap of that part; an idle SPURS
  kernel waits up to 200 ms for a notification. The recompiler takes every PUTLLC0 / PUTLLC16 pattern it finds
  (`SPUCommonRecompiler.cpp`), and a PUTLLC0 whose line changed still reports success (`SPULLVMRecompiler.cpp`).

Which of these loses the two SPUs' message is not found. RPCS3's own log was no help: `Log: cellSpurs: Trace` in the
game's custom config (it shows in "Used configuration") gave not one cellSpurs line.

**v02.76** (did not cure the freeze): the light path wrote only the changed 16-byte parts, by compare-and-swap, instead
of copying the line after one compare (a plain store in between was overwritten - a real hazard, not this bug); and
`cellSpursRemoveWorkload` sets `cpu_flag::wait` before `vm::reservation_op` (the FATAL above; that function only runs
with the setting off).

**v02.77**: the setting is on again (`defaults v16: Accurate SPU Reservations on again`, marker `.defaults-v16`), and
the speed is meant to come from the store itself: `spu-putllc-accurate` (switch bit 38, on). With the setting on,
every PUTLLC that changes data took `vm::writer_lock`, which stops every running PPU thread (44,000-66,000 a second in
Grand Theft Auto IV, 6,067 here). Now `ps4_putllc_parts()` (SPUThread.cpp) does it under the reservation's unique
lock and the thread's range lock: the line must be as loaded; each changed 16-byte part is swapped against the loaded
value; then the unchanged parts must still be as loaded (a plain store that came in meanwhile fails the store - a PPU
thread that wrote "there is work" and read "the SPU is not idle" must not get "idle" stored behind it); on a failure
the swapped parts go back, byte for byte where still as written. Unlike the writer lock, a PPU thread can read one
part of a store before the others are there. `opt spu-putllc-accurate off` = upstream's writer lock, live. The same
function now serves `spu-putllc-light` (setting off, several parts: Tekken 6's config). The `spu:` line counts these
stores under "one 16-byte part" and "light"; "writer lock" should read 0.

**v02.77 on the console** (base PS4; `defaults v16: Accurate SPU Reservations on again`, config.yml has `true`):

- **Sonic's Ultimate Genesis Collection plays** (its own config, the setting on by default): title screen, the
  Backbone logo, a Sonic 3 demo at 60 fps, three minutes without a stall. `spu:` PUTLLC 12,300 a second - one part
  5,019, several ("light") 1,015, failed 1,114 - and **0 writer locks**. `opt spu-putllc-accurate off` in the same
  scene: writer lock 6,092, failed 1,155 (the new path fails as often as upstream's, so it does not fail for nothing).
- **Devil May Cry 4** (setting on): title, then its demo at 60 fps (111-245 draws) for two minutes, 40.8 fps at 253
  draws; `spu:` 87,400 PUTLLC a second (one part 57,079), SPU writer locks 0, PPU 201. On v02.75 (setting off) the app
  was back at the game list 190 s after the start at this point - what the survey above took for "the process started
  again" was that. So v02.75's default broke two games of the ten.
- **Tekken Tag Tournament 2** (setting on): attract fights 36.8-44.2 fps (150-437 draws), menus 50.8-53.5 fps - as
  on v02.75. Writer locks 0.
- **Tekken 6, Practice fight** (~1000 draws; `tools/liveab.py`, 15 s a side, three rounds):

| config | `spu-putllc-accurate` | frames/s | SPU writer locks a second |
|---|---|---|---|
| a test copy of its config with the setting **on** | off (upstream) | 36.83, 37.53, 37.13 = 37.2 | 20,700 |
| the same | on | 38.23, 38.23, 38.43 = **38.3** (+3.0%) | 0 |
| its own config (setting off) | - (`spu-putllc-light` on) | 38.3 | 0 |
| its own config, `spu-putllc-light` off | - | 37.7 | 5,018 |

  With the new path the setting costs Tekken 6 nothing any more. (In this fight the draws a frame follow the frame
  rate - 975-990 at 38.3 fps, 1009-1029 at 37.2: the slower side draws more per frame, in every A/B so far.)
- **Grand Theft Auto IV**, the loading screen (153 draws, 70 s, eight reports each), separate boots:

| build | Multithreaded RSX | setting | store path | frames/s |
|---|---|---|---|---|
| v02.74 | on (database) | on | upstream writer lock | 20.6-21.8 |
| v02.77 | off | on | upstream (`opt spu-putllc-accurate off` at the start) | 22.0-23.2, average 22.5 |
| v02.77 | off | on | new | 23.2-23.9, average **23.5** (+4.4%) |
| v02.75 | off | off | - | 23.8-24.8, average 24.3 |

  The cutscene's first 50 s (441-468 draws): new path 8.6 8.4 8.6 8.6 8.0, upstream 8.4 8.4 8.6 8.4 7.2 - the same
  (a live A/B in the cutscene gave nothing: the shots change every 15 s). What is left with the new path on: **4,200-
  6,700 SPU writer locks a second, 5-8 us each** - not PUTLLC (its "writer lock" count is 0) but the unconditional
  store, PUTLLUC (`do_cell_atomic_128_store`), which takes the writer lock with the setting on.

**v02.78**: the unconditional store without the writer lock too, under the same switch: the reservation's lock (held
anyway) and the thread's range lock, then the copy - what RPCS3 does with the setting off. Nothing is compared in an
unconditional store; the writer lock only kept PPU threads from reading the line half written. The `spu:` line names
them (`PUTLLUC without the writer lock N/s`) and now counts the setting-on PUTLLC that writes back what was loaded
("data unchanged" / "failed").

**v02.78 on the console** (base PS4):

- Grand Theft Auto IV (boot, 8 minutes): **0 SPU writer locks** (v02.77: 4,200-6,700 a second); `PUTLLUC without the
  writer lock` 2,200-6,700 a second. The `spu:` line now adds up: PUTLLC 103,900 a second = data unchanged 31,400 +
  one part 62,400 + several 7,800 + failed 900.
- **No frame rate to show for it**: the loading screen 23.0-23.6 fps (v02.77: 23.2-23.9; v02.75 with the setting off:
  23.8-24.8), the cutscene 9.0 8.8 9.0 8.6 8.0 7.8 8.2 8.0 at 451-474 draws and 8.0 7.8 7.8 at 954-1024 (v02.75: 9.2
  9.0 8.8 8.0 8.0 8.2 8.2 and 8.4 8.2 7.8) - the same within what two boots differ by. The 4% on the loading screen
  between the setting on and off is somewhere else than in writer locks (not looked for).
- Sonic's Ultimate Genesis Collection: plays, 60 fps (PUTLLC 12,400 a second, no PUTLLUC). Devil May Cry 4: title,
  then its demo at 60 fps to the end of the run (PUTLLC 120,000 a second, 79,000 of them one part; failed 19). No
  `FATAL` / `stall` line in either. Tekken 6 was not run again (its config has the setting off; this change is in the
  setting-on branch).

Where it stands: with Accurate SPU Reservations on (RPCS3's default, the game's own libsre), no SPU store stops the
PPU threads any more; `opt spu-putllc-accurate off` brings upstream's writer lock back, live.

## inFamous: what its frame waits on (v02.78, base PS4, 2026-11-29)

BCUS98119 from its ISO, no custom config, so RPCS3's database settings: SPU Block Size Mega, **SPU XFloat Accuracy
Accurate**, Relaxed ZCULL Sync, Accurate ZCULL stats off, Asynchronous Texture Streaming, Sleep Timers Accuracy As
Host (and Multithreaded RSX, which the port leaves out).

**The picture is there** (the survey's "black screen" was a moment of loading): logos, the Bink intro (6-7 fps: one SPU
thread, `RADT5`, at 98%), loading at 30 fps, then the title scene - a street at night, "Press the Start Button" -
which stays one shot for minutes: 10,167-10,220 draws a frame, 173,000 FIFO commands in 96,400 packets, 9 MiB of
vertex data. A good benchmark: the frame rate there holds to 0.2 fps.

**5.5-6.0 frames/s, and every core in use**: rsx::thread 75%, main thread 72%, six SPU threads 68-73% each (five
SPURS kernels of one instance and one of a second), RSX Recorder 10%, sound 14% - 6.05 of the 7 cores.

What the frame is (`probe 10 1000 all`, `tools/probe.py`, and the PUT / GET columns of the probe file):

- The game writes its main command buffer once a frame - 4 KiB of CALLs into command lists elsewhere - and moves PUT
  **once**, about 31 ms after the last flip. The RSX thread then works 144 ms without a pause (10,195 draws, 14 us
  each with the FIFO) and is idle the other 17% of the frame.
- The main thread prepares the next frame meanwhile and waits twice for SPU jobs: with `sys_timer_usleep(1)` polls
  (23% of the frame, 174 a frame), and **spinning** in a loop at 0x41fbd0 (about 50% of the frame, 85 ms): it calls
  0x41cf98, which takes the smallest of seven 16-bit counters (one per job worker) of job list 3 and compares it with a
  target - "has every worker got that far" - with nothing in between. On a PS3 that loop has a hardware thread of its
  own; here it holds a core (the PPU threads are FIFO) that the SPU threads it waits for could use.
- The five job SPUs sit in the SPURS kernel's wait (pc 0x11a8) only 24-72 ms after the flip; the rest of the frame
  all six run jobs (`spu`: pcs all over 0x4000-0x14000; the code at one address changes from one look to the next -
  the job manager loads job modules as it goes). The profiler's hottest SPU address, 0x4778, is a run of `fm` / `fma`
  / `fnms` / `selb` / `shufb`: a polynomial, plain float work.
- `rsx-skip 0 99999` (no draw work at all): 5.3 fps against 4.6-5.7 in the same minutes (the test ran after the first
  shot, while the camera moved). **The RSX thread is not the limit; the SPU jobs are.**
- `prio PPU[0x1000000] 710` (the main thread below the others, a live A/B): worse, 4.37 against 4.94 fps with one
  report at 1.0 - the whole thread starved, not only its spin.

The SPU code (the game's SPU cache, 3,428 programs, 444,621 instructions; `tools/spumix.py`, and `tools/spudump.py`
for a running thread's local storage):
`lqd` 10.6%, `shufb` 9.0%, `ai` 6.2%, `stqd` 5.0%, `lqx` 4.9%, `rotqby` 3.9% - compiled C++ with scalar loads and
stores - and 7.6% floating point (`fm` 2.2%, `fma` 1.7%, `fa` 1.0%, `fnms` 0.7%, `fs` 0.6%).

**A custom config replaces the database's settings and the global ones**, it is not laid over them (RPCS3's way). A
test config with the one line `SPU XFloat Accuracy: Relaxed` ran the game with SPU Block Size Safe: another SPU cache
(`spu-safe-v1-tane.dat`), nothing precompiled, two `SPUW` threads compiling for the first minute of the title scene
(2.8-3.2 fps meanwhile). A test config has to carry every line of the database entry.

**The float mode** (custom configs with the database's lines and only that one changed; the title's first shot,
18 reports each; the config was deleted after):

| SPU XFloat Accuracy | frames/s | busiest threads | SPU cache compile at the start |
|---|---|---|---|
| Accurate (the database, as the game runs) | 5.5-6.0 | SPU 68-73%, RSX 75%, main 72% | about 200 s |
| Approximate (RPCS3's default) | 7.2 (7.16: 17 reports of 7.0-7.4, one of 6.0) | **RSX 93%**, main 73%, SPU 57% (the sixth 73%) | about 150 s |
| Relaxed | 7.2 (7.22) | RSX 93-94%, main 71%, SPU 54% | about 150 s |

The screenshots of the three are the same picture. With Approximate or Relaxed the RSX thread is the limit, and
without any draw work (`rsx-skip 0 99999`, Relaxed, live A/B) the game reaches **10.9 fps** (main thread 87%, SPU
75-84%): the most this scene can do on a base PS4 with a graphics thread that cost nothing.

Why Accurate costs so much here: every SPU float is kept as a double, four in a 256-bit vector (`f64[4]`), and the
PS4's CPU has AVX without AVX2 - 256-bit float instructions run as two halves, 256-bit integer instructions do not
exist. LLVM's model of the CPU (`llc-21 -mcpu=btver2`, `llvm-mca-21 -mcpu=btver2`, on the IR RPCS3 builds:
`tools/xfloat/upstream.ll`):

| piece | where | micro-operations | cycles (throughput) |
|---|---|---|---|
| `xfloat_in_double` (clamp to +-Smax, flush under Smin, cut to 24 bits) | after every float instruction | 12 | 8.0 |
| `xfloat_to_double` | a float instruction reads a value that is not a double yet | 31 | 15.5 |
| `double_to_xfloat` | a store, a shuffle, a logic instruction reads a double | 22 | 11.0 |
| `conv_xfloat_mask` | `selb` on doubles with a mask it cannot see through | 26 | 13.0 |

(A plain float multiply is one micro-operation.)

The RSX thread in the Approximate / Relaxed state (profiler, 6.6 fps while sampling): FIFO and methods 15.2%
(`run_FIFO_packet` 4.2%, `fetch_u32` 3.1%, `FIFO_control::read` 2.7%), vertex and draw 13.6%, shaders and programs
9.8%, textures and surfaces 9.2%, Vulkan backend 8.3%, copies 5.2% - no single function over 4.2%. Per frame: vertex
upload 27 ms, setup 36, textures 15 (774 lookups not remembered), draw 6.

**RSX FIFO Fetch Accuracy: Fast is slower here**: 6.85 against 7.32 fps with Atomic (live A/B, three rounds, each pair
the same way). The port's fast path only runs with Fast, and it gave up at every packet: 94,054 calls a frame for 240
packets, 94,048 of them "stopped at PUT" - "before the PUT value read" is never true in a command list reached by CALL.

**Every start compiles the game's SPU cache again** (RPCS3 keeps the SPU programs it met, not their machine code; the
`llvm/` object cache is for SPU Debug only): inFamous 150-200 s with seven workers, Tekken Tag Tournament 2 about 70 s,
Sonic the Hedgehog and Dante's Inferno 30 s, Devil May Cry 4 and the Genesis Collection 20 s.

**v02.79**:

- `spu-xfloat-lanes` (switch bit 39, on): the three conversions above built from the 32-bit halves of each double with
  128-bit instructions and one interleave, **the same bits** - 13, 14 and 10 micro-operations (6.5, 7.0 and 5.0
  cycles) instead of 31, 22 and 26 (`tools/xfloat/lanes.ll`). Compared with RPCS3's forms for every 32-bit input and
  8.9e10 doubles on a PC (`tools/xfloat/verify.cpp`): no difference. Read when a program is compiled, so a change counts from the next game start. The
  clamp after every float instruction stays as it is (six 256-bit float instructions; nothing shorter found).
- The SPU compiler no longer writes each program's listing and its LLVM IR as text unless SPU Debug is on (upstream
  printed both into a string for every program and threw it away; after a failed verification the IR is still logged).
- `fifo-fast-call` (bit 40, on): inside a subroutine the FIFO fast path stops only where the position is PUT (read
  once per call of the fast path), as the normal path does. Only matters with RSX FIFO Fetch Accuracy: Fast.
- `/data/rpcs3/db-xfloat-approximate.txt` (every game) or `db-xfloat-approximate-<title ID>.txt`: the database's `SPU
  XFloat Accuracy: Accurate` (63 of its 2,244 games) is left out and the global setting (Approximate) decides; the
  trace says `(its SPU XFloat Accuracy: Accurate left out: db-xfloat-approximate file)`. What each of the 63 games
  needs Accurate for is not known here. **2026-11-29, the user's decision: inFamous only** -
  `/data/rpcs3/db-xfloat-approximate-BCUS98119.txt` is on the base PS4 (.90; the Pro has no such file). Deleting it
  brings Accurate back.

Open, in the order of what they would give inFamous: the PPU spin loop that holds a core while the SPU threads it
waits for share the rest (a loop with no store and no system call whose registers are the same every round - it could
give its core away); the RSX thread per draw once the float mode is not the limit; the SPU machine code on disk, for
the minutes at every start; a fast path for the FIFO in Atomic mode.

**v02.79 on the console** (base PS4, 2026-11-29). The title's first shot again, the 5 s reports while it stood at
10,167-10,222 draws; every line a start of its own (`boot-direct`), the variants in turn:

| inFamous | frames/s | SPU cache compile at the start |
|---|---|---|
| Accurate, upstream's conversions (`/data/rpcs3/no-spu-xfloat-lanes.txt` at the start) | 5.78, 5.66 (18 reports each) | 199 s, 198 s |
| Accurate, `spu-xfloat-lanes` (as v02.79 runs the database's setting) | 6.28 (18 reports), 6.26 (7), 6.53 (3) | 179 s, 178 s, 176 s |
| Approximate through `db-xfloat-approximate-BCUS98119.txt` (how the user's console runs it now) | 7.19 (13 reports), 7.35 (18) | 134 s, 132 s |

- `spu-xfloat-lanes`: **+10% frames in Accurate** (6.28 against 5.72) and 10% less compiling (178 against 198 s: the
  new conversions are also fewer instructions to compile). v02.78 took 206 s: not printing the listing and the IR
  text gave 7 s of that, 3.5% - so the rest, nearly all of it, is LLVM itself.
- The file does what it says: `cfg Core/SPU XFloat Accuracy` answers Approximate, and the trace has `config database:
  applying the recommended settings for BCUS98119 (its Multithreaded RSX: true left out: slower on the PS4) (its SPU
  XFloat Accuracy: Accurate left out: db-xfloat-approximate file)`. Same frame rate as with the test configs of
  v02.78 (7.16 / 7.22).
- **`fifo-fast-call`** (Approximate, live A/B in the standing shot, `tools/liveab.py`, 15 s a side, three rounds, every
  pair the same way): RSX FIFO Fetch Accuracy **Fast 7.76 fps against Atomic 7.37 (+5.3%)**; within Fast,
  `fifo-fast-call` on 7.74 against off 6.82 (off is v02.78's Fast, the one that was slower than Atomic). `rsx fifo:`
  with it on: 16,576 fast path calls a frame for 78,735 packets, 17,700 packets left to the normal path; the calls
  stopped 15,090 times "at PUT", 1,010 times at the 64 packets a call takes, at 287 jumps and 159 returns. Off: 94,030
  calls for 240 packets. With Atomic the fast path does not run at all (96,500 packets the normal way). The default
  stays Atomic (the user's call); the console was left on Atomic.
- The 15,090 stops "at PUT" that remain are positions outside a subroutine that are not before the PUT value read -
  lists reached by JUMP. v02.80's `fifo-fast-ring` takes those too.
- In every run the 7th report of the shot dips (4.8-6.0 fps), about 30 s in, whatever the mode: the scene's own.
- **Pressing Start ends the test scene** (the bomb goes off and the game begins: 2,500-11,300 draws, 3-6 fps in
  Accurate). Two runs lost their shot that way 15 and 35 s in - a press on the real controller; the script's own
  presses came at 155 and 185 s of uptime, during the compile. `infa_shot.py` now sends none once the loading screen
  (8 draws a frame) has been seen. Hands off the controller while it measures.

**v02.80** (built 2026-11-29; it never left the package folder - v02.81 carries all of it; not yet run on a console):

- **`spu-obj-cache`** (switch bit 41, on): the machine code LLVM makes for an SPU program is kept on disk and loaded
  at the next start instead of generated again. RPCS3 keeps the programs a game ran, not their code (above): every
  start pays LLVM's code generator for all of them. Now the object file LLVM emits for a module is stored under the
  SHA-1 of the module's IR (its bitcode) in `spu-obj-<block size>-ps4-v1.pack` next to the game's SPU cache, and the
  same IR at a later start gets its object from there (`jit_compiler::add_ps4_obj`, an `llvm::ObjectCache`;
  the store is at the end of `Emu/Cell/SPUHLE.cpp`).
  - The IR is still built at every start. So everything an object needs from the run it is loaded in is bound by
    name, exactly as for fresh code (helper functions, the dispatcher, branch patch points), and the key covers all
    the code is made from: the program, the settings, the switches, the learned shuffle masks. A changed translator
    makes another IR, so another key: a stale object cannot be picked up. What is saved is the code generator only -
    how much that is, the new trace line says.
  - Three host addresses were numbers in the IR and would have made every start a new program: the learn item, the
    guard's slot of compiled-in masks (heap addresses) and `g_timebase_offs`. They are external symbols now
    (`ps4_host_value`: an external function's address, the way `get_segment_base()` takes one).
  - The file: a 64-byte header (LLVM version, CPU, an epoch number - another code generator empties the file), then
    records {magic, packed size, size, 0, key[16]} + zstd data with zstd's checksum. A torn end is cut off, a record
    that does not unpack counts as missing (the program is compiled and stored again). After a whole start-up
    compile, records no program asked for are dropped once they are two thirds of the file and 64 MiB. A file is at
    most 1.5 GiB. Another game in the same process gets its own file.
  - Trace, at the end of the start-up compile: `SPU objects: N programs from disk (.. MiB read, .. MiB of objects),
    M generated (K kept, .. MiB written) | thread time: building the IR .. s, IR passes .., verification .., key ..,
    code generation .., loading stored objects .., linking .. | file .. MiB, .. programs`.
  - If it misbehaves: `/data/rpcs3/no-spu-obj-cache.txt` (or `opt spu-obj-cache off` before a game compiles) is
    v02.79's way again; the pack files can be deleted at any time.
  - To measure: a first start (everything generated and written; the line gives the split of the compile's time),
    a second start (how many come from disk - fewer than all of them means the IR is not the same from start to
    start - and how long the compile still takes), then the picture and the frame rate, in inFamous and in a game
    with learned masks and native SPU functions (Tekken 6, Tekken Tag Tournament 2).
- **`fifo-fast-ring`** (bit 42, on; needs `fifo-fast-call`): the FIFO fast path wherever the position is not before
  the PUT value read, not only inside a subroutine: it is compared with PUT itself (read once per call of the fast
  path), as the normal path compares it. Only matters with RSX FIFO Fetch Accuracy: Fast.

**v02.81** (built 2026-11-29; on the console the same day, results below):

- **`fifo-fast-atomic`** (switch bit 43, **starts off**): the FIFO fast path with RSX FIFO Fetch Accuracy: Atomic, the
  default - so far it only ran with Fast. With Atomic the commands come out of the copy `FIFO_control::fetch_u32`
  makes: up to 1 KiB, each 128-byte line a consistent snapshot, never anything past the PUT it read. The fast path
  now asks `fetch_u32` for a packet's header exactly as the normal path would (the same call at the same position:
  the copy is fetched anew when the position has left it), takes a packet that lies whole inside the copy straight
  from it, and leaves every other one - a packet across the copy's end, flow control, a NOP, nothing to read - to
  the normal path, which fetches on as it goes. After a handler that left arguments it checks that the copy is still
  the one it reads from (`flush_fifo` replaces it). Not with the ordered modes.
  - Why: inFamous got 5.3% from Fast once the fast path worked there, and on v02.24 the FIFO read was 23% of the RSX
    thread in the Tekken 6 menu with Atomic (`run_FIFO` 10.6%, `fetch_u32` 6.2%, `read` 6.0%). Nearly every game
    runs with Atomic.
  - It starts off because it changes how every game on default settings reads its commands and has not run on a
    console. On: `opt fifo-fast-atomic on` (live) or `/data/rpcs3/yes-fifo-fast-atomic.txt` at the start. Until
    then the trace says `opt: fifo-fast-atomic off (new, starts off: ...)` at the start and the status lines carry
    `| off: fifo-fast-atomic`. (`ab all` of ps4hook.py leaves it on for the rest of that run.)
  - To measure: inFamous's standing title shot with Atomic, `tools/liveab.py` with `opt fifo-fast-atomic on` against
    `off`; the `rsx fifo:` line (with Atomic it showed 0 fast path calls, now it must show them); the picture; then
    other games on defaults. Default on only after that.
- Seen while writing it, not touched: the fast path's stop for a frame capture or the FIFO flattener coming on inside
  a handler leaves the FIFO at a packet's last argument when that handler took all the arguments left - the normal
  path would then read that argument as a header. Neither comes on in the middle of a packet on the PS4 so far.

**v02.81 on the console** (base PS4, 2026-11-29; v02.80 was never installed, so this is the first run of both).

`spu-obj-cache` - the start-up compile of the game's SPU cache, from the trace's `SPU objects:` line:

| game (block size, programs) | start | from disk / generated | SPU compile | the game's first SPU thread |
|---|---|---|---|---|
| Tekken 6 (Mega, 820) | first, the objects made | 0 / 820 | 35.2 s | 67.3 s after the process start |
| | second (a restart in the same process) | 811 / 9 | about 8.5 s | 38.6 s after "emulation running" |
| | third (a new process) | 818 / 2 | 6.7 s | 38.6 s |
| inFamous (Mega, 3,435; Approximate) | first | 0 / 3,435 | 133.5 s | 145.7 s |
| | second | 3,435 / 0 | 23.9 s | 36.6 s |
| Tekken Tag Tournament 2 (Safe, 2,863) | first | 167 / 2,696 | 64.2 s | |
| | second | 2,861 / 2 | 15.2 s | |
| Grand Theft Auto IV (Safe, 6,387) | first | 0 / 6,387 | 133.3 s | |
| Dante's Inferno (Safe, 3,254) | first | 11 / 3,243 | 34.6 s | |
| Sonic the Hedgehog (Safe, 2,670) | first | 0 / 2,670 | 37.8 s | |
| Devil May Cry 4 (Mega, 424) | first | 6 / 418 | 30.0 s | |
| Sonic's Ultimate Genesis Collection (Safe, 894) | first | 0 / 894 | 18.7 s | |

Thread time of the seven workers, in seconds:

| | building the IR | IR passes | verification | key | code generation | loading | linking |
|---|---|---|---|---|---|---|---|
| Tekken 6, first | 7.2 | 28.2 | 1.6 | 2.9 | 201.4 | - | 0.2 |
| Tekken 6, third | 6.8 | 25.9 | 1.5 | 2.8 | 2.5 (two programs) | 5.7 | 0.2 |
| inFamous, first | 34.8 | 87.3 | 5.4 | 10.2 | 774.4 | - | 0.6 |
| inFamous, second | 36.6 | 83.2 | 5.0 | 9.8 | - | 21.2 | 0.6 |
| Tekken Tag Tournament 2, first | 30.0 | 36.3 | 3.6 | 9.8 | 356.1 | 1.0 | 1.0 |
| Tekken Tag Tournament 2, second | 32.4 | 37.1 | 3.9 | 10.5 | 1.3 | 8.5 | 1.0 |
| Grand Theft Auto IV, first | 45.3 | 53.8 | 5.7 | 16.3 | 793.1 | - | 1.7 |
| Dante's Inferno, first | 8.0 | 23.4 | 1.6 | 3.5 | 200.2 | - | 0.3 |
| Sonic the Hedgehog, first | 3.3 | 6.9 | 0.8 | 2.3 | 97.6 | - | 0.2 |
| Devil May Cry 4, first | 10.8 | 24.0 | 1.2 | 2.1 | 159.4 | - | 0.1 |
| Genesis Collection, first | 1.8 | 6.2 | 0.4 | 0.8 | 46.0 | - | 0.1 |

- Code generation was 80-85% of a compile, and it is gone from the second start on: inFamous 133.5 -> 23.9 s, Tekken 6
  35.2 -> 6.7 s. The files: inFamous 14.0 MiB (41.9 MiB of objects), Tekken 6 4.5 MiB (14.0), Tekken Tag Tournament 2
  5.1 MiB, Devil May Cry 4 3.0 MiB, Genesis Collection 1.7 MiB.
- inFamous found every one of its 3,435 programs again: the IR is the same from start to start. Tekken 6 missed 9,
  then 2 - not looked at which; `ps4-spu-spec2.dat` (the learned shuffle masks, part of the IR) was written in the
  runs before, the likely reason. "From disk" on a first start (167 in Tekken Tag Tournament 2) are programs whose IR
  is the same as that of one made earlier in the same start.
- With every object on disk, LLVM's passes are more than half of what is left (53-57% of the thread time): v02.83's
  `spu-obj-early`.
- Frame rate and picture with stored code: inFamous's title shot 7.13 fps (18 reports) on the first start, 6.97 (10
  reports) on the second (v02.79: 7.19 and 7.35) - the same; the picture the same. Tekken 6: the user played Practice
  and Arcade for ten minutes on the second start (below).
- **Tekken 6's start now** (third start): "emulation running" at 2.5 s; the shader preload ("Loading pipeline object n
  of 1682", seven RSX workers at 83-85%) until 20.2 s; PPU analysed at 21.9; `ppu: initialize` at 24.0; 71 modules
  loaded 25.1-28.9; the SPU compile 30.8-37.4; the game's threads at 38.6. The 16.6 s of shader preload are the
  largest piece now: v02.82's `spv-cache`.

`fifo-fast-atomic` (off at the start; switched with `opt`):

| scene | Atomic, off | Atomic, on | |
|---|---|---|---|
| inFamous, the title's standing shot (10,168 draws; `tools/liveab.py`, 15 s a side, three rounds) | 7.20, 7.23, 7.20 -> 7.21 fps | 7.40, 7.40, 7.33 -> 7.38 | +2.4%, every pair the same way |
| Tekken 6, Arcade's character select (~720 draws, RSX thread 94-96%; Atomic set with `cfg`; same tool) | 43.3, 41.7, 42.0 -> 42.3 | 43.2, 43.4, 43.6 -> 43.4 | +2.5% |

- `rsx fifo:` with it on, inFamous: 2,235 fast path calls a frame for 92,482 packets, 3,941 packets the normal way;
  the calls stopped 455 times at the 64 packets a call takes, at 286 jumps, 144 calls, 159 returns, 179 NOPs, and
  1,012 times at a packet that reaches past the fetch's copy. Off: no fast path call, 96,417 packets the normal way.
  Tekken 6: 998 calls for 46,811 packets, 389 the normal way (383 past the copy).
- One round with Fast next to it in Tekken 6's scene: Fast 45.1-45.4 fps, Atomic off 40.6-41.2, Atomic on 44.2-45.4.
  In inFamous Fast was 7.76 on v02.79, so about half of what Fast gives arrives with Atomic there. What is left to
  Atomic: the packets that reach past the copy go the normal way, the fetch itself (a lock and each 128-byte line
  copied and compared), and a shared lock around every SPU transfer to main memory (`rsx::reservation_lock` in
  SPUThread.cpp) - not measured apart.
- The picture: inFamous's title with it on and off, the same but for what moves there (the blinking line of text,
  lamps). Tekken 6 looked right while it was on.
- Other games with it on for 2.5-3.5 min each, nothing pressed, no fatal line in any of their traces (every game on
  the console but Tekken 6 runs Atomic: only Tekken 6's custom config has Fast):
  - Grand Theft Auto IV: its opening cutscene (456-2,002 draws a frame, 7-11 fps, the SPU threads at 82-89%), the
    picture right. `rsx fifo:` 18,251 packets a frame on the fast path and 31,317 the normal way: above 2,000 draws
    a frame RPCS3's FIFO flattener comes on (it goes off again when it merges fewer than 500 draws, and comes back
    when the count crosses 2,000 again), and while it is on the fast path is not used, Fast or Atomic.
  - Dante's Inferno: its intro, 6,030 packets a frame on the fast path, 60 fps.
  - Devil May Cry 4 and Sonic's Ultimate Genesis Collection: logos and title screens at 60 fps (467-739 packets).
  - Tekken Tag Tournament 2: nothing to see - it stands at its auto-save notice (3 draws a frame) until Cross is
    pressed. A fight there is still to be run with it on.
- (On by default from v02.84, after Tekken Tag Tournament 2's demo fight on v02.83, below.)

**Sonic the Hedgehog (BLUS30008) runs out of memory on v02.81** - seen in the same round, with `fifo-fast-atomic`
still off (the run never got to switching it on). 227 s after its start, as its first 3D scene loaded (1,065 draws a
frame, 16 CPU texture uploads a frame taking 580 ms, 278 MiB of video memory): `Segfault writing location
0x4878ad7ff0` in `radv_amdgpu_cs_grow` under `radv_CmdDrawIndexed` on the Vulkan recorder thread - the driver could
not grow its command buffer - and a null pointer in another thread just before it. The app was gone; RPCS3 has to be
started again on the console. The trace's memory figures: heap 888 MiB once the 202 PPU modules were loaded (35 s),
1,000-1,096 MiB from then on (the 1,024 MiB arena full, "+2 overflow"); largest free block of direct memory 1,517
MiB at 5 s, 726 at 35 s, 308 at 95 s, 162 at 185 s, 33 at 200 s, 4 at 226 s. The heap profile at 180 s: about 470 MiB
of the heap are object files (`WritableMemoryBuffer::getNewUninitMemBuffer`: the unzipped `.obj.gz` of the PPU
modules, and LLVM's own) - MCJIT keeps every object's file image for the life of its engine although the sections
were copied out when it was loaded. Open: whether an older build still got through this scene (it ran in October),
where the direct memory goes (the heap arena, 21 private 10 MiB thread arenas, the compilers' arenas, the JIT's
code, 1.5 GiB of guest memory, the video memory), and whether the object file images can be let go after linking.

**The crash on v02.81, and a rule for every build before v02.82**: never switch `Core/RSX FIFO Fetch Accuracy` with
the hook's `cfg` while a game runs. A three-way comparison in Tekken 6 (Fast / Atomic off / Atomic on in turn) killed
the RSX thread at the third switch from Fast to Atomic - in the middle of the user's Arcade fight: `FATAL VM: RSX
[0x00e634c] Access violation reading location 0xb9d05b4 (unmapped memory)`, the emulation frozen, the game had to be
started again. RPCS3.log's dump has the FIFO at 0xe64b4: the first constant of a five-word
`SET_TRANSFORM_CONSTANT_LOAD` packet. What happened: the setting changed while a call of the fast path, begun with
Fast, was out at a handler (the flip's frame limit sleep is inside one); the next constants handler asked
`FIFO_control::get_current_arg_ptr()`, which read the *setting* - Atomic now - and handed out the fetch's copy, which
Fast never fills (size 0, an old address): a pointer far outside it. The other way round a packet begun with Atomic
would go on with Fast's `m_args_ptr`, which Atomic does not keep. Upstream never changes this setting in a running
game; the hook's `cfg` could since v02.30 (it went well in inFamous on v02.78/79 and in the two switches before).
`opt fifo-fast-atomic on|off` does not change the mode and is safe on v02.81.

**v02.82** (built 2026-11-29, never installed: v02.83 carries it):

- **The FIFO mode is taken over between packets only**: `FIFO_control::m_ps4_mode` is what every reader asks (`read`,
  `read_unsafe`, `get_current_arg_ptr`, the fetch's ordered modes, the fast path, `run_FIFO`, the FIFO thread's
  condition); `ps4_sync_mode()` at the top of `run_FIFO` copies the setting when no packet is open, drops the fetch's
  copy and has Fast read PUT again. `get_current_arg_ptr()` hands out the copy only when it holds the position, else
  the memory itself (handlers stop at PUT). With that the hook's `cfg` may switch the mode in a running game.
- **`spv-cache`** (switch bit 44, on): the SPIR-V glslang makes from a shader's GLSL text is kept on disk and read
  back instead of compiled again. RPCS3 keeps a game's shader programs as RSX programs plus the pipelines made from
  them, and at every start turns each program into GLSL and compiles that - most of "Preloading cached shaders"
  (above: 16.6 s in Tekken 6). One file per game, `<cache>/vulkan/<title ID>-spv-v1.pack` (`app-spv-v1.pack` without
  a game): a 64-byte header (which glslang, an epoch number), records {magic, packed size, size, 0, key[16]} + zstd
  data with zstd's checksum; the key is the SHA-1 of the GLSL text and of what it is compiled as. The whole input is
  the key, so text from a changed shader generator finds nothing stale. Another glslang or a file past 128 MiB
  empties it, a torn end is cut off, a record that does not unpack or is not SPIR-V is made again
  (`Emu/RSX/Program/SPIRVCommon.cpp`). `/data/rpcs3/no-spv-cache.txt` is v02.81's way.
  - Trace, when the preload of a game's shader cache is over: `shader preload: N pipelines, their programs in .. s,
    the pipelines in .. s | SPIR-V: N shaders from disk (.. MiB read, .. s of thread time), M compiled (.. s of thread
    time; K kept, .. MiB written) | file .. MiB, .. shaders`.

**v02.83** (built 2026-11-29; on the console the same day, results below):

- **`spu-obj-early`** (switch bit 45, on; needs `spu-obj-cache`): a program's stored object is found before LLVM's
  passes run. The IR is hashed twice now: as it stands when the translator and the replacement of its intrinsics are
  done (key 1), and as before after the passes (key 2, which the object is stored under). Key 1 -> key 2 is kept in
  `spu-obj-<block size>-ps4-v1.alias` next to the objects (16 bytes of header, then pairs of 16-byte keys; emptied
  with the objects' file or past 2 MiB); a program whose key 1 is known and whose object is there is loaded at once:
  no passes, no verification, no second hash (`jit_compiler::ps4_obj_early`, `add_ps4_obj_ready`).
  - Key 1 also covers what the passes are: the build (`ps4_build_tag()`: the package's version and when
    `ps4_main.cpp` was compiled - its object is made anew for every package) and the passes in use (`spu-opt.txt`
    adds some). So the first start after every update still runs the passes (and learns the pairs again), the ones
    after it do not. The intrinsics are replaced before key 1 on purpose: that step registers helper functions with
    the JIT by name, which a loaded object needs as much as a compiled one.
  - The `SPU objects:` line now says `N programs from disk (M of them before the IR passes; ...)`, has `transforms`
    apart from `IR passes` (until v02.82 one number) and `keys` for both hashes, and ends with `.. known before the
    passes`.
  - Expected from the tables above: inFamous 23.9 s -> about 11 s, Tekken 6 6.7 -> about 3 s - if the IR before the
    passes is the same from start to start (`M` tells) and the transforms are a small part of "IR passes".
  - `/data/rpcs3/no-spu-obj-early.txt` is v02.81's way.
- To measure after the install: Tekken 6 and inFamous, two starts each (`shader preload:` and `SPU objects:` lines of
  both, the picture, the frame rate); then the three-way FIFO comparison in Tekken 6 again with many switches - what
  crashed v02.81.

**v02.83 on the console** (base PS4, 2026-11-29). Two starts of each game; the first one after an update still
compiles the shaders once (`spv-cache` is new) and runs LLVM's passes once (the build is part of key 1):

| | v02.79 | v02.81, a later start | v02.83, first start | v02.83, second start |
|---|---|---|---|---|
| Tekken 6: shader preload | | 16.6 s (1,682 pipelines) | 17.5 s (1,712) | **1.4 s** |
| Tekken 6: SPU compile | 35.2 s | 6.7 s | 8.7 s | **4.0 s** |
| Tekken 6: the game's first SPU thread, from the process start | 67.3 s | 38.6 s | 44.1 s | **20.3 s** |
| inFamous: shader preload (157 pipelines) | | | 1.1 s | 0.6 s |
| inFamous: SPU compile | 133.5 s | 23.9 s | 26.7 s | **13.5 s** |
| inFamous: the game's first SPU thread | 145.7 s | 36.6 s | 41.1 s | **26.3 s** |

- `shader preload:` Tekken 6, first start: `1712 pipelines, their programs in 17.5 s, the pipelines in 0.3 s | SPIR-V:
  0 shaders from disk, 1073 compiled (112.8 s of thread time; 1073 kept, 11.3 MiB written)`; second: `their programs
  in 1.4 s ... 1073 shaders from disk (11.3 MiB read, 0.70 s of thread time), 0 compiled`. inFamous: 224 shaders, 6.4 s
  of thread time compiled, then 0.21 s from disk. So glslang was 113 of the ~120 s of thread time in Tekken 6's
  preload, as guessed; the pipelines themselves take 0.3 s (the driver's pipeline cache).
- `SPU objects:` second starts: Tekken 6 `819 programs from disk (812 of them before the IR passes ...), 1 generated |
  thread time: building the IR 7.3 s, transforms 0.5, IR passes 1.6, verification 0.1, keys 4.0, code generation 1.7,
  loading stored objects 6.4, linking 0.2`; inFamous `3435 programs from disk (3432 of them before the IR passes ...),
  0 generated | building the IR 40.9 s, transforms 3.8, IR passes 0.1, verification 0.1, keys 15.1, code generation
  0.0, loading stored objects 27.2, linking 0.7`. The IR before the passes is the same from start to start for all
  but 3 of inFamous's programs and 7 of Tekken 6's (those take the old way: passes, second key). The transforms are
  small (0.5 / 3.8 s): nearly all of "IR passes" was LLVM's.
- First starts on v02.83 (no pair known yet): Tekken 6 `815 programs from disk (0 of them before the IR passes)`,
  `keys 11.0` (both hashes), 820 pairs learned; inFamous the same with `keys 32.6`: a first start after an update is
  about 3 s slower than on v02.81, every later one 3-10 s faster.
- What a start with everything on disk still takes (inFamous, thread time): building the IR 46%, loading 31%, the keys
  17%. "Loading" grew from 11.0 s (first start) to 27.2 s (second): with the passes gone the seven threads meet at
  the store's one lock around seek + read - v02.84 reads under the readers' lock at a position.
- Tekken 6's second start: "emulation running" 2.6 s, shader preload done 4.6, PPU analysed 6.1, `ppu: initialize`
  8.2, 71 modules loaded 9.3-13.2, SPU compile 15.1-19.2, the game's threads 20.3 s; its title screen stands 45 s
  after the start. The PPU side (analysis 1.5 s after the preload, initialize and the modules about 7 s) is the
  largest piece now.
- Picture and frame rate: inFamous's title 7.08 fps (13 reports), the picture right; Tekken 6's menus and Tekken Tag
  Tournament 2's demo fight right.
- **The live switch of the FIFO mode holds**: `flip83.py` (scratchpad) switched `Core/RSX FIFO Fetch Accuracy` Fast ->
  Atomic and back 80 times in four minutes in Tekken 6's Offline Mode menu (~630 draws), `fifo-fast-atomic` on and off
  in turn: the game ran on at 47 fps, no fatal line in the trace. v02.81 died at the third such switch.
- The three ways in that scene (15 s a side, five rounds; main thread 88-89%):

| RSX FIFO Fetch Accuracy | frames/s | RSX thread | `rsx fifo:` a frame |
|---|---|---|---|
| Fast | 47.35 (sd 0.57) | 87% | 703 fast path calls, 43,606 packets, 8 the normal way |
| Atomic, `fifo-fast-atomic` off | 46.20 (sd 0.59) | 94% | 44,892 packets the normal way |
| Atomic, `fifo-fast-atomic` on | 46.90 (sd 0.76) | 91% | 908 fast path calls, 43,721 packets, 401 the normal way |

  The main thread holds the frame rate here; what the reader saves shows in the RSX thread's load.
- Tekken Tag Tournament 2 with `fifo-fast-atomic` on: its demo fight (Cross at the auto-save notice, then nothing
  pressed: the intro film, then a fight of about 80 s, 375-521 draws, 29-36 fps, the main thread at 72-75%) - the
  picture right, no fatal line; 8,619 packets a frame on the fast path, 70 the normal way.
- Sonic the Hedgehog's memory at 90 s on v02.83 (`heap`): `main heap 1024 MiB: largest block it can give 16 KiB | 1073
  MiB in use in all heaps | largest free direct block 308 MiB`, `overflow heap 1: 256 MiB, 241 MiB in use`, `overflow
  heap 2: 512 MiB, 65 MiB in use`, 24 thread arenas of 10 MiB carved out of the main heap. The heaps hold 1,792 MiB
  of direct memory for 1,073 MiB in use - and about 470 MiB of that are object file images nothing reads any more
  (v02.84's `jit-free-objects`). Tekken 6 at 85 s: 616 MiB in use, no overflow heap, 1,318 MiB of direct memory free
  in one block. (Sonic was switched away from before its 3D scene.)

**v02.84** (built 2026-11-29):

- **`fifo-fast-atomic` is on** (it started off in v02.81-83). Measured with Atomic: inFamous +2.4%, Tekken 6 +2.5% in
  the character select and +1.5% in the Offline Mode menu (there the main thread holds the frame rate); right
  pictures in inFamous, Tekken 6, Tekken Tag Tournament 2's demo fight, Grand Theft Auto IV's opening and Dante's
  Inferno's intro. `/data/rpcs3/no-fifo-fast-atomic.txt` is the reader of v02.80 again.
- **The SPU object store reads under the readers' lock**, at a position in the file (`fs::file::read_at`), the
  look-up with it; only opening the file, storing, a damaged record and the report take the writer's lock.
- **`jit-free-objects`** (switch bit 46, **starts off**: `/data/rpcs3/yes-jit-free-objects.txt` at the start): the
  file image of an object the JIT loaded from a cache is freed once it is linked. MCJIT keeps the image of every
  object it loads for the life of its engine (`MCJIT::Buffers`), though the loader copies the sections it needs out
  of it at load and reads nothing of it after `finalizeObject()` (for ELF on x86-64; the relocations, symbols and
  sections are the loader's own). The images the caches hand over - a game's PPU modules (`ObjectCache::load`), the
  stored SPU objects - are now a buffer class of our own (`ps4_obj_image`), remembered by the `jit_compiler`;
  `fin()` frees their storage after `finalizeObject()`, the buffer object stays where MCJIT keeps it, empty.
  Objects LLVM has just compiled stay as they are (MCJIT owns those buffers). Trace: `jit: N MiB of object file
  images freed after linking so far (M files)` at every 64 MiB.
  - Why: Sonic the Hedgehog above; every game's heap carries its PPU objects twice over (Tekken 6 ~180 MiB).
  - It starts off because a wrong guess about what LLVM reads later would crash every game at its start. To test:
    the `yes-` file, then Tekken 6, inFamous and Sonic the Hedgehog - `heap` at 90 s, the picture, a few minutes of
    play; then on by default.

**v02.85** (built 2026-11-29; it carries v02.84, which was never installed; on the console the same day, below):

- **The eighth core - a probe.** The app's threads run on cores 0-6 (`kAppCores` 0x7f in `port/ps4_runtime.cpp`: six
  of the app's own and the seventh, which it shares with the system); the eighth is the system's. Every game here is
  bound by the whole CPU, so one more core would be worth up to a seventh more of everything - if the kernel lets a
  thread of this process onto it. Nothing was known about that. v02.85 asks, one second after the start, in a thread
  of its own: Sony's `scePthreadSetaffinity` with mask 0x80 and 0xff, and - where that is refused - the kernel's own
  `cpuset_setaffinity(CPU_LEVEL_WHICH, CPU_WHICH_TID, thread id)` (found in libkernel with `sceKernelDlsym`). If the
  thread gets there it counts for 150 ms and says how much of the core it was given, against the same loop on core 5.
  One trace line: `cores: the eighth core (mask 80) - scePthreadSetaffinity 0x.., the kernel's cpuset_setaffinity ..;
  ran on core 7 with ..% of it, .. counts in 150 ms (core 5: ..%, ..) | all eight (mask ff): 0x.., .. | the thread's
  mask before 0x7f, after ..` (`port/ps4_sampler.cpp`, `ps4_core7_probe`).
- Hook: `cores test` runs the probe again (in a game: how much of the eighth core is left with the system busy), and
  `cores <name|all> <mask> [kernel]` puts the running threads whose name starts with `<name>` on a core mask (hex: 7f
  the app's seven, ff with the eighth; `kernel` = by the kernel's call) - for a live comparison in a game if the
  probe says yes. Threads started later get the app's seven cores again.
- What it would take from there: `kAppCores` (new threads), `thread_ctrl::process_affinity_mask` in Thread.cpp and
  the affinity files' `& 0x7f`. What it may cost: the system's own threads live on that core (Share recording, the
  network, the shell) - which of the emulator's threads go there, and at which priority, is to be decided by
  measurement.

**v02.85 on the console** (base PS4, 2026-11-29):

- **The eighth core is not to be had.** `cores: the eighth core (mask 80) - scePthreadSetaffinity 0x80020001, the
  kernel's cpuset_setaffinity 1; it did not get there | all eight (mask ff): 0x80020001, 1 | the thread's mask before
  0x7f, after 0x20`: both calls answer "operation not permitted" for the core alone and for all eight. The system
  keeps that core to itself; the app stays on its seven. Not pursued further.
- **`jit-free-objects`** switched on with `/data/rpcs3/yes-jit-free-objects.txt` (a test file, removed again):

| game | heap in use | largest free block of direct memory | images freed |
|---|---|---|---|
| Tekken 6, 70-85 s after the start | 433 MiB (v02.83: 616) | 1,316 MiB (1,318) | 84 MiB, 71 files, at 12 s |
| Tekken 6, a Practice fight | 449-457 MiB (565-640) | 960-1,042 MiB | |
| inFamous, its title | 375 MiB | 712 MiB | 64 MiB and more (434 files at 11.6 s) |
| Sonic the Hedgehog, 85-90 s | 714-778 MiB (1,073); one overflow heap of 256 MiB (two: 256 + 512) | 736 MiB (308) | 263 MiB, 200 files, at 29 s |
| Sonic the Hedgehog, the town (1,065 draws) | 733 MiB | 382 MiB (v02.81: 4 MiB, and the crash) | |

  - Sonic the Hedgehog gets through the scene it died in: the town at 21-28 fps (RSX thread 92-93%), the picture
    right, for 90 s and more.
  - Tekken 6: menus and a Practice fight (40.6-42.0 fps at 837-871 draws) right; inFamous: its title right, 7.38 fps
    (8 reports; `fifo-fast-atomic` is on by default now: 7.08 on v02.83).
  - Five more games started with it, no fatal line in any trace: Tekken Tag Tournament 2 (209 MiB freed by 27.6 s),
    Grand Theft Auto IV (192 MiB, 2,718 files with its SPU programs), Devil May Cry 4 (133 MiB), Dante's Inferno
    (141 MiB), Sonic's Ultimate Genesis Collection.
  - `quit` out of Sonic's town: `emulation stopped`, the app back at its list (the JIT's engines and their emptied
    buffers torn down); a game started after it runs.
  - The heap's `largest block it can give` in Tekken 6 is 64 MiB now (64 KiB before): the main heap is no longer
    full, and that shows in the compile threads' allocations - inFamous's second start: `building the IR 24.5 s`
    of thread time (v02.83: 40.9), `keys 10.3` (15.1).
- **The store's reads without the writer's lock** (with the above): inFamous `loading stored objects 18.1 s` of thread
  time (27.2), Tekken 6 2.7 (6.4).
- Second starts on v02.85: **inFamous's SPU step 8.5 s** (v02.83: 13.5; v02.81: 23.9; without stored code: 133.5), its
  first SPU thread 20.4 s after the process start (26.3); **Tekken 6's first SPU thread at 17.8 s** (20.3; v02.79:
  67.3), SPU step 3.7 s.

**v02.86** (built 2026-11-29, on both consoles, not yet run): `jit-free-objects` is on (`/data/rpcs3/
no-jit-free-objects.txt` is v02.83's way again). The eighth-core question is no longer asked at the start (the
hook's `cores test` still asks).

**v02.86 on the console** (base PS4, 2026-11-29): it starts with `optimizations on` and no switch off.

- **Multithreaded RSX does not help where the RSX thread is the limit by draw count** (inFamous's title, 10,194
  draws): with the setting on from the start (a test config with the database's lines, removed again) 7.6, 7.6, 7.6,
  7.4 fps against 7.6, 7.4 with it off in the same session; `vertex upload` 23.4-24.7 ms a frame against 27.2-27.9.
  The copies the offloader takes are a small part of that item: 2.7 microseconds a draw is bookkeeping per draw, not
  data. So neither the offloader nor keeping unchanged vertex data across frames (which also only saves copies) is a
  jump in such a scene; my guess of 10-20% was wrong. Sonic the Hedgehog's town (11 MiB of vertex data a frame in
  1,065 draws) is the other kind and was not measured.
- **The setting cannot be switched on in a running game that started without it**: `cfg Video/Multithreaded RSX =
  true` in inFamous froze the picture (0 fps, RSX thread 93%, back to false did not bring it back; the app answered
  and the game was restarted) - no offloader thread exists unless the game started with the setting. It was live in
  Tekken 6 and in Grand Theft Auto IV (v02.71) because both had started with it on.

**Tekken 6 as the user plays it** (2026-11-29). On v02.79, a fight on the rain stage: "almost 50 FPS"; the hook's
status in that session (read-only): 53.6 fps at 419 draws a frame (main thread 82%, RSX thread 80%, six SPU threads
56-60%), 55.6 at 236, the Offline Mode menu 51-52 at 610. On v02.81 the user's Share clip (11.5 minutes, RPCS3's own
performance overlay on) has it per stage: Practice on Lightning Storm (the rain stage; Kazuya against Lars) 42-49
fps, mostly 45-46; Arcade (Leo): stage 1 against Mokujin 53-55, stage 2 against Zafina (the city) 45-46, stage 3
against Paul (snow) 41-43.5, stage 4 against Baek (the golden hall) 46-51; the hook at the same time: 46 fps at
~720 draws (RSX thread 94-95%, main thread 85%), 50-51 at ~515 (RSX 84-92%, main 87-90%). The Practice fights
measured further up in this file (38-43 fps at 730-1,000 draws) were other characters and stages on older builds:
the user's Practice fight on the same stage runs faster than those. With RPCS3's overlay in a clip the frame rate of
any scene the user played can be read afterwards.

On v02.83 a Practice fight of the user's (Alisa against Lars on the snow stage, 689 draws a frame, read-only status):
43.2 fps with **no thread at its limit** - RSX thread 82%, main thread 68%, the six SPU threads 64-71% each, which is
4.1 of the 7 cores, the offloader, the draw request thread and the recorder another 0.8. Per frame that is about 94
ms of SPU thread time against 19 ms of RSX thread and 16 ms of main thread: a Tekken 6 fight is bounded by the whole
CPU now, and two thirds of it is SPU code. Per frame: setup 4.15 ms, vertex upload 2.75, texture upload 1.99 (53
texture lookups, 1.45 ms), draw 0.45, flip 0.36, two submits, one flush; 64,295 FIFO commands. The next lever for
this game is what the SPU programs cost, not the RSX thread.

## Speed first: scheduling, waits and the SPU block size in Grand Theft Auto IV - and a FIFO bug found on the way (v02.86, v02.87; base PS4, 2026-11-29)

The direction now is the emulator's speed as a whole, compatibility after it. Tekken 6 is the only game on the
console with a config tuned for speed; every other game runs RPCS3's defaults plus the database's lines. Measured in
Grand Theft Auto IV (BLUS30127; the database gives it SPU XFloat Accuracy Accurate, Relaxed ZCULL Sync, Write Color
Buffers and no SPU block size, so Safe), whose game scene is limited by its SPU jobs.

**Getting there** (v02.86): loading screens until 180-200 s after the start - their phases with 3-4 and 174 draws
stand at the game's own 30 fps and are no use for comparisons, the one with 153 draws runs 24.4-25.4 fps - then the
intro. Cross skips it at the second press about 15 s in (the first, about 7 s in, does nothing); a screen of 0-93
draws follows, and 216-226 s after the start the game stands in its first scene: Niko at the docks, 1,480-1,550
draws, 1,715 and 2,285 as the world streams in. Scratch script: gta_skip.py (start, skip, in-game reports, home menu).

**In the game: 6.2 fps, and it is the SPU jobs.** Six SPU threads at 74-87% each (five SPURS kernels and the sound's
own SPURS instance), RSX thread 66-74%, main thread 21-24%: 6.1 of the 7 cores. The frame rate does not follow the
draw count (6.2 at 1,545 draws and at 2,284). The sampler (`top`): a job thread spends 75% of its time in recompiled
SPU code, 7% in the SPU emulation (`process_mfc_cmd` 2.6%, `do_dma_transfer` 2.4%, `do_putllc` 2.2%), 3% in
recompiled helpers and 10% waiting; the sound's thread 90% in recompiled code; the main thread waits 80% of the time
(47% in one wait, 32% in usleep polls on the high-resolution timer: 7,000-11,000 precise sleeps a second over all
threads, 183-295 us each for 36 us asked).

Live comparisons there (abn.py, two rounds of 15 s a side, the rounds agreeing; 2,350-2,560 draws):

| what | frames/s |
|---|---|
| as it runs | 6.17 |
| the game's PPU threads above the SPU threads (`prio PPU 690`) | 5.15 (-17%) |
| the PPU threads and the RSX thread above them (both 690) | 4.83 (-22%) |
| `precise-sleep off` (the polls on the kernel's 1 ms tick) | 6.23 (the same) |
| `SPU GETLLAR Busy Waiting Percentage` 0 instead of 100 | 6.54 against 6.90 (-5%) |

Equal priorities, the precise sleeps and the busy waiting are right as they are: nothing to gain from them here.

**SPU Block Size Mega against Safe: +8% in the game.** The same path twice - start, skip, 60 s in the first scene -
Mega from a test config with the database's lines (removed afterwards), both from stored SPU objects:

| | 1,480-1,550 draws | 1,715 | 2,285 | mean without the first two reports |
|---|---|---|---|---|
| Safe (as the game runs) | 6.4 6.6 6.0 6.2 6.0 6.2 6.2 6.2 6.4 | 6.2 6.2 | 6.2 6.2 | 6.18 |
| Mega | 6.4 5.4 7.2 6.6 6.3 6.4 6.6 6.8 6.8 6.8 | 6.8 | 6.6 6.6 | 6.68 |

(Mega's 5.4: two compile threads were still at work.) The sound's SPU thread on the capped loading screen says the
same: 88-98% of a core with Safe, 76-91% with Mega. The database sets Mega for 164 games and Safe for 12; a game
without the line runs Safe. Mega as the console's default is a setting (`cfg Core/SPU Block Size = Mega`, then
`cfg-save`; no build) and the user's decision.

**Grand Theft Auto IV died in three of nine runs** - a FIFO error, the same each time:

    E RSX: RSX [0x0000c00]FIFO: RET found without corresponding CALL (last cmd = 0x20000)
    E RSX: RSX [0x022f600]FIFO error: possible desync event (last cmd = 0x4020000)        (twenty of them in 0.1 s)
    FATAL SIG: RSX [...]Thread terminated due to fatal error: Dead FIFO commands queue state has been detected!
    a game thread died of a fatal error: restarting the app to the game list

at 246 s (Safe, in the game), 197 s (Safe, in the intro) and 319 s (Mega, in the game, nothing pressed for half a
minute). What it was not:

- the home menu, though the user opened it 0.8 s before the first one: opened and closed three times at inFamous's
  title and three times in Grand Theft Auto IV's game scene without an error;
- `jit-free-objects`: two runs with `/data/rpcs3/no-jit-free-objects.txt` went through, and so did two without it;
- the intro being skipped, or the block size.

**The explanation v02.87 was built on turned out wrong.** RPCS3's FIFO reader for RSX FIFO Fetch Accuracy: Atomic,
`FIFO_control::read()`, does mishandle a packet whose first argument is not written yet (the game's PUT right after
the packet's header): it notes that all the arguments are still to come but leaves its position on that argument and
its register at the packet's first, and `read_unsafe()`, which goes on from there, steps both before it reads - the
argument is skipped and one word too many is taken (the same lines in the port's base, 304d544b). **v02.87's
`fifo-arg-wait`** (switch bit 47, on; `/data/rpcs3/no-fifo-arg-wait.txt` is upstream's way) puts that right and
counts the case in the trace (`rsx fifo: PUT right after a packet's header (0x.., command 0x..): its first argument
is waited for - N times so far`). The count stayed 0 while the error came again: a real fault in upstream's reader,
and not this one. v02.87 also begins every burst of FIFO errors with one line of context (`rsx fifo error: <what> at
0x.. | GET, PUT, return address | command, arguments left | copy, mode | ... | memory from 0x..:` eight words, the one
at the position in brackets).

**v02.87 on the console** (2026-11-29; the same path, SPU Block Size Mega being the console's default by then):

- **The error again at 319.4 s; on v02.86 the Mega run had it at 319.3 s.** The same second of the same path: not a
  matter of chance, but of what the game sends at that moment - 93 s into its first scene, as the world finishes
  streaming in (the draws go from 1,730 to 2,470 a frame in those seconds).
- The context line: `rsx fifo error: RET without CALL at 0x98c | GET 0xc00, PUT 0x5e170, return address 0x3 | command
  0x20000, 0 arguments left | copy 0x800 + 1024, mode 1 | PUT right after a header 0 times so far | memory from 0x97c:
  0004c000 3137af00 0004c180 66604200 [00020000] 00000000 00000000 00000000`. Those words are the end of libgcm's own
  init routine at the start of the command buffer (NV3089_SET_OBJECT 0x3137af00, NV3089_SET_CONTEXT_DMA_NOTIFIES
  0x66604200, RET; the game's commands begin at 0x1000): the reader walked into it with no call made. How it got
  there the line does not say.
- **The game went on.** One error, RPCS3's recovery took, and Grand Theft Auto IV ran for minutes after it (on
  v02.86 the recovery met rubbish at its restore point three times out of three and the FIFO was dead).
- **With `opt fifo-fast-atomic off`, sent right after the start, the same path ran through that moment and 45 s past
  it without an error**: 2 of 2 with the Atomic fast path (v02.81, on by default from v02.84), 0 of 1 without. The
  frame rate is the same either way (7.2 fps): the path gives this game nothing. So the fault is in that path, or in
  what it changes about the timing; where, is not found. `/data/rpcs3/no-fifo-fast-atomic.txt` is on the base PS4
  since (put there by me; to go once the fault is fixed).

**v02.88** (built 2026-11-29, build tree c9409a9ad; on the console the day after, below):

- **The reader's history.** The last 256 things the FIFO reader took - the packets of the Atomic fast path (`f`) and
  of the normal path (`n`), NOPs (`z`, a run of them as one), a packet gone on with after a wait (`r`), a word that
  is no command (`E`), jumps, calls and returns (`J`, `C`, `R`; `O` a return straight into the next call), a handler
  that moved the FIFO (`M`), a recovery (`X`), the game moving the FIFO (`D`) - each with its position and its word.
  At a FIFO error the trace gets the context line, then `rsx fifo history: N records ... the last jump was taken at
  0x.., to 0x..`, the last 120 records ten to a line (`rsx fifo history 1/12: f2b0a00:00040310 ...
  J2b0a40:00000001>0`), and the memory around the last flow command as it is then.
- **`fifo-fast-atomic` starts off again** (`/data/rpcs3/yes-fifo-fast-atomic.txt` or `opt fifo-fast-atomic on`
  switches it on).
- The hook's `cfg-save` (below).
- To do on the console: the same path with `opt fifo-fast-atomic on` sent after the start (gta_watch.py): the error
  about 93 s into the game scene, and the history in the trace.

**v02.88 on the console** (2026-11-30):

- With `opt fifo-fast-atomic on`: the error 40 s into the game scene this time (264.9 s), the FIFO dead after it
  (the recovery's restore point lay in the middle of a packet's floats: `possible desync event (last cmd =
  0x3f800000)`, a 1.0 taken for an old-style jump to 0x1f800000). The history's header line says where it began:
  **`the last jump was taken at 0xf2034, to 0x0`**, PUT at 0xf2210 - a word of the game's own stream, a few hundred
  bytes behind where the game was writing, taken as a jump to offset 0 (a word 1 is exactly that). The 120 records
  printed were all of libgcm's init routine, 0x560 to its RET at 0x98c, every packet by the normal path: the routine
  is ~300 packets long and the history held 256, so what led up to the jump was gone.
- **Two more starts without the Atomic fast path, 2.7 minutes in the game scene each: no error.** 0 of 3 without it,
  3 of 3 with it (v02.86, v02.87, v02.88, all within 95 s of the game scene). It is that path - or how close to the
  game's write pointer it brings the reader: every one of these jumps was taken right behind PUT. What it reads
  there (a jump whose target the game has not filled in yet? a word left from the buffer's last lap?) is the open
  question.
- A new version's first start of a game takes ~25 s longer (`SPU Worker` threads until 60 s): the keys
  `spu-obj-early` finds stored SPU code by hold the build, so that start goes the longer way once.
- The frame rate of the game scene with Mega, first minute of five starts: 6.7, 7.2, 7.3, 6.9 and 5.5 (that one with
  two compile threads still at work); with Safe, the one start: 6.2. Starts differ by a tenth; the gain from Mega is
  there (the sound's SPU thread is 8% less busy with it at equal work) but its size is not pinned down by one Safe
  start.

**v02.89** (built 2026-11-30; on the console the same day, below): the reader's history at the jump itself. A jump to
below 0x1000 - commands begin at 0x1000, libgcm keeps the first 4 KiB for itself - prints before it is taken (six
times a run at most): `rsx fifo jump: at 0x.. the word 0x.. sends the reader to 0x.., below the first command | GET,
PUT now, PUT when the copy was made N us ago | copy 0x.. + n (the position is / is not in it), N of its M words
differ from memory now (the first at 0x..) | return address, mode, the fast path's last stop`, then 24 words before
the jump and 7 after it twice - `the copy from 0x..:` as the atomic fetch has them and `memory from 0x..:` as they
are now, the jump's word in brackets - and the last 100 records of the history, which holds 1,024 now.

**v02.89 on the console: the cause** (2026-11-30, the same path, `opt fifo-fast-atomic on`; the jump 20 s into the
game scene this time, and the game went on after the one error):

    rsx fifo jump: at 0x1b8034 the word 0x00000001 sends the reader to 0x0, below the first command | GET 0x1b8400,
      PUT 0x20e738 now, 0x20e738 when the copy was made 24 us ago | copy 0x1b8000 + 1024 (the position is in it), 0 of
      its 256 words differ from memory now | return address 0x3, mode 1, the fast path's last stop 8
    the copy from 0x1b7fd4: ... 00082184 66626660 feed0001 0020230c 00000020 000d4490 00000000 00000000 00000800
      00000001 00000101 00000000 0004e944 [00000001] 00040060 56616661 00040064 00000030 0004006c 00000000 ...
    history: ... f1b7fac:00041d70 J1b7fb4:201b8000>1b8000 f1b8000:00082184 f1b800c:0020230c f1b8030:0004e944

Not a stale copy (it is word for word what memory holds), not behind PUT's back (the reader was 350 KiB behind it):
the word at 0x1b8034 is the **argument** of the packet at 0x1b8030, `0004e944` - the GCM driver's flip queue
(0xE944, `gcm::queue_flip`, one argument: the display buffer), which the history shows the fast path took (`f`).
That handler ends the frame; `flattening_helper::evaluate_performance` turns RPCS3's FIFO flattener on after a frame
of more than 2,000 draws; and the fast path, finding the flattener on after a handler, stopped to let the normal
path go on - **with the FIFO position still on the packet's last argument**. The normal path steps past an argument
only when more are to come (`read_unsafe`); with none left it read a command at that position: the flip's buffer
number. Buffer 0 is a NOP and nobody noticed; buffer 1 is a jump to offset 0, through libgcm's init routine to its
RET with no call made. Hence every time the draws crossed 2,000 (the world streaming in, a cutscene's heavier shot,
the overlays' forced flips with the home menu up), on roughly every other such frame, and never without the fast
path. The fault has been in the fast path since v02.42 (Fast mode as well; Tekken 6 stays under 2,000 draws); v02.84
put that path into every Atomic game.

**v02.90** (built 2026-11-30; verified on the console the same day, below): **`fifo-fast-end`** (switch bit 48, on;
`/data/rpcs3/no-fifo-fast-end.txt` is v02.89's way) - the fast path puts the position past the packet's last
argument before it stops for the flattener or a frame capture, and the trace counts the case (`rsx fifo: the
flattener (or a frame capture) came on in the handler of a packet's last argument (0x.., command 0x.., argument 0x..):
the fast path ends the packet before the normal path takes over - N times so far`). `fifo-fast-atomic` is on by
default again.

**v02.90 on the console** (2026-11-30): two starts of the same path with `opt fifo-fast-atomic on`, 2.8 minutes in
the game scene each. The case came five times - `rsx fifo: the flattener (or a frame capture) came on in the handler
of a packet's last argument (0x166030, command 0x0004e944, argument 0x0)` once in the first start, and in the second
`(0x1be030, ... argument 0x0)`, `(0x2f30, ... argument 0x1)` and on to `argument 0x1 ... 4 times so far` - **and no
FIFO error in either**: buffer 1, which was the jump to offset 0, is stepped over. `/data/rpcs3/
no-fifo-fast-atomic.txt` is gone from the base PS4 again (only the user's `db-xfloat-approximate-BCUS98119.txt` is
there), so the Atomic fast path runs by default.

Left alone in its first scene Grand Theft Auto IV does not stand still: the draws go between 885 and 3,326 a frame
within three minutes, and after ~170 s the game puts up its 93-draw loading screen and starts the scene again. A
frame rate "of the game scene" is the first minute's (1,500-2,300 draws), and starts differ by a tenth even there.

**SPU Block Size Mega is the base PS4's default** (the user's decision, 2026-11-29): `cfg Core/SPU Block Size = Mega`
and `cfg-save` at the game list. It holds for every game whose database entry or own config names no block size - of
the games on the console Grand Theft Auto IV, Tekken Tag Tournament 2, Sonic the Hedgehog, the Genesis Collection,
Dante's Inferno, Metal Gear Solid 4, Prince of Persia and Asura's Wrath (Tekken 6, Devil May Cry 4 and inFamous had
it already); none of them is among the database's twelve games with Safe. A game's first start with it compiles its
SPU programs anew: seven `SPU Worker` threads for 20-40 s, then two `SPUW` threads while the game runs.

| game, with Mega (v02.87) | what was looked at | |
|---|---|---|
| Grand Theft Auto IV | the game scene, three starts | 7.0-7.4 fps (the start on v02.86: 6.6-6.8; Safe: 6.2) |
| Tekken Tag Tournament 2 | notice, film, menu, the title's demo fight | 35-38 fps at 300-320 draws once compiled (v02.75, Safe: 35-41) |
| Sonic the Hedgehog | title, menus, the loading screen into the town | the picture right, no error |
| Sonic's Ultimate Genesis Collection | start, film, menu | 60 fps, no error |
| Dante's Inferno | start to its main menu | 60 fps, no error |

Grand Theft Auto IV's game scene differs by several percent from one start to the next (6.7 and 7.2 fps with Mega):
"+8%" above stands on one start a side. What three Mega starts and one Safe start say together is +8 to +15%.

**`cfg-save` at the game list wrote `Disable On-Disk Shader Cache: true`** into config.yml along with the block size.
Big Picture mode turns that cache off in memory while no game runs; the menus' own save has allowed for that since
v02.15, the hook's did not. Put right by hand at once (config.yml against the copy from before: the block size line
differs and nothing else). From v02.88 `cfg-save` writes the setting as on, as the menus' save does, and with a game
running it does not save at all (`cfg: not saved - <title> is running ...`): the settings in memory are then that
game's, the global ones with its database entry or its own config over them.

Where a run went wrong while nobody watched: the process before the current one leaves `/data/rpcs3/
boot-trace-prev.log` and `/data/rpcs3/cache/RPCS3-prev.log` (its `Input:` lines say when the home menu was opened;
button presses are not logged).

## A profile-guided build: the instrumented v02.91, the training run, and v02.92 with its plain twin (base PS4, 2026-11-30)

After the FIFO fault the honest answer to "is it faster?" was no: scheduling and waits are at their best, and what is
left for every game are steps of a few percent. One of them is the compiler itself: the emulator's own C++ (not the
recompiled game code, not the prebuilt LLVM and Mesa) built with the counts of real runs. How it is set up and built:
[pgo.md](pgo.md). What happened on the console:

**v02.91, the instrumented build, runs.** It says what it is (`pgo: this is the instrumented build ...`), a dump is
7.6 MB in half a second, and the PC's `llvm-profdata-21` reads it (53,726 functions, 393,711 counters). What counting
costs:

| scene | v02.91, counting | plain builds before |
|---|---|---|
| game list | 51.6 fps | |
| Tekken 6, Offline Mode menu (595 draws) | 47.8 fps | 51-52 |
| Tekken 6, Practice fight (1,005 draws) | 30.6 fps | 40.6-42.0 (837-871 draws) |
| inFamous, title (10,204 draws) | 5.7 fps | 7.4 |
| Grand Theft Auto IV, game scene (1,759 draws) | 6.4 fps (7.0 on entering) | 6-7 |
| Sonic the Hedgehog, first 3D scene (1,069 draws, steady) | 23.2 fps | |
| Tekken Tag Tournament 2, title and demo fight (350-590 draws) | 31-41 fps in the fight | 35-38 |

Where the emulator's own code is the limit it loses a quarter; where recompiled SPU code is (Grand Theft Auto IV) it
loses nothing - the same split the sampler shows.

**The training run** (`tools/pgo_train.py`, 21 + 5 + 4 minutes): Tekken 6, inFamous, Grand Theft Auto IV, Sonic the
Hedgehog, Tekken Tag Tournament 2, Devil May Cry 4, each dumped before the next start, plus one dump at the game list.
Two scenes did not go as planned:

- **Tekken Tag Tournament 2's presses were timed by the clock** (first at 70 s). The first start of a game on a new
  build compiles its SPU programs' passes again, and on the counting build nothing was drawn before 120 s: all four
  presses went nowhere and the game sat at its first notice. Kept as `ttt2-load` (its loading is worth counting too);
  the script now waits for the first screen, and the second start reached the title at 141 s and the demo fight at
  166 s.
- **Devil May Cry 4 sat at a static screen** (2 draws, 60 fps) from 81 s on: nothing is pressed for it, because a
  blind New Game could write over the save data. Its profile is its start-up and menu code. A real scene needs a
  scripted way into a level that does not touch the save.

**What the profile says** (`llvm-profdata-21 show --topn`; counts are loop iterations, not time): the largest counts
in the emulator's own code are loading work - `memcpy` and `memset` (the port's own), zlib's `unzip`,
`ObjectCache::load`, `lv2_file::op_read`, the SPU analyser's `block_reg_info::evaluate_start_state` - then
`spu_thread::do_dma_transfer`, `rsx::thread::ps4_fifo_fast`, `do_putllc`, `process_mfc_cmd`,
`FIFO_control::fetch_u32`. Per game second none of them is large: Grand Theft Auto IV's `memcpy` loop runs 5 million
times a second. There is no single hot loop left in the C++ to rewrite; the profile's use is layout and inlining over
many functions. Two things it shows on the side, from Tekken 6 and inFamous together (438 s with their loading): the
heap wrapper's bookkeeping ran 68-70 million times (`checkHeap`, `accountChunk`, `mspace_usable_size`: 155,000
allocations and frees a second), and the Vulkan allocation callbacks 52 million times (`ps4_vkt::alloc_fn` /
`free_fn`: what RADV allocates while it records).

**Building with it - three traps** (the first two found by a trial build with the profiles that were in while the
training still ran):

- CMake drops a repeated `-mllvm` from `add_compile_options`, clang then refuses the bare options
  (`unknown argument: '-inline-cold-callsite-threshold=250'`): each as `"SHELL:-mllvm <option>"`.
- The counting build has no value sites (`-disable-vp`), the build that uses the profile looked for them and called
  every function with an indirect call a stale profile (hidden by `-Wno-backend-plugin`): `-disable-vp=true` on both
  sides. With the warnings on, RSXThread.cpp, SPUThread.cpp and VKGSRender.cpp then compile without one - every
  function's record fits.
- `rsx::thread::ps4_fifo_fast` sits in `.text.unlikely` - and that is right: it is inlined into `rsx::thread::run_FIFO`,
  which is hot, and the copy left over is never called. A function's name in the cold part says nothing by itself.

LLVM's defaults with a profile would have compiled for size, and inlined by the cold threshold, whatever the training
run did not reach. For an emulator that is the wrong trade (another game's every frame), so they are off
([pgo.md](pgo.md)): what the six games did not touch is compiled as in a plain build.

**The build** takes as long as a plain one (1,749 steps, 304 s). Its text is 75.4 MB against 73.9. The linker script
puts 13.7 MB of cold and start-up code first, then **the hot piece: 1,347 KiB, 588 functions** - what the games ran
all the time, in one piece instead of spread over the whole text - then the rest. `check-oelf` passes; the
executable is 117.4 MB (plain: 115.9).

**v02.92 carries both builds**: `eboot.bin` profile-guided, `eboot-twin.bin` plain, same source
(`boot-exe twin <path>`, [pgo.md](pgo.md)). **Sonic the Hedgehog's profile was left out of this build on purpose**:
its 3D scene is steady (1,066-1,069 draws) and limited by the RSX thread, so it shows what the build is worth in a
game it was not trained on. The comparison is `tools/ab_twin.py` (both builds in turn, two rounds): inFamous' title,
Tekken 6's menu and fight, Sonic's 3D scene.

### The result (v02.92, base PS4, 2026-11-30)

**The PS4 starts a package's second executable**: `boot-exe twin` restarts into `/app0/eboot-twin.bin`, and `info`
then says `build plain`. Both builds, in turn, two rounds each (`tools/ab_twin.py`; every figure a start of its own,
8 reports of 5 s, 6 for the menu):

| scene | plain | profile-guided | | RSX thread busy | main thread busy |
|---|---|---|---|---|---|
| inFamous, title (10,200 draws) | 7.30, 7.30 fps | 8.57, 8.78 fps | **+19%** | 93% -> 79% | 74% -> 80% |
| Sonic the Hedgehog, first 3D scene (1,069 draws) - **not in the training** | 27.65, 27.91 | 34.77, 34.6 | **+25%** | 92% -> 90% | 69% -> 85% |
| Tekken 6, Practice fight (995 draws) | 38.35, 38.23 | 43.09, 43.01 | **+12%** | 96% -> 85% | 76% -> 84% |
| Tekken 6, Offline Mode menu (597 draws) | 52.02, 50.92 | 53.28, 52.83 | +3% | 86% -> 73% | 88% -> 90% |

Within a start the reports spread by 0.1-0.6 fps (standard deviation); the two starts of a build differ by 0.0-1.1.
The scenes were reached at the same second in both builds (inFamous' title at 85 s in the first round and 70 s in
the second, Sonic's scene at 171 s, Tekken 6's menu at 110-111 s and its fight at 211 s).

- **The gain is not tied to the trained games.** Sonic's dump was left out of the profile, and its scene gains the
  most: what the profile describes is the RSX thread's path through the emulator, which every game takes.
- **It is the largest where the RSX thread was the limit** (92-96% busy in the plain build), and it moves the limit:
  in the profile-guided build the PPU main thread is at 80-90% in all four scenes, within a few points of the RSX
  thread or above it. Tekken 6's menu, which the main thread already limited, gains little. What recompiled PPU code
  costs ([ppc-ideas.md](ppc-ideas.md)) now counts in more scenes than before.
- The log of the last optimised start (Tekken 6, both scenes) has no fatal error and no FIFO error; what it has are
  the demuxer's and decoders' complaints at the skipped film.
- Sonic's fourth start moved on from its scene after four reports (707 draws, up to 49 fps) and the script's mean
  came out as +34%: `ab_twin.py` now counts only the reports whose draws stay with the first one's.

How much of it is the profile's inlining and block order and how much the hot functions in one piece was not taken
apart. Not measured either: Grand Theft Auto IV (its scene waits on recompiled SPU code and differs by 10% from start
to start), and the PS4 Pro.

**From here on the build that ships is the profile-guided one**: `~/rpcs3-build/build/rpcs3` is configured
`PS4_PGO=use` with the profile of all eight dumps, Sonic's included (`~/rpcs3-build/pgo/rpcs3.profdata`; built once,
not run). Its build log names the functions that changed since the training run and are compiled without their
counts (`grep -c "hash mismatch"`: 2 today, the two functions of ps4_main.cpp that v02.92 changed) - a new training
run is due when hot ones appear there. v02.92 is the package on both consoles; v02.90's and v02.91's are gone (the
Pro also holds `rpcs3-ppu-v02.95.pkg`, the test package of the PPU translator work done in another session: a plain
build, not this line's).

### The next round the same day: test builds without an install, and link-time optimisation

`boot-exe` with a path starts an executable uploaded to `/data/rpcs3/exe` - the PS4 loads it like the package's - so
builds are compared without an install ([pgo.md](pgo.md), "Test builds without an install"; `tools/push_exe.py`,
`tools/ab_twin.py --exe`). Measured that way on the installed v02.92, same source and profile, two rounds each:
cold-code splitting with ext-TSP block placement gives about +1%; **ThinLTO on top gives +10.3% in Sonic's scene
(34.99 -> 38.58 fps, both rounds identical) and +1.9% in Tekken 6's fight and menu**, where the game's main thread is
the limit. The table and the build recipe are in [pgo.md](pgo.md). The normal build folder is configured that way
now, and **v02.93 is that build**: its executable ran Sonic's scene from `/data` first (38.52 fps, `info`: `build
profile-guided+lto`), then it was packaged and put on both consoles in place of v02.92's package. Against the plain
build of the same morning, measured hours apart: Sonic's scene 27.8 -> 38.5 fps, Tekken 6's fight 38.3 -> 43.3.

## Where the time goes on v02.93, and what a "system library" sample is (base PS4, 2026-11-30)

v02.93 (profile-guided, ThinLTO) installed; `tools/sample_scenes.py` plays each game into its scene and samples
every thread for 15 s (the sampler itself costs frames: Sonic 35 instead of 38.5 fps while it runs).

**System library samples have names now.** The app runs with `libkernel_sys.sprx` (not `libkernel.sprx`: their
stubs sit at different offsets), loaded at 0x800000000, and a thread that is in the kernel is sampled at its system
call stub. `tools/libkernel_stubs.py <decrypted libkernel_sys.sprx>` lists the stubs and writes the table
`ps4hook.py top` reads; a decrypted copy comes from the console's own FTP server (`DECRYPT` is a toggle that stays
on across sessions - switch it off again; Sony's file stays out of the repository). What the usual addresses are:

| sample | system call | what the thread is doing |
|---|---|---|
| 0x800001740 | `sched_yield` | spinning: it yields in a loop and counts as busy |
| 0x800001860 | `kevent` | asleep on the high-resolution timer (the port's precise sleep) or waiting for an event |
| 0x800001d00, 0x800003710 | `_umtx_op` | blocked on a lock, a condition or an atomic wait |
| 0x800000ac0 | `ioctl` | in the GPU driver |
| 0x800000be0 | `mprotect` | changing page protection |
| 0x8000035e0 | `sigprocmask` | |

**The game's main thread** (the busiest thread in every scene since v02.92):

| scene | busy | recompiled PPU code | the emulator's own code | in system calls |
|---|---|---|---|---|
| Sonic the Hedgehog, 3D scene | 90% | 60.4% | 2.7% | 36.9%: `sched_yield` 29.4%, `_umtx_op` 7.2% |
| inFamous, title | 75% | 82.6% | 0.9% | 16.6%: `kevent` 15.7% |
| Tekken 6, Offline Mode menu | 88% | 86.4% | 4.0% | 9.5%: `kevent` 7.5% |
| Tekken 6, Practice fight | 81% | 83.3% | 2.8% | 14.0%: `kevent` 8.3%, `_umtx_op` 5.5% |

- **The emulator's own code is 1-4% of the main thread.** System calls, lv2 objects and hand-offs are not where
  its time goes: it is the recompiled game code. What is left to gain on this thread is in the PPU translator
  ([ppc-ideas.md](ppc-ideas.md)), not around it.
- **inFamous' title is a loop of the game's own**: 60% of the main thread's samples lie in 150 bytes of PPU code
  (0x0041cf98-0x0041d02c, with 0x0041fbd0/0x0041fbe0), next to six SPU threads at 66-72%.
- **Sonic's main thread spins for 29% of its time in `sched_yield`.** Its busy share overstates its work by that
  much; who yields is not known (the sample is the stub; `Sleep Timers Accuracy` is As Host, so it is not the timed
  wait's yield loop in `lv2_obj::wait_timeout`). The sampler would have to keep the caller.

**The RSX thread** is the limit in Sonic only:

| scene | busy | idle (`kevent`) | on top |
|---|---|---|---|
| Sonic the Hedgehog, 3D scene | 88% | - | `memcpy` 20.0%, `run_FIFO` 15.5%, `ioctl` 8.0%, `emit_geometry` 5.9%, `load_texture_env` 4.4%, `_umtx_op` 3.9% |
| inFamous, title | 59% | 28.4% | `run_FIFO` 11.0%, `emit_geometry` 9.1% |
| Tekken 6, Offline Mode menu | 67% | 30.6% | `run_FIFO` 15.7% |
| Tekken 6, Practice fight | 74% | 17.6% | `run_FIFO` 18.4%, `memcpy` 7.9% |

In inFamous and Tekken 6 it now waits for the game. In Sonic a fifth of it is memory copies (the port's own SSE2
`memcpy`, 32 bytes a turn: the amount, not the routine) and 8% is the GPU driver's `ioctl` - whose copies and whose
calls is again the caller's question.

Tekken 6 by the clock no longer finds its menus reliably, and the draw counts the Pro showed are not the base PS4's
(main menu 587-608 draws here, 680-780 there): `tekken_to_offline_menu` in `tools/pgo_train.py` goes by "over 580
after the dialog" and by the change to the Offline Mode menu's count.

### Who is behind it: the call chains the sampler already logs

No new build was needed for the callers: while the hook's profiler runs, the sampler writes a window every 10 s to
`/data/rpcs3/samples.log`, and for every sample inside a system call or a copy routine it keeps the emulator code
addresses it finds on the stack (and for the RSX thread the frame-pointer chain: the inclusive profile).
`tools/samples_log.py` names them with the build's symbols; it counts a stack value as a caller only if a CALL ends
right before it (the sampler takes any value inside the emulator's 128 MiB, data pointers and stale ones included -
unfiltered, the nearest "caller" of the RSX thread's sleep was `glslang::TBuiltIns::identifyBuiltIns`).
`SAMPLE_SECONDS=32 python tools/sample_scenes.py <ip> sonic`, then fetch the log before the next game start.

**Sonic's main thread spins in the wake-up wait after an SPU signal write** - 77% of its samples inside system
calls come from `spu_thread::push_snr <- sys_spu_thread_write_snr`. The game signals its sound SPU thread (CriSr)
2,300 times a second; after a write that has to wake the SPU thread, the emulator waits until that thread has left
its wait - yielding in a loop, for 500 us at most (`g_ps4_snr_wake_us`; "Wait until the thread wakes up (SPU wakes up
immediately on realhW)"). The trace's `snr:` line: 1,500 such waits a second, 217 us on average, **41% of them run
into the limit**. Measured with the per-game file the port already has (`/data/rpcs3/spu-snr-<title ID>.txt`,
"2000 1": the wake-up wait at 1 us), two rounds:

| wake-up wait | Sonic's 3D scene | main thread busy | RSX thread busy | audio line |
|---|---|---|---|---|
| 500 us (default) | 38.27, 38.38 fps | 94% | 89% | 0 late blocks, buffer lowest 55% |
| 1 us | 38.90, 38.83 fps (**+1.4%**) | **65%** | 89% | the same |

A third of a core for 1.4%: the scene is the RSX thread's, the main thread only looked full. Not heard (the audio
line is all there is), no other game tried; the file is gone again. Why 41% of the waits last the full 500 us is
open - the SPU thread may have woken and gone back to the same wait before the loop looked (it compares the wait flag
and the thread's PC, which are then what they were).

**Sonic's RSX thread** (inclusive, frame pointers): `set_begin_end` 57.5%, of which `VKGSRender::end` 35.5% and
`emit_geometry` 16.7%; **`close_and_submit_command_buffer` 13.5%** - `flush_command_queue` 12.0%, most of it through
`do_local_task` (9.4%), `vk::queue_submit` 11.7%, RADV's `ac_drm_cs_submit_raw2` 7.5% (the `ioctl`), and 3.4% waiting
for the recorder thread (`ps4_vkt::wait_seq`). The trace counts 50-90 submits a second at 0.35-1 ms each in that
scene, at 38 frames a second.

**The copies** are named only in part: `vk::sync_dma_impl<true>` (`vk::load_dma`: guest memory copied into the
GPU-visible mirror that texture uploads, blit transfers and de-tiling read from - `VKTexture.cpp`,
`VKTextureCache.cpp`; not vertex data, as this line said at first) is 12.6% of the RSX thread's samples inside
system calls and copy routines in Tekken 6's fight and
4.6% in Sonic, `emit_geometry` and `load_program_env` a few percent - but `memcpy` is 20% of Sonic's RSX thread and
the log shows a tenth of that. `reportWaits` prints the 20 most frequent chains of four addresses, and a copy's
chain differs in its stale tail from the next one's: the sampler has to group by the caller alone. (That is a change
to `port/ps4_sampler.cpp`, run as a test build.)

**Tekken 6's fight**: the RSX thread's samples inside system calls are 58% its own idle wait in `run_FIFO`; the
main thread's are `sys_timer_usleep`-like sleeps (55%) and `sys_event_queue_receive` (26%).

## Who asks for a submit, whole call chains, settings for one start (v02.94's diagnostics)

Three things the v02.93 sampling could not answer, built into the source after v02.93 (emulator tree: `rpcs3/ps4/
ps4_submit_cause.h`, `VKGSRender.cpp`, `VKPresent.cpp`, `System.cpp`, `ps4_main.cpp`, `ps4_hook.cpp`; here:
`port/ps4_sampler.cpp`, `tools/samples_log.py`, `tools/ab_setting.py`).

**Why the RSX thread submits its command buffer** - two trace lines every 5 s, also in the hook's `status`:

    submit causes: 71.2/s = frame end 38.1, requests 30.9, RSX thread's own faults 0.0, zcull hints 0.0, zcull reads 0.0,
                   downloads before a target change 2.2, downloads after a blit 0.0, labels 0.0, hard syncs 0.0, other 0.0
    flush requests: read faults 30.9/s, write faults 0.0, conditional-render hints 0.0, offloader faults 0.0 |
                   the faulting threads waited 41.3 ms/s | render target 0xc0a00000+0x384000 1280x720 format 0x85:
                   154 reads, 0 writes, last at 0xc0a01000 by PPU[0x1000000] main_thread | ...
    (made-up numbers: the lines' shape)

- `submit causes:` counts `VKGSRender::close_and_submit_command_buffer` by who called it: the frame's own submit, a
  request served in `do_local_task`, the conditional-render / ZCULL paths, the two "a download is queued in this
  command buffer" flushes, label releases, hard syncs. The `submits:` line above it counts every `vkQueueSubmit`
  (the secondary command buffers of downloads too).
- `flush requests:` says who posts the requests: another thread's fault on memory whose contents are still on the
  GPU (a section of the texture cache that has to be written back first - the faulting thread then waits for the RSX
  thread's submit, records the download in a second command buffer, submits that and waits for the GPU), or the
  conditional-render hint. Per section, the four busiest: its kind (render target, blit target, ...), range, size and
  format, how often it was read and written, the last address and the thread that faulted. `waited` is the time
  those threads spent in it.

**Whole call chains** - the sampler's log gets `fold` lines for the thread that keeps call chains (the RSX thread from
a game's start; `profiler chains <thread>` hands them to another, e.g. `profiler chains main_thread`):

      412 fold elf 0xf98780 0x139b85f 0x1833ea9 0x139b9ba ...      count, the sample's bucket, six callers

`tools/samples_log.py <log>` prints from them the copy routines by caller (the whole 20%, not the tenth the `wait`
lines showed), and for any function `--callers flush_command_queue,ioctl,sync_dma_impl`: how much of the thread is
under it, through whom it is reached, and where the time under it goes. A caller counts only where a CALL ends
right before the address. Inside a system library's call stub the word at the stack pointer is taken as the
nearest caller (the stub pushes nothing), so `sched_yield` and `ioctl` name the emulator function that called them.

**Settings for one start** - `/data/rpcs3/test-settings.txt`, see docs/pgo.md ("Settings for one start").

**Whether a wake-up wait is over** - the 41% of Sonic's wake-up waits that last the full 500 us (above) have a
likely cause in how the wait decides it is over: `spu_thread::push_snr` loops while the SPU thread's wait flag is
set and its PC is what it was. A thread that wakes, handles the signal and is
back in the same channel read before the writer's `yield` returns shows the same flag and the same PC - the writer
then waits out the limit for something that has happened. Each SPU thread now counts its returns from a wait
(`g_ps4_spu_wake_seq`, a cache line per thread, counted in `spu_thread::wakeup_delay` - not in `get_ch_value`, the
hottest function of the emulator's SPU side, which an edit costs its profile), and the `snr:` line says which it is:

    snr: ... wake-up waits 7512 (217 us average, 3080 timed out - 2950 of those with the thread awake in between;
         0 ended by its wake count) | mailbox: ...                                   (made-up numbers)

The switch **`spu-wake-seq`** (new, starts off: `opt spu-wake-seq on`, or `/data/rpcs3/yes-spu-wake-seq.txt`) ends
the wait when that count has moved since the write. That keeps what the wait is for - the PPU thread goes on once
the SPU thread has woken - where the earlier test (`spu-snr-<title>.txt` "2000 1") simply stopped waiting. If
instead the timed-out waits have the thread still asleep, the switch does nothing and the question becomes why a
wake-up takes over 500 us. (A mailbox write's wait, `sys_spu_thread_write_spu_mb`, has the same loop and is left as
it was: the mailbox read has no such counting point, and it was not what cost the time.)

How it is run (the test executable `causes`: profile-guided + ThinLTO, `~/rpcs3-build/build/rpcs3-t94`; base PS4,
about 17 minutes, no install):

    python tools/push_exe.py 192.168.0.90 causes rpcs3-t94
    python tools/ab_setting.py 192.168.0.90 2 sonic "Video/Multithreaded RSX = true" --exe causes --sample --opt spu-wake-seq
    wsl python3 tools/samples_log.py out/samples-sonic-own-1.log --elf ~/rpcs3-build/oelf/v02.93-causes.elf \
        --threads rsx::thread --callers flush_command_queue,close_and_submit_command_buffer,sync_dma_impl
    python tools/push_exe.py 192.168.0.90 --remove causes

(`tools/sample_scenes.py <ip> tekken --exe causes` samples another game's scenes in the test build and fetches the
log the same way. `samples_log.py` runs inside WSL when the `\\wsl.localhost` share does not answer from Windows.
The symbols of the build that ran on 2026-11-30 are kept as `oelf/v02.93-causes-run1.elf`.)

**Did it crash?** The PS4 keeps its own error history (`/system_data/priv/error/history`, one JSON file per entry,
the last 100, readable over FTP): an application that crashed leaves a `CE-34878-0` entry with a crash report, one
that was closed or quit leaves nothing. `python tools/errhist.py <ip>` lists RPCS3's entries and the system's package
errors with their times (UTC); `--after <entry>` only the newer ones (exit code 1 with a crash report among them).
`ab_setting.py` reads it before and after a run and says what is new. On the base PS4 the newest entry before the
run was `0000029C`, and it still is after it (2026-11-30 05:32:15 UTC, the second v02.93 was installed: an install error `CE-33237-8`
"Package : rpcs3-v02.93.pkg" and a crash report for RPCS3 - most likely the install ending the running v02.92, not
looked into further; the installed package is whole: 120,127,488 bytes, `info` says 02.93).

### The run (test executable `causes`, base PS4, 2026-11-30): what it decided

Sonic the Hedgehog's 3D scene (1,069 draws a frame), two starts with the game's own settings: **37.79 and 38.14
fps** (sd 0.22 / 0.16), PPU main thread 94% busy, RSX thread 89%, the busiest SPU thread 34%, RSX Recorder 20%.
The scene is bound by the RSX thread. Both starts gave the same lines and the same shares to a few tenths.

**1. Who asks for the submits: nobody's memory fault - the frame's occlusion queries.**

    submits: 113.9/s, 1073 us each
    submit causes: 113.9/s = frame end 38.0, requests 38.0, zcull hints 38.0, everything else 0.0
    flush requests: read faults 0.0/s, write faults 0.0, conditional-render hints 38.0, offloader faults 0.0 |
                    the faulting threads waited 0.0 ms/s

Exactly three submits a frame: the frame's own, one requested by a conditional-render hint (`sync_hint(
conditional_render_eval)`: the result of an occlusion query is about to be asked for, so the command buffer holding
the query goes out early) and one ZCULL sync hint (`sync_hint(zcull_sync)`: the game reads a report). No thread
faults on memory the GPU still holds; the earlier guess "a memory read the game does every frame" is wrong.
`close_and_submit_command_buffer` is on the call chain of **13.0%** of the RSX thread's samples (12.8-13.3% over six
10 s windows; ~1.1 ms a submit), 7.9-8.1% of the thread inside the kernel's submit call itself (`ioctl` under
`ac_drm_cs_submit_raw2`). Two of the three exist only to have query results early.

**2. Whose the copies are: vertex data.** The copy routines are 19.9 / 20.1% of the RSX thread:

    15.7 / 15.8%   memcpy <- VKGSRender::emit_geometry <- VKGSRender::end        the vertex data of each draw
     1.5 /  1.7%   memcpy <- vk::sync_dma_impl<true> <- vk::upload_image         texture data into the GPU-visible mirror
     1.0 /  1.0%   memcpy <- VKGSRender::load_program_env                        transform constants
     0.4%          memcpy <- rsx::nv308a::color::impl;  0.3% load_program;  the rest below 0.3% each

So "passthrough DMA" (the GPU reading the game's memory directly, which the GNM winsys cannot do) would save 1.5-1.7%
at most: not worth the winsys work, dropped. The copies that cost are the per-draw vertex uploads.

**3. Multithreaded RSX in Sonic: could not be measured - it stood still, and why.** Both starts with
`Video/Multithreaded RSX = true` showed no picture (0 draws, 0 fps after 326 s; no crash: the console's error history
got no entry). The sampler's log of each: the RSX thread 100% in `vk::wait_for_fence` (`fence::wait_flush`: it waits
for a submit the offloader is to do) under `frame_context_cleanup <- flip <- shader_loading_dialog_native::
update_msg`, the offloader 100% asleep in a lock wait (`shared_mutex::imp_lock`). The code says why: with
Multithreaded RSX the frame's present is a job of the offloader (async present, v02.33), done under vk's global
submit lock (`VKGSRender::renderctl`, `rctrl_ps4_present`); Sonic runs with frame generation
(`framegen-BLUS30008.txt`), whose own submit inside that present (`ps4_fg::submit`, v02.18) takes the same lock -
which is not recursive. The offloader waits for itself, the RSX thread for the next frame's submit queued behind
it. **Multithreaded RSX with frame generation has stood still at the first presented frame in every version from
v02.33 to v02.93** (nobody ran the two together: Multithreaded RSX is off by default, frame generation is per game).
Fixed in the emulator tree after the run (`ps4_fg::presenting_under_submit_lock`: the present job names its thread,
and `submit` leaves the lock alone on that thread) - not yet run on a console. Whether Multithreaded RSX helps a
scene whose RSX thread spends 15.7% copying vertex data is still open.

**4. The wake-up waits: confirmed, and `spu-wake-seq` ends them.** Live A/B in the scene (20 s phases, on / off /
off / on; the counts are per 5 s report):

    off:  wake-up waits 7,455-7,746 (210-213 us average, 3,014-3,133 timed out - every one of those with the thread
          awake in between; 0 ended by its wake count)
    on:   wake-up waits 9,382-9,630 (11-12 us average, 0 timed out; 6,421-6,558 ended by its wake count)

    off:  38.3 / 37.9 fps    PPU main thread 93-94% busy    RSX thread 89%    all SPU threads 34%
    on:   38.5 / 38.4 fps    PPU main thread 65% busy       RSX thread 89%    all SPU threads 33-34%

Every wait that ran into the 500 us limit was a wait for a thread that had long woken (610 a second: 0.3 s of the
main thread per second spent yielding for nothing). With the switch on none times out, the average wait falls from
212 to 11 us and the main thread is **28 points less busy**. The frame rate moves by +1.0% only, because this scene
is bound by the RSX thread, not the main thread. What it gives where the main thread is the limit is not measured
yet - that, and a check that no game loses with it, is what stands between the switch and being the default.

**The tooling in its first run.** The submit counts, the flush-request line, the whole call chains and the test
settings (applied, named in `info`, the file read and deleted) all worked. Three things did not:

- The test settings were not taken back when the hook's `quit` stopped the game: `info` still named them at the
  game list. That stop (`GracefulShutdown(false)`) does not ask to quit RPCS3, so the take-back in `try_to_quit` was
  never reached. Fixed in the emulator tree: the stop callback (`on_stop`) takes them back, however the game ended.
  (Nothing reached a config file: saving takes them back first.)
- `samples_log.py --callers` counts a function only where it is among a sample's six nearest callers: for a function
  high up the chain (`close_and_submit_command_buffer`: 5.3% by `--callers`, 13.0% by the frame-pointer chain) the
  total is the `incl` line's; `--callers` is for the split by caller and by callee.
- The PC, not the console, ended the first attempt: 14 minutes in, `time.sleep` failed with `WinError 1450` -
  another program had the PC at its commit limit (117.6 of 118.7 GiB). `ab_setting.py` now waits anyway when
  `time.sleep` fails, and `--skip <n>` goes on with a run that was cut short (the remaining three starts were run
  that way an hour later).

## A game's fatal error that took the app down: random numbers, and a stack scan (v02.93, base PS4, 2026-12-01)

The user: "emulator crashed trying to run a game". What the console had kept (all read over FTP, nothing started):

    python tools/errhist.py 192.168.0.90 --after 0000029C
    2026-11-30 15:41:07 UTC  0000029D  CE-34878-0 RPCS00001  CRASH REPORT   (see "The other entry" below)
    2026-11-30 23:43:28 UTC  000002A1  CE-34878-0 RPCS00001  CRASH REPORT   <- this one

`/data/rpcs3/boot-trace.log` (the installed v02.93, profile-guided + ThinLTO): ASURA'S WRATH (BLUS30721), its first
start - 1,054 s of compiling, the game running from 1,140 s - and at 1,228 s:

    FATAL SIG: PPU[0x1000000] Thread (main_thread) [liblv2: 0x01be6574]Thread terminated due to fatal error:
        sys_ss_random_number_generator(): Failed to generate pseudo-random numbers (in file .../lv2/sys_ss.cpp:150)
    Segfault reading location 00000007eedf8000 at 00000000013763dd.   Thread id = 303785.

RPCS3.log just before it: the game reads `/dev_flash/data/cert/CA01.cer` ... `CA39.cer` (its SSL start-up) and calls
`sys_ss_random_number_generator(pkg_id=2, buf=*0xd0040488, size=0x40)`. Two faults, one after the other.

**1. No random numbers for any game (every version of the port, v01.00-v02.93).** The call opens `/dev/urandom`
through `fs::file`. Upstream's optical drive support (#19233, 2026-08-31: in the port's base from the start) asks of
every path under `/dev/` whether it is an optical drive, and its rule for "the BSDs" - which the PS4 build falls
under - is "any character or block device" (`is_optical_device_node`, Utilities/File.cpp). `/dev/urandom` is a
character device, so `fs::file` treats it as a drive, asks for the disc's size (`lseek` to the end: 0), concludes "no
disc" and reports "no such file". The syscall then throws. The device itself is there and readable (`crw-rw-rw-` in
an application's sandbox). The same fault is upstream's on FreeBSD; nobody ran into it on the PS4 before because
none of the games tried so far asks the system for random numbers.

Fixed in the emulator tree (v02.94): on the PS4 no device node is an optical drive (`is_optical_device_node`), and
`sys_ss_random_number_generator` takes its numbers from the kernel's generator directly (`getrandom()`, the port's
own in `port/ps4_random.c`: the `kern.arandom` sysctl, which the C++ library's `random_device` already uses) - no
file to open. Every start now says in the trace whether both ways work:

    random: the kernel's generator ok, /dev/urandom through fs::file ok

**2. The fatal error's own handling crashed, and so did the crash report.** A game thread's fatal error is not
meant to end the app: `ps4_game_thread_died` (ps4_main.cpp, v02.19) starts a thread that writes the error to
`last-error.txt` and restarts the app to its game list, which shows it. `crash.log` of this crash:

    === signal 11 (code 2), fault address 0x7eedf8000
    rip 0x13763dd elf 0xf763dd [__wrap_open], rsp 0x7eedf7db0, rbp 0x7eedf7eb0
      [rsp+0x1d8] 0x1b15a8   [the thread start of ps4_game_thread_died's lambda]

`__wrap_open` (port/ps4_crashlog.cpp: every `open()` is recorded with the code addresses that opened it) scans 400
words up from its frame for five code addresses. That thread is a few frames deep - link-time optimisation had
folded the lambda, `fs::write_file` and `fs::file` into one frame - so 42 words above the frame the stack ends, with
fewer than five code addresses on the way: the scan read the first page past the stack. The crash handler then
scanned 2,048 words up from the stack pointer, ran off the same stack, and its guard against a crash inside the
report ended the process (`_exit`) - before the other threads' stacks were written and without a restart. The PS4
showed its error screen. On the console: `last-error.txt` with 0 bytes (created by the `open()` that then crashed).
The heap sampler had the same fault once (v01.46, `stackEnd()` in ps4_runtime.cpp); its bound was never given to
the three scans in ps4_crashlog.cpp.

Fixed (port, v02.94): every scan of a stack for code addresses stops at the end of the thread's stack
(`ps4_stack_words_known`: each thread notes its stack's bounds when it starts; without them a scan stays inside the
page it starts in). Since the path only shows itself at a real fatal error, the hook can now walk it on purpose:

    python tools/ps4hook.py --ip <ip> fatal-test     (a game has to be running)

logs a fatal error that is none: the app should restart to the game list and show "<game> stopped with an error:
fatal-test ...". On v02.93 the same would crash as above.

**The other entry (`0000029D`, 2026-11-30 15:41 UTC) was this project's own doing.** The "causes" run's cleanup
started Sonic in the installed executable and sent the hook's `quit` (trace: `remote: quit` at 24.8 s, `vulkan:
swapchain released: flips drained, screen blanked`, `emulation stopped`, then `stall: no frame presented for 10 s`
and `60 s`). `quit` stops the game without asking to quit RPCS3, so nothing brings Big Picture back: the app idled
with a blank screen - not "at its game list", as the hook's `info` (state `stopped`) had been read. Six minutes
later the process ended (the trace stops at 365.8 s; no crash record of the app's own, so it was ended from
outside) and the console logged a crash report in the same seconds. Who ended it is not known.

So a scripted run now hands the console back: the hook's `menu` (v02.94) restarts the app into the installed
executable's game list, and `pgo_train.to_menu(ip)` sends it at the end of a run - to an executable older than
v02.94 it sends a `boot` of a path that does not exist instead, which ends in the list as well (the app restarts,
the boot fails, Big Picture stays). `ab_setting.py` ends with it. The remote command list in ps4_main.cpp said
"quit: end the game (back to Big Picture)"; it now says what `quit` leaves.

State on 2026-12-01: both fixes and the two hook commands are built as the test executable (`rpcs3-t94`, profile-
guided + ThinLTO; the functions that lost their profile through the change are `fs::file`'s constructor,
`fs::is_optical_raw_device`, the syscall and the remote command handler - none of them hot).

**v02.94 is the package with both fixes** (2026-12-01; 120,127,488 bytes, md5 b369cdb391052e561b9dd79f5f3c2d16, its
executable 1dd59b3a0f346c90183bca011683c401; in `/data/pkg` on both consoles in place of v02.93's, put there by
`tools/push_pkg.py`, which reads the upload back and compares it before the package gets its name). It is the
normal build folder's build (profile-guided + ThinLTO) of the test executable's source plus one line: the game list
removes an empty `last-error.txt` - the one this crash left would have stayed for good, and the Boost Mode tip
keeps away while the file exists.

**It was packaged without having run on a console**: offered the ten-minute check first (ASURA'S WRATH past the
call, `menu`, `fatal-test`, all in a test executable), the user chose the package. What was checked is on the PC:
the syscall calls ps4_random.c's `fill` and copies the bytes out, the three scans hold the bound (the thread's
stack end from its TLS, else the page), each checked function makes the calls it makes in the test executable, and
the segments are the same as the test executable's. So the first start of v02.94 on a console is the test. What to
read after it: the boot trace's `random:` line (both `ok`), and in ASURA'S WRATH whether `cache/RPCS3.log` goes on
after `sys_ss_random_number_generator` - the game stopped there 20 minutes into its first start, most of it
compiling, and what comes after that call has never run on the PS4.

Also new to an installed build with v02.94: the submit-cause counters and the `spu-wake-seq` switch (starts off;
both ran on the base PS4 as a test executable on 2026-11-30), and the fix for Multithreaded RSX with frame
generation together with the test settings' take-back at a stop (never run on a console).

## Out of memory in a first compile: 1.2 GiB to link one object, and three heaps for three small requests (v02.94, base PS4, 2026-12-01)

Reported as "app just crashed while compiling ppu", hours after v02.94 was installed. The console's error history
has it as `000002A8` (2026-12-01 03:32:17 UTC, CE-34878-0 with a crash report); the boot trace says v02.94, Dark
Sector (BLUS30116), its first start - 968,687 blocks to compile on seven threads - and 979 s in:

    std::terminate in thread 'PPUW.1.5': St9bad_alloc: std::bad_alloc

The `random:` line of that start reads `the kernel's generator ok, /dev/urandom through fs::file ok`, and the empty
`last-error.txt` is gone: the two things v02.94 was made for work as far as a start shows them.

**What the trace shows.** The performance line gives the heap every 5 s (`heap N MiB in use (+k overflow)`):

- 410-490 MiB for most of the compile;
- twice it climbs, from 476 s and from 932 s: by 330 MiB over a minute, then by a gigabyte within seconds -
  814 MiB at 541.6 s, 1,848 MiB at 546.6 s with overflow heaps 1 to 4 mapped (256 + 512 + 512 + 256 MiB), 479 MiB
  ten seconds later, the four heaps given back at 591 s;
- the second time overflow heap 1 is mapped at 952.6 s, and then heaps 2, 3 and 4 at 978.422, 978.452 and
  978.495 s - for a memalign of 2,600 bytes, one of 4,096 and a malloc of 3,272, by three different threads. At
  978.535 s a fourth thread's malloc(3272) gets `heaps full and no direct memory to spare for another overflow
  heap`, and the report under it says heap 2 holds 96 MiB of its 512 and heaps 3 and 4 nothing. The allocation
  failed with 1.2 GiB free in heaps mapped a tenth of a second before.

Two faults, and the second only matters because of the first.

**1. One object file takes 1.2 GiB to link.** RPCS3 compiles a game's executable in parts, and per JIT instance one
part also carries `__resolve_symbols` with a table of every function of the instance. RPCS3.log has the two:
`{PPUW.1.6} LLVM: 484074 functions generated (code_size=0x18ff0, num_func=5490, ...)` at 8:01 and `{PPUW.1.3}
LLVM: 443103 functions generated (... num_func=2571 ...)` at 15:33 - the two climbs, and the threads named in the
heap lines. The compile thread then loads the object it has just made (MCJIT does), and LLVM's linker,
RuntimeDyld, keeps a list of relocations for every symbol another object defines until it applies them:
`ExternalSymbolRelocations`, a `StringMap<SmallVector<RelocationEntry, 64>>`. Sixty-four entries of 40 bytes
inside each list: 2,584 bytes a symbol before its name (measured with LLVM's own headers) - the requests of 2,600
bytes in the trace, and the heap profile's site `StringMap<SmallVector<RelocationEntry, 64>>::try_emplace_with_hash
<- RuntimeDyldImpl::addRelocationForSymbol`. 484,074 symbols with one relocation each: 1.2 GiB for three seconds.
The slower climb before it is the module itself: by the heap profile the declarations (46 MiB) and their
arguments, which the verifier makes real (120 MiB); the rest of its 330 MiB is not broken down.

ASURA'S WRATH's first compile on v02.93 (981,498 blocks) shows the same two climbs, at 506-534 s and 937-963 s:
every game with a large executable does this, once per JIT instance, in its first compile. The load of the 225
finished objects afterwards mapped no overflow heap - my reading: there the resolver's object comes last and the
other objects' symbols are known by then.

Fixed in LLVM (`scripts/patch-llvm-ps4.py`, applied by `scripts/build-llvm.sh`): one entry inside the list
instead of 64, 64 bytes a symbol - about 45 MiB where it was 1.2 GiB. Nearly every symbol has one relocation; a
list with more grows as any vector does.

**2. Three overflow heaps for three small requests.** A thread that finds every heap full waits for the lock of
`addOverflowHeap` (port/ps4_runtime.cpp) and must then know whether another thread mapped a heap in the meantime.
It compared `g_overflowCount` - which only grows when a heap takes a new slot. The first climb's four heaps had
been given back; the second climb's took their places, the count stayed 4, and each thread in the queue mapped a
heap of its own: 1,280 MiB of direct memory for 10 KB. The fourth found 284 MiB left, not enough for a fifth heap
and the 192 MiB kept back for the game, and its allocation failed. ASURA'S WRATH on v02.93 had mapped heap 4 the
same way, 29 ms after heap 3, and got away with it. Fixed: `g_overflowMapped` counts every heap mapped, in any
slot, and that is what the waiting thread compares.

And a last resort for the day the heaps are really full: instead of "no" at once - which ends the app, since LLVM
aborts and `operator new` throws into code built without exceptions - the caller is told to try the overflow
heaps again, 2 ms later, for up to 3 s (`waitForMemory`; not for blocks over 16 MiB, and then not again for a
second). A compile burst gives back in seconds what it took, and a heap can look full for a moment only while
another thread's failure report tries how large a block it still gives.

**The profile trap again, silent this time.** The first version of the last resort called a helper from
`overflowAlloc`. That made `overflowAlloc` a function with two callers; the compiler had folded it into `malloc`,
`calloc`, `realloc` and `memalign` before it counted their branches only because each copy had one. Without it
their control flow no longer matched the profile, all four lost it - and the build log had no "hash mismatch" line
(for the port's files none appears; `grep -c "hash mismatch"` said 0). It showed in the executable:
`__wrap_malloc` 510 bytes instead of 8,389, with none of dlmalloc folded in. What sees it for certain is the
object itself, which is bitcode in a ThinLTO build:

    llvm-dis-21 <build>/rpcs3/ps4/CMakeFiles/rpcs3_ps4.dir/home/<user>/rpcs3/port/ps4_runtime.cpp.obj -o x.ll
    grep "^define .*@__wrap_malloc(" x.ll      (!prof ... = kept; !annotation "instr_prof_hash_mismatch" = lost)

So the wait lives behind `addOverflowHeap`, which was never folded in (four callers), and `overflowAlloc` only got
a load in a straight line. v03.00's four have their counts (`__wrap_malloc`: entered 140,965,326 times in the
training run) and their sizes of v02.94 to the byte, one of them plus one.

**The LLVM rebuild did more than asked.** One header changed; ninja recompiled 1,196 of LLVM's objects (746 it
left as they were) and archived 78 of its 100 libraries again, 8.5 minutes: the build folder's `.ninja_deps` was
cut short ("premature end of file; recovering") and it no longer knew what those objects depend on. They are the same code as before -
the same compiler package (clang 21.1.8-6ubuntu1, installed 2026-09-30, before the first build of 2026-10-09), the
same flags (build.ninja), no header of libc++ or OpenOrbis changed since; four files of the libc overlay did
(signal, mman, elf, fpu), none of which lays out a class of LLVM's. I had run ninja directly instead of
`build-llvm.sh`; the toolchain file's defaults are what `toolchain/env.sh` sets, so the configuration is the same.

**v03.00** (2026-12-01; package 120,127,488 bytes, md5 cb46856226b1ffefbb6509970a06c318, executable
ad19801770cddd6e4a277150f82fd7f7; on both consoles in place of v02.94's) is v02.94's emulator source with the
patched LLVM and the allocator change. Checked on the PC: the executable's RuntimeDyld has the lists with one
entry (`SmallVector<llvm::RelocationEntry, 1u>` in five symbol names, `64u` in none), `addOverflowHeap` ends in
the wait, the four allocation functions as said, the segments are v02.94's. **Not run on a console.** What to
read after Dark Sector's next start on it - 208 of its parts were compiled when v02.94 ended, the second
resolver part was not: the heap figure of the performance lines while the rest compiles (a climb of some hundred
MiB, not of a gigabyte), and no `heaps full: overflow heap` lines a few milliseconds apart.

## Dark Sector on v03.00: the compile got through, then a network error (2026-12-01)

Two results of the start after v03.00 was installed (boot-trace-prev.log, 04:18 UTC):

- **The compile.** The 7 parts left of v02.94's run compiled in 10 s, with one overflow heap (256 MiB) mapped
  once - no burst and no heaps mapped milliseconds apart.
- **A new error 282 s in**, with the game at 24 fps (SPU thread and an SPU compiler near 98%, the PPU main thread
  85%):

      FATAL SIG: Network P2P Thread Thread terminated due to fatal error: sys_net get_last_error(is_blocking=0,
      native_error=4): Unknown/illegal socket error (... sys_net_helpers.cpp:99, in 'convert_error') (errno=4=Interrupted system call)

  The fatal-error path of v02.94 handled it: the app restarted to the game list and showed the error, with no
  crash report in the PS4's error history. That is the first time that path ran for real.

**Cause.** errno 4 is EINTR. The port's perf monitor signals every thread every 5 s (SIGUSR2,
port/ps4_sampler.cpp). The handler is installed with SA_RESTART, but the kernel never restarts `poll()`, and
RPCS3's P2P thread waits in `poll(fds, n, 1)` all the time once a game opens a P2P port. `convert_error` has no case
for EINTR ("TODO: We don't currently support EFAULT or EINTR") and throws. Desktop RPCS3 sends its threads no such
signal, so upstream never meets it. Any game that opens a P2P port (online or local multiplayer code, often
started without the player asking) was exposed, a few seconds to minutes after the port opened.

**Fixed in v03.01** (emulator tree 8c69cff46). On the PS4, `convert_error` turns EINTR into "would block"
(`SYS_NET_EWOULDBLOCK`): a non-blocking call reports it to the game, which tries again; a blocking one returns to
RPCS3's poll thread, which is how it waits on sockets anyway. The P2P thread's `poll()` polls again on EINTR
without logging an error. Package md5 8a1cb2b0905f2f262241f5e03afd78ba, executable
45eb58a6e40a47b2f039e4aab6bb98f6, on both consoles in place of v03.00's. Only `convert_error` and the P2P thread
lost their profile (neither is hot). **Not run on a console.**

## Audio stutter in a game below full speed: time stretching hunted (Dead Space 3, v03.01, 2026-12-01)

The user: "there is another problem we did not tackle last time, which is the audio stuttering". Dead Space 3
(BLUS31053) on v03.01, base PS4, 22 minutes; gameplay at 17-19.6 fps.

**What the logs show** (RPCS3.log; boot-trace "audio:"):
- PS4AudioOut: `58-128 of 1876 grains short (250-680 ms of silence inserted in 10 s)` every 10 s during gameplay,
  none in the menus (30 fps there): 6-12 gaps of silence a second. That is the stutter.
- cellAudio mixed ~1,300 game blocks every 10 s instead of 1,875: the game writes its sound at its own pace, 69%
  of real time, a frame's worth at a time (a burst every ~50 ms).
- Time stretching (on, Disable Sampling Skip off: the PS4 defaults) should slow the output to that pace. Its PS4
  control (`audio-smooth-stretch`, v02.39: -10%/-5%/+5% from the 250 ms average fill) changed speed 30-36 times
  every 10 s between 0.5 and 1.0, and the buffer still hit 0%.

**A model** of the loop (`tools/sim/audiosim.py`: cellAudio's period pacing and its wait for the game, SoundTouch's
40 ms sequences, the 5.33 ms output grains, a game writing bursts at 19.6 fps) gave the same: ~100 dropouts and
~25 speed changes every 10 s, slowest 0.6. A fixed speed 5% under the game's pace gave ~3. A bigger buffer or
shorter SoundTouch sequences did not help; counting SoundTouch's unprocessed input in the fill made it worse. So
the speed has to come from the game's pace, not from the fill, which swings from empty to full with every burst.

**`audio-pace-stretch`** (v03.02, emulator tree fe0d87cdc; switch bit 50, on): every 250 ms, over the last 2 s,
the blocks the game delivered per block of real time is its pace. When cellAudio had to wait for the game in that
time (over 5%), the speed is the pace less 5%, changed only when 4% off; when it did not and the buffer holds
1.8 times its target, +1% a step (the game got faster); nearly dry, -3%. In the model, no dropout in the last 10 s
of 60 s runs at 45%, 60%, 69% and 93% of full speed (before: 36-92), 2-4 speed changes every 10 s, full speed
untouched, and it follows a game that speeds up or slows down. The 10 s `PS4 stats` line in RPCS3.log now also
says `now <speed>; game pace <p>, waited for it <n>% of the time`. `opt audio-pace-stretch off` (hook) is the
v02.39 control again, live.

Not run on a console (package md5 33b91f0fb3529b20b2590962d594c831, on both consoles). What tells after a
session: the `grains short` lines (want few or none in gameplay), the `PS4 stats` speed changes (want a handful)
and the speed settling near the pace. Sound in a slow scene plays slower - at the game's pace - instead of with
gaps; that was the intent of v02.38/39 too.

Ghost of Sparta: its sound in the same run was in time (1,875 blocks every 10 s at 60 fps) apart from two load
moments; its cutscene stutter is more likely the SPU code compiling while it plays (Mega blocks, its own section
in memory `rcps3-gow-ds3`).

### On the console (2026-12-01, base PS4, Dead Space 3's title scene, test executables from /data): v03.03

The user gave the console over ("take control"). The title runs at 14 fps at first (pace 0.52), then at 21-22 fps
(pace 0.70-0.78) with music: a slow-sound scene without touching a save.

- **v03.02 as installed:** steady speed (0-1 changes every 10 s, no dropout after the first seconds) - and the
  buffer at 6-10 times its target, the sound up to half a second late: 5% under the pace for good fills the
  buffer for good. Then the scene got faster and `waited for it 0%` with `game pace 0.76`: cellAudio no longer
  waited for the game at all. RPCS3 holds "nothing written is expected" for a while after one skipped period,
  every further gap renews the hold, and each late block was replaced by silence at once - a quarter of the
  sound, counted by nothing.
- **v03.03** (emulator tree 440b47b2e): the speed is the pace plus 3% for each target's worth of buffer above
  three times the target (-5% to +4%), changed when 3% off; a period no port was written for is waited for while
  the game has delivered sound within the last 32 periods; the `audio:` line counts `silence without a wait`.
- **Live A/B, same scene, 45 s windows, new / old / new / old** (`opt audio-pace-stretch on|off`):

  | | dropouts per 10 s (PS4Audio grains short) | speed changes per 10 s | fps |
  |---|---|---|---|
  | new | 8, 9, 4 / 13, 9 | 18-25 | 21.2-22.4 |
  | old (v02.39) | 78, 70, 61, 79 / 85, 65, 67, 79 | 32-36 | 20.0-20.8 |

  About eight times fewer gaps; the frame rate 1.5 fps higher with it in both rounds (not looked into).
- **Not solved:** 4-13 gaps every 10 s remain and the speed still moves ~22 times every 10 s (0.67-0.89 around a
  pace of 0.72-0.77). Six parameter sets tried live (a test build read them from a file): a slower fill average,
  a wider dead band, a 4 s pace window, a larger buffer target, a wider margin - none better than the base
  (9.5 gaps; the others 10-44). The model (`tools/sim/audiosim_pace.py`, with a wandering pace) had said a larger
  target would bring it to ~0; the console did not agree - the model's game is too regular. Next to look at: why
  the measured wait for the game swings between 1% and 46%, and the speed above the pace that follows.
- v03.03 package md5 eba6551e70bda442760ba3fde4df1609 on both consoles; the installed version is still v03.02
  (the buffer bloat). Console left at its game list, test executables removed.

### v03.04: one law, no dropout (2026-12-01, base PS4)

v03.03 on the console still flipped every ~10-20 s between two states (`waited for it` 0-9% with the speed up to
0.84, then 25-41% with 0.67; pace 0.70 or 0.76-0.80): with the buffer over its target cellAudio lengthens its
period (up to 1.2 block periods), so it asks the game for less than real time and the game keeps up - which the
control took for "the game got faster" and answered with +1% a step until the buffer ran dry.

A test build with the law's parameters and three laws read from a file, 40 s each in the 21 fps scene:

| law | dropouts per 10 s | speed changes per 10 s |
|---|---|---|
| v03.03 | 9.7 | 19-30 |
| one law always, the fill it steers to from the wait share (two parameter sets) | 3.7 / 2.7 | 8-10 |
| one law, that fill from the pace, cellAudio's period not lengthened (three sets) | 0 / 0 / 0 | 8-12 |
| the same with a target of twice the buffer and 2% steps | 0.7 | 15-19 |

**v03.04** (emulator tree 55854b138) is the third: speed = min(pace, 1) + 3% per target of fill around 1 target
(pace >= 0.97) to 3 targets (pace <= 0.90), changed when 3% off; the period is not lengthened while the fill is
under 1.5 times that. Run as built for the package, Dead Space 3's title, 3.5 minutes: after the first 10 s of
sound (110 short grains while the speed finds the pace) **no short grain at all**, 5-13 speed changes every 10 s,
lowest fill 61-223% of the target, in the 14 fps part (pace 0.52-0.54) and the 21 fps part (0.71-0.77). Package md5
de053d642fceec42aa5642a11d8d5ce9 on both consoles. Not run with a game at full speed.

## Dead Space 3's frame rate: the SPU float code's corner-case handling (2026-12-01, base PS4, v03.03)

`tools/ds3_perf.py` (the title scene's 3D part, 140-230 s after a boot-direct, no presses) and `tools/ds3_live.py`.
Two starts each unless said; the game's own settings gave 21.51 and 21.62 fps.

| | fps | |
|---|---|---|
| own settings | 21.51, 21.62 | ears SPU threads 66% each, Job Manager SPU 90%, RSX 56%, main 38% |
| SPU loop detection on | 8.76, 8.73 | |
| Max SPURS Threads 5 | 21.66, 22.12 | (the game has five ears kernels) |
| **SPU XFloat Accuracy Relaxed** | **27.47, 27.73 (+28%)** | ears 57% each, RSX 68%, main 45% |
| SPU Block Size Giga | - | fatal: `Verification failed` in the Job Manager SPU thread, 72 s in (one start) |
| Job Manager SPU thread at priority 690, live | 21.0 against 21.5 | it went from 90% to 99% busy: it polls |

The profile (`out/ds3-profile/`): the Job Manager SPU thread 90% in translated code and never waiting, each ears
thread 58% in translated code (one function, 0x04200: 34%) and 33% waiting, main thread 68% waiting, RSX 49%.
0x04200 is vector float code (of 482 instructions: shufb 97, fm 45, fma 31, fs 28, fa 27, fi 14, cfltu 12,
frsqest 10). So the frame waits for the ears jobs, and the Job Manager only looks like the limit.

What "Approximate" (RPCS3's default) costs there, in SPULLVMRecompiler.cpp: `fm` = the product ANDed with
(a != 0) and (b != 0), two compares and two ANDs on top of one multiply, so that 0 times a huge value is 0 and not
NaN; `fma` = two compares, an AND and a blend on top of multiply and add; `fs` clamps its second operand (two
integer minimums); `fnms`/`fms` clamp both operands. Relaxed leaves them out. The setting is a diagnostic here:
the general questions are (1) Relaxed as the PS4's default, with the config database's per-game values still on
top (the user's decision; what it breaks is not known), and (2) making Approximate cheaper where the operands are
known to be finite - which the translator already tries (known FP classes, not-NaN hints) and where the gain is
some part of those 28%.

### Which part of Approximate costs it, and what an identical-result change gets (2026-12-01, base PS4)

A test build read a bit mask from `/data/rpcs3/xf-test.txt`: each bit made one group of SPU float instructions
translate as in Relaxed while the setting stayed Approximate (`tools/ds3_perf.py --exe <name> "file:xf-test.txt=<n>"`,
one start each; that build's baseline 21.10 fps).

| group switched to the Relaxed form | fps | |
|---|---|---|
| none | 21.10 | |
| 8: frest / frsqest + fi (the bit-exact estimate: table lookup per lane, integer interpolation) | 23.98 | +14% |
| 3: fm's zero masks and fma's zero select | 21.97 | +4% |
| 4: fs / fms operand clamps | 21.21 | - |
| 16: fcmgt | 21.72 | - |
| 11: estimates and masks | 27.55 | +30% |
| 15, 31 | 28.04, 27.64 | (Relaxed itself: 27.5, 27.7) |

Two groups hold all of it and are worth far more together than apart. Compiled for btver2 on the PC (`llc -O3`,
scratchpad `xf/`), one Approximate reciprocal estimate is 49 instructions where Relaxed has one `rcpps`; a `fm` is 5
instead of 1, a `fma` 6 instead of 2. My reading of the superadditivity: Jaguar's reorder window is 64 entries, and
these sequences fill it, so independent work cannot overlap; shortening one group alone leaves the other blocking.

**Identical results: tried, no measurable gain.** The estimate's shift by 8 or 9 (`(base - ymul) >> (comparison +
9)`) has no per-lane form without AVX2 and became 4 single shifts and 7 shuffles/blends; as two constant shifts
and a select the estimate is 38 instructions (emulator tree 539bb0b40, v03.05; bit-identical on 30 million inputs,
`xf/eq.sh`). On the console, alternating with the installed build: 21.55 and 21.07 fps against 22.08 and 22.36 -
and against 21.10 for the test build without the change: nothing measurable. No shorter form of fm's and fma's
masks gives the same bits in every case (the sign of a zero product, 0 times a non-finite value, a signalling
pattern in the addend each rule one candidate out). So the +30% is only reachable by changing results: the
estimates and the masks together, which is what Relaxed is. Whether Relaxed becomes the PS4's default (per-game
database values on top) is the user's decision, and it wants a look at other games first.

**A cost of v03.04's audio law seen on the way:** the builds with it (the test builds above, v03.04, v03.05) ran
this scene at 21.1-21.6 fps, the installed v03.03 at 21.5-22.4 in the same sessions, and the law's own tuning run
had shown 20.7-21.0 against 21.8: about 3% of the frame rate, for no output dropouts instead of 3-24 every 10 s.
The law keeps cellAudio's period from lengthening, so the game's sound threads are asked for every block on time.

## The Vulkan driver at ps4-kit's level (v03.06, 2026-12-01; built and packaged, NOT run on a console)

RPCS3's Mesa copy had stopped at the 13 PS4 patches Crema's tree had when `seed-build-tree.sh` copied it; ps4-kit's
Mesa branch is the same 13 plus 21 more (a plain fast-forward: `scripts/sync-mesa-kit.sh`, the old state keeps the
tag `pre-kit-sync`). What the 21 are, for RPCS3:

- **Pipeline switches** (kit patches 0028 and 0032, `radv_cmd_buffer.c`): a switch between two pipelines no longer
  binds every stage, emits every shader register, prefetches every shader and marks all descriptor sets and push
  constants dirty - only the stages whose shader changes. The kit's test app measured a switch at +1.9 us of CPU per
  draw over a plain draw (0.47 us) on a base PS4 before 0032; on the PC bench 0.246 -> 0.068 us for a same-shader
  switch. RPCS3 switches pipelines for state changes around the same shader pair all the time. Behind the switch
  **`radv-pipeline-switch`** (bit 51, on; `ac_ps4_set_options` bit 2 -> `ac_ps4_full_pipeline_switch`, this repo's
  one Mesa patch in `patches/mesa`): off = all of upstream's work at every switch, so `tools/scene_ab.py` can measure
  it live in one start (`scene_ab.py <ip> main infamous 30 3 "opt radv-pipeline-switch on" "opt radv-pipeline-switch
  off"`). Expected: a few percent of the RSX thread in scenes it limits (the driver was 12.6% of it), nothing where
  SPU code limits. **Not measured**: the user wanted the package only.
- **Wait-only queue submissions** (no command buffers, only waits) wait for their sync points to be submitted
  instead of exporting a sync file (0029). The GNM layer answers that export with ENOSYS, and RADV then reported the
  device lost: a real fix for any path of the renderer that submits waits alone.
- **Opt-in, unused by RPCS3 so far:** `VK_PRIMITIVE_TOPOLOGY_META_QUAD_LIST_PS4` (12: the GPU's own quad lists) and
  big-endian index types (`(VkIndexType)0x7fc50001/2`: the GPU byte-swaps indices as it fetches them). RPCS3 turns
  quads into triangle indices and swaps index data on the CPU; using these two is renderer work, not done.
- **No effect on RPCS3's renderer:** typed vertex fetches aligned to their element size (RPCS3 fetches vertices
  through buffer views, not vertex input), geometry shader ring sizes and their probe, tessellation (the factor ring
  at the system's fixed address 0xFF0000000 - the GNM layer here maps it when RADV first asks, never at start),
  placed memory maps (Wine; stubs here), the Mesa disk cache patches (the disk cache stays off in this build), the
  flush-after-every-draw diagnostic (`ac_ps4_flush_all_draws`, one test of a global per draw).
- **The driver's cache identity** now also holds the GPU address window and the vertex fetch rule, and the build id
  is the Mesa tree's new commit: every game's `cache/vulkan/<title>-<window>.bin` is refused once and written anew
  (`VKPipelineCompiler.cpp` starts empty when the driver refuses the file) - a first session of driver shader
  compiles per game, as after any driver change.

Not taken: the kit's GNM layer file. `port/mesa/ac_ps4_drm.c` keeps its own state (video memory sizes, the Pro's
clock, submit options, the GPU address window fix); from the kit's it got only what the newer driver calls -
`ac_ps4_tess_factor_ring`, `ac_ps4_bo_cpu_map_placed`/`_unmap_placed`. The kit's larger flight recorder ring (32
submissions), its shader code capture and its device answers header (`ac_ps4_info.h`, for a PC build that fills the
disk cache) are not in this layer.

Built the shipping way; the four functions the build log names without a profile (`run_remote_line`, `main`, the
perf monitor's thread, a callback) have been so in every build that compiled `ps4_main.cpp` since v02.94. The v03.05
executable with the old driver is kept as `~/rpcs3-build/build/rpcs3-base0305` for a start-by-start comparison
(`tools/push_exe.py <ip> base0305 rpcs3-base0305`, `tools/ab_twin.py <ip> 2 tekken infamous --exe base0305 main`).
