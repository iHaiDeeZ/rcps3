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
| `info` | version, game, console (`PS4 Pro, Boost Mode on (CPU 2.08 GHz)`: model, Boost Mode, measured CPU clock), profiler, optimizations |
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
| `boost-tip` | the PS4 Pro Boost Mode tip, now, on any console (to look at it; v02.35+) |
| `prio <name> <n>` | running threads whose name starts with `<name>` (`_` = space) to priority n: 256 highest .. 767 lowest; emulation 650, audio/input 600 (v02.37+) |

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
