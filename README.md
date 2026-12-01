<p align="center">
  <img src="sce_sys/icon0.png" alt="RPCS3 for PS4" width="256">
</p>

<p align="center">
  <a href="https://github.com/iHaiDeeZ/rcps3/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/iHaiDeeZ/rcps3?label=release&color=9b7bff"></a>
  <img alt="PS4 homebrew" src="https://img.shields.io/badge/PS4-homebrew-1f5fd6">
  <img alt="PS3" src="https://img.shields.io/badge/PS3-RPCS3-48e0ff">
  <a href="LICENSE"><img alt="GPL-2.0" src="https://img.shields.io/badge/license-GPL--2.0-ff8ad4"></a>
</p>

<h3 align="center">Your PS3 library, on the PS4.</h3>

<p align="center">
  <a href="https://github.com/iHaiDeeZ/rcps3/releases/latest"><b>⬇ Get the latest version</b></a> ·
  <a href="#getting-started">Getting started</a> ·
  <a href="#controls">Controls</a> ·
  <a href="#game-compatibility">Compatibility</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#building">Building</a>
</p>

---

## Overview

This is the [RPCS3](https://rpcs3.net) PlayStation 3 emulator as an app for jailbroken PS4 consoles,
launched from the home screen like any other. Your games show up in RPCS3's own **Big Picture mode**,
you pick one and play with a DualShock 4 standing in for the DualShock 3. Pressing **L3 + R3** during
a game opens RPCS3's home menu, with its settings and the way back to the game list.

Under the hood, RPCS3's LLVM recompilers turn the PS3's PowerPC (PPU) and SPU code into x86-64 code
for the PS4's CPU, and rendering goes through RPCS3's Vulkan renderer on Mesa's RADV driver, adapted
to submit work directly to the PS4's AMD GPU.

The PS3 is a demanding machine to emulate and the PS4's CPU is modest: many games run, few run at
full speed. See the [compatibility table](#game-compatibility) for what has been tested.

You bring your own game backups and the PS3 firmware. Nothing copyrighted is bundled: no games,
firmware or keys.

## Highlights

**RPCS3, as it is on a PC**
- RPCS3's own interface: Big Picture mode lists your games, the home menu has the settings.
- Disc games as folders or `.iso` images, PSN games, updates and DLC from `.pkg` files.
- RPCS3's game database is built in: about 2,200 games start with the settings RPCS3 recommends for
  them, with no setup.
- RPCS3 game patches (patch format 1.2) work, as on a PC.

**Built for the PS4's hardware**
- Profile-guided, link-time optimised build of the whole emulator.
- PS4-specific speed-ups to the PPU and SPU recompilers and the graphics path, each one a switch
  (**Home menu → Settings → Advanced → PS4 Optimizations**), so a game that misbehaves can be run
  with RPCS3's own code paths.
- Compiled PPU and SPU code and shaders are kept: the first start of a game is slow, the next ones
  are much quicker.
- On a PS4 Pro, the model, Boost Mode and the measured CPU clock are shown, with a tip when Boost Mode
  is off.

**One controller per player**
- Every signed-in user gets a DualShock 4 as a DualShock 3, in the order they picked them up.

**Ready for bug reports**
- A start log, crash and freeze reports, and the console's own error history, all on the console
  for you to send in.

## Getting started

**You need:** a jailbroken PS4 or PS4 Pro with **GoldHEN**, an FTP connection to it, the **PS3
firmware** (`PS3UPDAT.PUP` from Sony's PS3 update page), and dumps of games you own.

1. Grab the latest **`rpcs3-vXX.YY.pkg`** from the [releases page](https://github.com/iHaiDeeZ/rcps3/releases/latest)
   and install it with GoldHEN's **Package Installer**.
2. Start **RPCS3** once: it creates **`/data/rpcs3/`**.
3. Put **`PS3UPDAT.PUP`** in `/data/rpcs3/` and start the app again: the firmware is installed over
   Big Picture mode and the file is renamed `PS3UPDAT.PUP.installed`.
4. Put your disc games in **`/data/rpcs3/games/`**: folders with `PS3_GAME` inside, or `.iso` images.
5. PSN games, updates and DLC: put the `.pkg` files in **`/data/rpcs3/packages/`** and install them
   from Big Picture mode's **Packages** page. Their licences (`.rap`) go in
   `/data/rpcs3/dev_hdd0/home/00000001/exdata/`.

> **Tip:** a game's first start compiles all its code. That can take from a few minutes to 20 minutes
> or more for a large game, with the loading screen up. Let it finish: it happens once.

**Updating:** install the newer package on top of the old one. Everything you've set up lives in
`/data/rpcs3/` and survives updates. After an update that changes the recompilers or the graphics
driver, each game compiles once more on its next start.

## Controls

The DualShock 4 is a DualShock 3: same buttons, same places.

| DualShock 4 | PS3 |
|---|---|
| Cross / Circle / Square / Triangle | Cross / Circle / Square / Triangle |
| L1 / R1, L2 / R2 | L1 / R1, L2 / R2 |
| Left / right stick, L3 / R3 | Left / right stick, L3 / R3 |
| D-pad | D-pad |
| OPTIONS | START |
| Touchpad click | SELECT |
| **L3 + R3** | **PS button** (RPCS3's home menu) |

The PS4's own PS button stays with the PS4. Buttons can be changed in the home menu's pad settings.

## Settings at a glance

Everything is in RPCS3's home menu (**L3 + R3**), as on a PC: CPU, GPU, audio, input, system and
advanced settings, globally or per game.

- **Recommended settings:** RPCS3's game database is applied for you. A game you give its own
  settings (a custom configuration) no longer gets the database's settings, so only change what you
  need to.
- **PS4 Optimizations** (Settings → Advanced): the port's own speed-ups, all on by default. Turn them
  off to compare with RPCS3's own code when a game misbehaves.
- **Game patches:** RPCS3 patch files go in `/data/rpcs3/patches/<title ID>_patch.yml`, switched on
  in `/data/rpcs3/patch_config.yml`. The patches and per-game settings we've tested are in
  [`assets/patches`](assets/patches) and [`assets/game-settings`](assets/game-settings).

## Your files

Everything the app creates sits in **`/data/rpcs3/`**:

- `games/`: your disc games (folders or `.iso`)
- `packages/`: `.pkg` files to install (PSN games, updates, DLC)
- `dev_hdd0/`, `dev_flash/`: the PS3's internal storage and firmware: installed games, saves, licences
- `custom_configs/`: per-game settings (`config_<title ID>.yml`)
- `patches/`, `patch_config.yml`: game patches
- `cache/`: compiled PPU and SPU code, shaders, the driver's pipeline caches
- `config.yml`: your settings
- `launch.txt`: optional, a game's path on the first line to start it directly instead of Big Picture
  mode
- `boot-trace.log`, `cache/RPCS3.log`, `crash.log`, `hang.log`: logs and crash / freeze reports for bug
  reports (the `-prev` ones are from the start before)

## Game compatibility

| Status | Meaning |
|---|---|
| ![Playable](https://img.shields.io/badge/Playable-1ebc61?style=flat-square) | Runs well enough to play through |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Gets into the game, but slowdowns, glitches or freezes get in the way |
| ![Intro](https://img.shields.io/badge/Intro-e08a1e?style=flat-square) | Shows the intro or menus, but doesn't get into the game |
| ![Loadable](https://img.shields.io/badge/Loadable-e74c3c?style=flat-square) | Starts, but stays on a black screen |
| ![Nothing](https://img.shields.io/badge/Nothing-455556?style=flat-square) | Doesn't start, or closes right away |

**Tested by us** on a launch-model PS4 unless noted, frames per second while playing:

| Status | Game | FPS |
|---|---|---|
| ![Playable](https://img.shields.io/badge/Playable-1ebc61?style=flat-square) | God of War: Ghost of Sparta (NPUA80636) | 60 in play, 10 minutes without a drop below 55 after the first minute (v03.06). Some cutscenes stutter. |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Devil May Cry 4 (BLUS30092) | ~40 in heavy combat, at full game speed with the bundled speed patch |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Tekken Tag Tournament 2 (BLUS31002) | 38–40 in matches (its normal rate is 60), with the bundled input lag patch |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Tekken 6 (BLUS30359) | Fights in the 30s, menus ~45 (its normal rate is 60) |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Dead Space 3 | 17–19 |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Alice: Madness Returns (BLUS30607) | 13–18 (its normal rate is 30). The first start compiles for about 20 minutes. |
| ![Ingame](https://img.shields.io/badge/Ingame-f9b32f?style=flat-square) | Grand Theft Auto IV (BLUS30127) | ~8.5 at the first mission (PS4 Pro) |

A range means the frame rate depends on what's on screen. Tested a game that isn't listed?
[Open an issue](https://github.com/iHaiDeeZ/rcps3/issues) with the game, its title ID, your console
and firmware, and how it ran.

## FAQ

**Why is the first start of a game so long?**
RPCS3 compiles all of the game's PPU code before it starts, and SPU code and shaders as they come.
It keeps what it compiled, so the next starts take seconds to a minute.

**Why are most games slower than on a PS3?**
The PS4's CPU is the bottleneck: the PS3's Cell has a PowerPC core and six SPUs, and translating
them takes far more work than running them. On a PS4 Pro, turn on **Boost Mode** in the PS4's
settings (Settings → System); it makes a real difference.

**A game says it needs the firmware.**
Put `PS3UPDAT.PUP` in `/data/rpcs3/` and restart the app.

**A game renders wrong or crashes, and it works in RPCS3 on a PC.**
Try it with **Settings → Advanced → PS4 Optimizations** off. Either way, report it.

**How do I report a bug?**
[Open an issue](https://github.com/iHaiDeeZ/rcps3/issues). Attach `boot-trace.log`,
`cache/RPCS3.log` and, if there is one, `crash.log` or `hang.log` from `/data/rpcs3/`, and mention
the game, its title ID, the app's version (shown in Big Picture mode, top right), your PS4 model and
firmware.

## Good to know

- Save states aren't supported; save in the game. Your saves are in
  `/data/rpcs3/dev_hdd0/home/00000001/savedata` and carry over to new versions.
- The app's title ID is `RPCS00001`.
- Both the original PS4 and the PS4 Pro have been tested. The Pro is faster with Boost Mode on.

## Building

Built in WSL Ubuntu with the Crema / DolphinPS4 PS4 toolchain (clang 21 + libc++ 21 on OpenOrbis).
The port is a patch on upstream RPCS3 (`patches/rpcs3-ps4.patch`, against the commit in
`patches/BASE.txt`):

```
scripts/seed-build-tree.sh        # ~/rpcs3-build from Crema's build tree (sysroot, Mesa source, host tools)
scripts/clone-rpcs3.sh            # upstream RPCS3 at patches/BASE.txt into ~/rpcs3-build/src/rpcs3
git -C ~/rpcs3-build/src/rpcs3 checkout -b ps4 && git -C ~/rpcs3-build/src/rpcs3 apply patches/rpcs3-ps4.patch
toolchain/rpcs3-overlay.sh        # libc overlay additions (PS4 ucontext layout, savefpu, elf.h, getpagesizes)
scripts/build-deps.sh ffmpeg      # FFmpeg for cellVdec/cellAdec/ATRAC
scripts/build-llvm.sh             # LLVM 21.1.8 libraries (X86) for the recompilers
scripts/sync-mesa-kit.sh          # the Mesa source at ps4-kit's level (its 34 PS4 patches) + patches/mesa
scripts/build-mesa.sh setup       # RADV on GNM
scripts/rebuild-rpcs3.sh          # configure + build (logs in ~/rpcs3-build/logs)
RPCS3_VERSION=01.00 scripts/package-rpcs3.sh [upload]
```

Run the scripts from WSL through `~/rpcs3` (the space in "PS4 Projects" breaks linker flags).
`scripts/save-patch.sh "message"` commits the RPCS3 tree and exports `patches/rpcs3-ps4.patch`.
The build that ships is profile-guided with ThinLTO ([docs/pgo.md](docs/pgo.md)); `rebuild-rpcs3.sh`
configures a new build folder that way once a profile exists, and `package-rpcs3.sh` says which build
it packages. Where WSL does not reach the console, `python tools/push_pkg.py <console ip>
out/rpcs3-vXX.YY.pkg` (on Windows) uploads into `/data/pkg`, reads it back and compares, and removes
the package it supersedes.

**How it fits together:**
- Graphics: RPCS3's Vulkan renderer on RADV/GNM from [ps4-kit](https://github.com/iHaiDeeZ/ps4-kit),
  presented through VideoOut (`rpcs3/ps4/ps4_vulkan.cpp`)
- CPU: RPCS3's PPU and SPU LLVM recompilers (LLVM 21 cross-built for the PS4), JIT code in the
  system's flexible memory
- Memory: the PS3's memory on PS4 direct memory with aliasing (`rpcs3/util/vm_native_ps4.cpp`)
- Input: ScePad as RPCS3's DualShock 4 handler, one per signed-in user
- Audio: sceAudioOut, 48 kHz

The developer's notes are in [docs/hook.md](docs/hook.md) (the TCP 9520 command port for measuring
a running game, and every measurement made with it), [docs/pgo.md](docs/pgo.md) and
[docs/ppc-ideas.md](docs/ppc-ideas.md).

## Thanks

- **[RPCS3](https://rpcs3.net)**: the emulator itself, and everyone who has worked on it
- **[Mesa](https://mesa3d.org)**: the RADV Vulkan driver that draws every frame
- **[LLVM](https://llvm.org)**: the recompilers' code generator
- **[FFmpeg](https://ffmpeg.org)**: video and audio decoding
- **[OpenOrbis](https://github.com/OpenOrbis)**: the PS4 toolchain
- **[Crema](https://github.com/iHaiDeeZ/Crema)** and **[Dolphin for PS4](https://github.com/iHaiDeeZ/DolphinPS4)**:
  the build tree and the RADV-on-GNM work this port started from

## License and disclaimer

Released under the **GNU General Public License v2.0**, the same licence as RPCS3. See [LICENSE](LICENSE).

This is a fan-made project with no ties to Sony Interactive Entertainment or the RPCS3 project.
PlayStation, PS3 and PS4 are trademarks of Sony Interactive Entertainment. Please only play games you
own. This project won't help you find or share game files or firmware.
