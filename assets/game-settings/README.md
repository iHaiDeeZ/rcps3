# Per-game settings that work on PS4

Custom configs go to `/data/rpcs3/custom_configs/config_<TITLE ID>.yml`. Switch files are empty
files in `/data/rpcs3/`.

| Game | Config | Switch files | Result |
|---|---|---|---|
| Tekken Tag Tournament 2 (BLUS31002) | config_BLUS31002.yml: Max SPURS Threads 4, Accurate SPU Reservations off, Write Color Buffers off | `precise-sleep-BLUS31002`, `rsx-idle-sleep.txt`, `spu-opt.txt` + input lag patch | 37.7-39.6 fps steady in matches (v01.87), was 32-37 |
| Devil May Cry 4 (BLUS30092) | config_BLUS30092.yml: PPU Vector NaN Handling off, DAZ/FTZ on, SPU Block Size Mega | + real-time speed patch | ~40 fps in heavy combat at full game speed |
| Metal Gear Solid 4 (BLUS30109) | config_BLUS30109.yml: LLVM Precompilation off (the mself archive would compile ~10 h) | | launcher -> MGS4.SELF crashes at first flip (open) |

Global switches (all games): `rsx-idle-sleep.txt` (RSX sleeps instead of spinning when its FIFO
is empty, v01.87), `spu-opt.txt` (InstCombine + GVN on SPU code, v01.86).
