# Per-game settings that work on PS4

Custom configs go to `/data/rpcs3/custom_configs/config_<TITLE ID>.yml`. Switch files are empty
files in `/data/rpcs3/`.

| Game | Config | Switch files | Result |
|---|---|---|---|
| Tekken 6 (BLUS30359) | config_BLUS30359.yml: Max SPURS Threads 5 (v02.60 fight: 6 vs 4 +3.4% fps, 5 as good as 6 - the SPU jobs pace the frame; at v02.38, RSX-bound, 3 and 6 were slower than 4), Accurate SPU Reservations off, RSX FIFO Fast, Multithreaded RSX, DAZ/FTZ on + PPU Vector NaN Handling off (PPU time -3.5%), SPU Block Size Mega (SPU -8.5%; Giga measured no fps gain, v02.60), SPU XFloat Relaxed (SPU -11% more), Resolution Scale 150 (1920x1080 inside: 38.95 vs 39.37 fps, GPU 19% -> 27% busy, v02.62) | `boot-direct-BLUS30359.txt` | menu scene (Lars, ~580 draws) ~46 fps on a base PS4, RSX thread 97% = the limit (v02.38, 2026-11-26); ZCULL settings: no change |
| Tekken Tag Tournament 2 (BLUS31002) | config_BLUS31002.yml: Max SPURS Threads 4 (5 measured -3.3% at v02.61: PPU-bound), Accurate SPU Reservations off, Write Color Buffers off | `precise-sleep-BLUS31002`, `rsx-idle-sleep.txt`, `spu-opt.txt` + input lag patch | 37.7-39.6 fps steady in matches (v01.87), was 32-37 |
| Devil May Cry 4 (BLUS30092) | config_BLUS30092.yml: PPU Vector NaN Handling off, DAZ/FTZ on, SPU Block Size Mega | + real-time speed patch | ~40 fps in heavy combat at full game speed |
| Metal Gear Solid 4 (BLUS30109) | config_BLUS30109.yml: LLVM Precompilation off (the mself archive would compile ~10 h) | | launcher -> MGS4.SELF crashes at first flip (open) |

Global switches (all games): `spu-opt.txt` (InstCombine + GVN on SPU code, v01.86).

From v02.69 two of the switch files above are built in for every game and no longer read: precise
sleeps (was `precise-sleep-<TITLE ID>`; `precise-sleep-off-<TITLE ID>` now leaves a game out) and the
sleeping RSX wait (was `rsx-idle-sleep.txt`). Both are PS4 Optimizations (`precise-sleep`,
`rsx-wait-sleep`): Devil May Cry 4 +12% on a still scene, Tekken 6 +0.7% in a fight and +1.9% in the
menu, nothing slower.
